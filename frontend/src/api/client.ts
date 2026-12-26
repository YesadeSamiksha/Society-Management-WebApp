import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api/v1";

const MUTATING_METHODS = new Set(["post", "put", "patch", "delete"]);

let inMemoryCsrfToken: string | null = null;
let handlingUnauthorized = false;

export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token;
  if (token) {
    handlingUnauthorized = false;
  }
}

export function getCsrfToken(): string | null {
  return inMemoryCsrfToken;
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  withCredentials: true,
});

api.interceptors.request.use((config) => {
  const method = (config.method || "get").toLowerCase();
  if (MUTATING_METHODS.has(method) && inMemoryCsrfToken) {
    config.headers["X-CSRF-Token"] = inMemoryCsrfToken;
  }
  return config;
});

export function attachUnauthorizedHandler(onUnauthorized: () => void): () => void {
  const id = api.interceptors.response.use(
    (response) => response,
    (error) => {
      if (axios.isAxiosError(error) && error.response?.status === 401) {
        const reqUrl = error.config?.url || "";
        if (!reqUrl.includes("/auth/login") && !handlingUnauthorized) {
          handlingUnauthorized = true;
          setCsrfToken(null);
          onUnauthorized();
        }
      }
      return Promise.reject(error);
    }
  );
  return () => api.interceptors.response.eject(id);
}
