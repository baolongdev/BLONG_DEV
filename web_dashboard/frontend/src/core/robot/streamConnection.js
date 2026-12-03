import { DEFAULT_STREAM_URL } from "./robotStore";

/**
 * Resolve stored streamUrl into the EventSource endpoint.
 *
 * Production (same-origin): /api/stream
 * Dev (localhost:3000/3001): http://hostname:8080/api/stream
 *
 * @param {string | undefined} raw
 */
export function resolveStreamUrl(raw) {
  const defaultDevUrl = () => {
    if (typeof window === "undefined") return DEFAULT_STREAM_URL;
    const { location } = window;
    if (location?.port === "3000" || location?.port === "3001") {
      return `${location.protocol}//${location.hostname}:8080${DEFAULT_STREAM_URL}`;
    }
    return DEFAULT_STREAM_URL;
  };

  if (!raw || typeof raw !== "string") return defaultDevUrl();

  let url = raw.trim();
  if (!url) return defaultDevUrl();

  // Relative path → same-origin in production, backend :8080 in Next dev.
  if (url.startsWith("/")) {
    if (typeof window !== "undefined" &&
        (window.location?.port === "3000" || window.location?.port === "3001")) {
      return `${window.location.protocol}//${window.location.hostname}:8080${url}`;
    }
    return url;
  }

  // Absolute URL with protocol
  if (url.includes("://")) {
    // A previously saved dev URL may still point at Next itself. Keep the
    // user's host but move the stream to the FastAPI dev port.
    if (typeof window !== "undefined" &&
        (window.location?.port === "3000" || window.location?.port === "3001")) {
      try {
        const parsed = new URL(url);
        if (parsed.port === "3000" || parsed.port === "3001") {
          parsed.port = "8080";
          url = parsed.toString();
        }
      } catch { /* fall through to the normal absolute-URL handling */ }
    }
    // Already has /api/stream
    if (url.includes("/api/stream")) return url;
    // Append /api/stream
    return url.replace(/\/$/, "") + "/api/stream";
  }

  // Bare host:port → treat as http
  return `http://${url}/api/stream`;
}

/**
 * Human-readable host:port for banners.
 * @param {string | undefined} raw
 * @param {string} [fallback]
 */
export function deriveDisplayHost(raw, fallback = "localhost:8080") {
  if (!raw || typeof raw !== "string") return fallback;

  const trimmed = raw.trim();
  if (!trimmed) return fallback;

  try {
    if (trimmed.startsWith("/")) {
      if (typeof window !== "undefined" && window.location?.host) {
        return window.location.host;
      }
      return fallback;
    }

    const withScheme = trimmed.includes("://") ? trimmed : `http://${trimmed}`;
    const u = new URL(withScheme);
    return u.host || fallback;
  } catch {
    return (
      trimmed
        .replace(/^https?:\/\//, "")
        .replace(/\/api\/stream(?:\/)?$/, "")
        .replace(/\/stream(?:\/)?$/, "")
        .replace(/\/$/, "") || fallback
    );
  }
}

/**
 * Client-friendly display host for connection banners.
 * @param {string | undefined} streamUrl
 */
export function resolveClientDisplayHost(streamUrl) {
  const resolved = resolveStreamUrl(streamUrl);
  return deriveDisplayHost(resolved);
}
