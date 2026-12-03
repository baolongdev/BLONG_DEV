/**
 * Base URL for backend API.
 *
 * Production: same-origin (relative URLs work).
 * Dev (localhost:3000/3001): must point to backend at :8080.
 */
export function resolveApiBase() {
  if (typeof window === "undefined") return "";

  const loc = window.location;
  const isDevNext = loc.port === "3001" || loc.port === "3000";

  if (isDevNext) {
    const host = loc.hostname || "localhost";
    return `${loc.protocol}//${host}:8080`;
  }

  // Production: same origin, no prefix needed
  return "";
}
