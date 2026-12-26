export const config = {
  matcher: ["/api/v1/:path*"],
};

export default async function proxy(request: Request): Promise<Response> {
  const backendBase = process.env.RENDER_BACKEND_URL?.replace(/\/+$/, "");

  if (!backendBase) {
    return new Response(
      JSON.stringify({ detail: "Proxy backend URL is not configured." }),
      {
        status: 502,
        headers: {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
        },
      }
    );
  }

  const incomingUrl = new URL(request.url);
  const targetUrl = `${backendBase}${incomingUrl.pathname}${incomingUrl.search}`;

  const upstreamHeaders = new Headers(request.headers);
  upstreamHeaders.delete("host");
  upstreamHeaders.delete("x-proxy-secret");

  const proxySecret = process.env.PROXY_SECRET || "";
  if (proxySecret) {
    upstreamHeaders.set("x-proxy-secret", proxySecret);
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";

  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers: upstreamHeaders,
    redirect: "manual",
  };
  if (hasBody && request.body) {
    init.body = request.body;
    init.duplex = "half";
  }

  const upstreamResp = await fetch(targetUrl, init);
  const respHeaders = new Headers(upstreamResp.headers);
  respHeaders.delete("content-encoding");
  respHeaders.delete("content-length");
  respHeaders.delete("transfer-encoding");
  respHeaders.set("Cache-Control", "no-store, no-cache, must-revalidate, private");
  respHeaders.set("Pragma", "no-cache");

  return new Response(upstreamResp.body, {
    status: upstreamResp.status,
    statusText: upstreamResp.statusText,
    headers: respHeaders,
  });
}
