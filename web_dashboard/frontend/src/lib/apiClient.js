import { resolveApiBase } from "./resolveApiBase";
import { ApiError } from "./apiError";
import { operatorHeaders } from "./operatorToken";

/** Native-fetch client for JSON command APIs. Binary/stream endpoints stay raw. */
export async function apiRequest(path, options = {}) {
  const { timeoutMs, ...fetchOptions } = options;
  const controller = timeoutMs ? new AbortController() : null;
  const timer = timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const method = String(fetchOptions.method || "GET").toUpperCase();
    const headers = new Headers(fetchOptions.headers || {});
    if (!new Set(["GET", "HEAD", "OPTIONS"]).has(method) && `${resolveApiBase()}${path}`.includes("/api/")) {
      Object.entries(operatorHeaders()).forEach(([key, value]) => headers.set(key, value));
    }
    const response = await fetch(`${resolveApiBase()}${path}`, {
      ...fetchOptions,
      credentials: "include",
      headers,
      ...(controller ? { signal: controller.signal } : {}),
    });
    let payload = null;
    if (response.status !== 204) {
      try { payload = await response.json(); } catch { payload = null; }
    }
    if (!response.ok || payload?.ok === false) {
      const error = new ApiError(payload || { message: response.status === 503 ? "Service unavailable" : `HTTP ${response.status}` }, response.status);
      error.message = `${error.message || "Request failed"} (HTTP ${response.status}${error.code ? ` · ${error.code}` : ""})`;
      throw error;
    }
    return payload;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error?.name === "AbortError") throw new ApiError({ message: "Request timed out" }, 408);
    throw new ApiError({ message: `Network request failed: ${path}` }, null);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export const apiClient = {
  get: (path, options) => apiRequest(path, { ...options, method: "GET" }),
  post: (path, body, options = {}) => apiRequest(path, {
    ...options, method: "POST", headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  }),
  put: (path, body, options = {}) => apiRequest(path, {
    ...options, method: "PUT", headers: { "Content-Type": "application/json", ...(options.headers || {}) }, body: JSON.stringify(body),
  }),
  delete: (path, options) => apiRequest(path, { ...options, method: "DELETE" }),
};
