import { describe, expect, it } from "vitest";
import { ApiError, apiErrorLabel, apiErrorMessage, normalizeApiError } from "./apiError";

describe("api error normalization", () => {
  it("normalizes the structured contract", () => {
    const error = normalizeApiError({
      ok: false,
      error_info: {
        number: 30001,
        displayCode: "E30001",
        code: "SCRIPT_EMPTY",
        type: "ERROR",
        messageKey: "messages.script.empty",
        message: "The script is empty.",
        details: { field: "blocks" },
      },
    }, 400);
    expect(error).toMatchObject({ number: 30001, displayCode: "E30001", code: "SCRIPT_EMPTY", messageKey: "messages.script.empty" });
    expect(error.details).toEqual({ field: "blocks" });
  });

  it("keeps legacy error_code payloads compatible", () => {
    const error = normalizeApiError({ ok: false, error_code: "motion_busy", error: "busy" }, 409);
    expect(error.code).toBe("motion_busy");
    expect(error.message).toBe("busy");
  });

  it("maps HTTP/network failures to safe display labels", () => {
    expect(normalizeApiError({}, 503).code).toBe("COMMON_SERVICE_UNAVAILABLE");
    expect(apiErrorLabel({ error_info: { displayCode: "E10001", message: "Internal failure" } })).toBe("Internal failure [E10001]");
    expect(new ApiError({ message: "failed" }, 500)).toBeInstanceOf(Error);
  });

  it("prefers the caller's translated fallback for structured errors", () => {
    expect(apiErrorMessage({ error_info: { messageKey: "common.error", message: "English fallback" } }, "Lỗi thao tác")).toBe("Lỗi thao tác");
  });
});
