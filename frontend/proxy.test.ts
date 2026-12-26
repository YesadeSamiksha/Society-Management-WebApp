import test from "node:test";
import assert from "node:assert/strict";
import proxy from "./proxy.ts";

test("strips stale content-encoding, content-length, and transfer-encoding while preserving security headers", async () => {
  const origFetch = globalThis.fetch;
  process.env.RENDER_BACKEND_URL = "https://backend.example.com";
  process.env.PROXY_SECRET = "server-secret-value";

  globalThis.fetch = async () => {
    const headers = new Headers({
      "Content-Type": "application/json",
      "Content-Encoding": "gzip",
      "Content-Length": "42",
      "Transfer-Encoding": "chunked",
      "X-Content-Type-Options": "nosniff",
    });
    return new Response(JSON.stringify({ ok: true }), { status: 200, headers });
  };

  try {
    const req = new Request("https://app.vercel.app/api/v1/auth/me", { method: "GET" });
    const resp = await proxy(req);
    assert.equal(resp.status, 200);
    assert.equal(resp.headers.get("content-encoding"), null);
    assert.equal(resp.headers.get("content-length"), null);
    assert.equal(resp.headers.get("transfer-encoding"), null);
    assert.equal(resp.headers.get("content-type"), "application/json");
    assert.equal(resp.headers.get("x-content-type-options"), "nosniff");
    assert.match(resp.headers.get("cache-control") || "", /no-store/);
    const body = await resp.json();
    assert.deepEqual(body, { ok: true });
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("preserves Set-Cookie, Content-Type, Content-Disposition, and binary DOCX payload", async () => {
  const origFetch = globalThis.fetch;
  process.env.RENDER_BACKEND_URL = "https://backend.example.com";
  process.env.PROXY_SECRET = "server-secret-value";

  const binaryDocx = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x14, 0x00]);
  globalThis.fetch = async () => {
    const headers = new Headers({
      "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "Content-Disposition": 'attachment; filename="Bill_2701001.docx"',
      "Content-Encoding": "br",
      "Set-Cookie": "__Host-access_token=abc123; HttpOnly; Secure; SameSite=Lax; Path=/",
    });
    return new Response(binaryDocx, { status: 200, headers });
  };

  try {
    const req = new Request("https://app.vercel.app/api/v1/billing/bills/123/download?format=docx");
    const resp = await proxy(req);
    assert.equal(resp.status, 200);
    assert.equal(resp.headers.get("content-encoding"), null);
    assert.equal(
      resp.headers.get("content-type"),
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    );
    assert.equal(resp.headers.get("content-disposition"), 'attachment; filename="Bill_2701001.docx"');
    assert.equal(
      resp.headers.get("set-cookie"),
      "__Host-access_token=abc123; HttpOnly; Secure; SameSite=Lax; Path=/"
    );
    const out = new Uint8Array(await resp.arrayBuffer());
    assert.deepEqual(out, binaryDocx);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("removes client-supplied x-proxy-secret and injects server-side secret only when configured", async () => {
  const origFetch = globalThis.fetch;
  process.env.RENDER_BACKEND_URL = "https://backend.example.com";

  let seenSecret: string | null = "unexpected";
  globalThis.fetch = async (_url, init) => {
    const hdrs = new Headers(init?.headers);
    seenSecret = hdrs.get("x-proxy-secret");
    return new Response("{}", { status: 200 });
  };

  try {
    // 1. When PROXY_SECRET is unset, client-supplied header is stripped and not forwarded
    delete process.env.PROXY_SECRET;
    await proxy(
      new Request("https://app.vercel.app/api/v1/auth/me", {
        headers: { "X-Proxy-Secret": "forged-client-secret" },
      })
    );
    assert.equal(seenSecret, null);

    // 2. When PROXY_SECRET is set, client-supplied header is overwritten with server secret
    process.env.PROXY_SECRET = "trusted-server-secret";
    await proxy(
      new Request("https://app.vercel.app/api/v1/auth/me", {
        headers: { "X-Proxy-Secret": "forged-client-secret" },
      })
    );
    assert.equal(seenSecret, "trusted-server-secret");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("returns 502 with no-store when RENDER_BACKEND_URL is missing", async () => {
  delete process.env.RENDER_BACKEND_URL;
  const resp = await proxy(new Request("https://app.vercel.app/api/v1/auth/me"));
  assert.equal(resp.status, 502);
  assert.equal(resp.headers.get("cache-control"), "no-store");
});
