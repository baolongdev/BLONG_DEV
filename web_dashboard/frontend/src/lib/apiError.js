/** Normalize the canonical API error plus legacy dashboard payloads. */
export function apiErrorCode(payload) {
  return payload?.error_info?.code
    || payload?.error?.code
    || payload?.code
    || payload?.error_code
    || payload?.errorCode
    || null;
}

export function normalizeApiError(payload, httpStatus = null) {
  const structured = payload?.error_info || (payload?.error && typeof payload.error === "object" ? payload.error : null);
  const details = structured?.details ?? payload?.details ?? payload?.detail ?? null;
  const code = apiErrorCode(payload)
    || (httpStatus === 404 ? "COMMON_NOT_FOUND"
      : httpStatus === 409 ? "COMMON_CONFLICT"
        : httpStatus === 422 ? "COMMON_VALIDATION_ERROR"
              : httpStatus === 408 ? "COMMON_TIMEOUT"
                : httpStatus === 504 ? "COMMON_TIMEOUT"
                : httpStatus === 503 ? "COMMON_SERVICE_UNAVAILABLE"
              : httpStatus >= 500 ? "COMMON_INTERNAL_ERROR" : "COMMON_REQUEST_FAILED");
  return {
    number: structured?.number ?? payload?.error_number ?? null,
    displayCode: structured?.displayCode ?? payload?.display_code ?? null,
    code,
    type: structured?.type || "ERROR",
    messageKey: structured?.messageKey || payload?.messageKey || null,
    message: typeof structured?.message === "string" ? structured.message : apiErrorMessage(payload),
    details,
    httpStatus,
  };
}

export function apiErrorMessage(payload, fallback = "Request failed") {
  if (typeof payload === "string" && payload.trim()) return payload;
  const messageKey = payload?.messageKey || payload?.error_info?.messageKey;
  if (messageKey && typeof fallback === "function") {
    const translated = fallback(messageKey, payload?.details || payload?.error_info?.details);
    if (translated && translated !== messageKey) return translated;
  }
  // Migrated callers pass an already translated fallback string. Prefer it
  // over the backend's English safe fallback to avoid mixed-language UI.
  if (messageKey && typeof fallback === "string" && fallback.trim() && fallback !== "Request failed") {
    return fallback;
  }
  const value = payload?.error_info?.message
    || (payload?.error && typeof payload.error === "object" ? payload.error.message : null)
    || payload?.message
    || (typeof payload?.error === "string" ? payload.error : null)
    || payload?.detail;
  if (typeof value === "string" && value.trim()) return value;
  if (Array.isArray(value) && value.length) return value.map((item) => item?.msg || String(item)).join(", ");
  return fallback;
}

export function apiErrorLabel(payload, fallback = "Request failed") {
  const normalized = normalizeApiError(payload, payload?.httpStatus);
  const code = normalized.displayCode || normalized.code;
  const message = apiErrorMessage(payload, fallback);
  return code ? `${message} [${code}]` : message;
}

export class ApiError extends Error {
  constructor(payload, httpStatus = null) {
    const normalized = normalizeApiError(payload, httpStatus);
    super(normalized.message);
    this.name = "ApiError";
    Object.assign(this, normalized);
    this.payload = payload;
  }
}
