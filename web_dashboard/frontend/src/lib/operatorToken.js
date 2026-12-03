/**
 * Stable per-tab identifier for backend operator ownership. This is not an
 * authentication token; sessionStorage only preserves identity across reloads.
 */
const KEY = "g1-dashboard-operator-token";

let cached = null;

export function getOperatorToken() {
  if (cached) return cached;
  try {
    let t = window.sessionStorage.getItem(KEY);
    if (!t) {
      t = (typeof crypto !== "undefined" && crypto.randomUUID)
        ? crypto.randomUUID()
        : `tab-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      window.sessionStorage.setItem(KEY, t);
    }
    cached = t;
    return t;
  } catch {
    // Keep a stable in-memory token when sessionStorage is unavailable.
    if (!cached) {
      cached = (typeof crypto !== "undefined" && crypto.randomUUID)
        ? crypto.randomUUID()
        : `tab-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }
    return cached;
  }
}

/** Headers for mutating robot requests. */
export function operatorHeaders() {
  return {
    "X-Operator-Token": getOperatorToken(),
    ...(getCsrfToken() ? { "X-CSRF-Token": getCsrfToken() } : {}),
  };
}

export function getCsrfToken() {
  if (typeof document === "undefined") return "";
  const item = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("g1_csrf="));
  return item ? decodeURIComponent(item.slice("g1_csrf=".length)) : "";
}

/** Add auth headers to legacy native-fetch control calls. */
export function installControlAuthFetch() {
  if (typeof window === "undefined" || window.__g1ControlFetchInstalled) return;
  const originalFetch = window.fetch.bind(window);
  const safeMethods = new Set(["GET", "HEAD", "OPTIONS"]);
  window.fetch = (input, init = {}) => {
    const method = String(init.method || (typeof input !== "string" ? input.method : "GET")).toUpperCase();
    const request = safeMethods.has(method)
      ? originalFetch(input, { ...init, credentials: "include" })
      : null;
    if (request) {
      return request.then((response) => {
        if (response.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event("g1:auth-expired"));
        return response;
      });
    }
    const url = typeof input === "string" ? input : input.url;
    try {
      if (!new URL(url, window.location.href).pathname.startsWith("/api/")) {
        return originalFetch(input, init);
      }
    } catch {
      return originalFetch(input, init);
    }
    const headers = new Headers(typeof input !== "string" ? input.headers : undefined);
    new Headers(init.headers || {}).forEach((value, key) => headers.set(key, value));
    Object.entries(operatorHeaders()).forEach(([key, value]) => headers.set(key, value));
    return originalFetch(input, { ...init, credentials: "include", headers }).then((response) => {
      if (response.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event("g1:auth-expired"));
      return response;
    });
  };
  window.__g1ControlFetchInstalled = true;
}
