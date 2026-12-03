"""Common error response contract for the dashboard API.

Every failed API response exposes the same machine-readable fields while the
legacy ``error`` field is retained for existing dashboard clients::

    {"ok": false, "error_code": "not_found", "message": "...",
     "error": "...", "details": ...}

Driver code is allowed to keep its more specific snake_case codes.  This
module only fills missing fields, so it is safe to apply at the HTTP boundary.
"""

from __future__ import annotations

from typing import Any

from .message_codes import get_message_definition


def _message(payload: dict[str, Any]) -> str:
    value = payload.get("message") or payload.get("error") or payload.get("detail")
    if isinstance(value, str) and value.strip():
        return value.strip()
    if value is not None:
        return str(value)
    return "Request failed"


def infer_error_code(payload: dict[str, Any], status_code: int = 400) -> str:
    """Return a stable generic code when a route did not provide one."""
    existing = payload.get("error_code") or payload.get("errorCode")
    if isinstance(existing, str) and existing.strip():
        return existing.strip()
    if status_code == 404:
        return "not_found"
    if status_code == 409:
        return "conflict"
    if status_code == 422:
        return "validation_error"
    if status_code in (408, 504):
        return "timeout"
    if status_code == 503:
        return "service_unavailable"
    if status_code >= 500:
        return "internal_error"
    text = _message(payload).lower()
    # Preserve business semantics when routes return only a human message.
    semantic_patterns = (
        ("revision conflict", "state_revision_conflict"),
        ("operator token", "operator_token_missing"),
        ("another tab", "operator_control_conflict"),
        ("currently in control", "operator_control_conflict"),
        ("nav2 mode is inactive", "nav2_inactive"),
        ("costmap unavailable", "nav2_costmap_unavailable"),
        ("pose unavailable", "nav2_pose_unavailable"),
        ("plan unavailable", "nav2_plan_unavailable"),
        ("bridge not ready", "nav2_bridge_not_ready"),
        ("robot is not reported ready", "nav2_robot_not_ready"),
        ("control contract", "nav2_robot_not_ready"),
        ("goal is already active", "nav2_goal_active"),
    )
    for needle, code in semantic_patterns:
        if needle in text:
            return code
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "not connected" in text or "unavailable" in text or "chưa sẵn" in text:
        return "service_unavailable"
    if "invalid" in text or "không hợp lệ" in text or "required" in text:
        return "validation_error"
    return "request_failed"


def normalize_error_payload(payload: Any, status_code: int = 400) -> Any:
    """Normalize a JSON payload without changing successful responses."""
    if not isinstance(payload, dict):
        return payload
    failed = payload.get("ok") is False or status_code >= 400 or bool(payload.get("error"))
    if not failed:
        return payload
    out = dict(payload)
    message = _message(out)
    out["ok"] = False
    legacy_code = infer_error_code(out, status_code)
    definition = get_message_definition(legacy_code, status_code=status_code)
    out["error_code"] = legacy_code
    out["message"] = message
    # Backwards compatibility: the current frontend reads `error`.
    out["error"] = message
    if "detail" in out and "details" not in out:
        out["details"] = out["detail"]
    # Canonical metadata is additive during migration.  `error` intentionally
    # remains a string for existing robot/dashboard clients and tests; new
    # clients should consume this structured object.
    out["error_info"] = {
        "number": definition["number"],
        "displayCode": definition["displayCode"],
        "code": definition["code"],
        "type": definition["type"],
        "messageKey": definition["messageKey"],
        # Structured clients receive only the safe, translatable fallback;
        # the original route message remains in legacy fields for compatibility.
        "message": definition["safe_fallback_message"],
        "details": out.get("details"),
    }
    out["error_number"] = definition["number"]
    out["display_code"] = definition["displayCode"]
    return out


def failure(error_code: str, message: str, *, details: Any = None, **extra: Any) -> dict[str, Any]:
    """Build an in-process failure result for drivers and API routes."""
    result: dict[str, Any] = {
        "ok": False,
        "error_code": error_code,
        "message": message,
        "error": message,
    }
    if details is not None:
        result["details"] = details
    result.update(extra)
    definition = get_message_definition(error_code)
    result["error_info"] = {
        "number": definition["number"],
        "displayCode": definition["displayCode"],
        "code": definition["code"],
        "type": definition["type"],
        "messageKey": definition["messageKey"],
        "message": definition["safe_fallback_message"],
        "details": details,
    }
    result["error_number"] = definition["number"]
    result["display_code"] = definition["displayCode"]
    return result


def build_error_response(error_code: str, message: str | None = None, *,
                        status_code: int | None = None, details: Any = None,
                        **extra: Any) -> dict[str, Any]:
    """Build the additive JSON error contract for REST command endpoints.

    Routes may continue returning plain dictionaries; the HTTP middleware also
    applies this shape at the boundary.  This helper is provided for new or
    migrated routes without changing streaming, binary, or telemetry handlers.
    """
    definition = get_message_definition(error_code, status_code=status_code or 400)
    if definition["type"] != "ERROR":
        raise ValueError(f"{error_code} is not an error code")
    safe_message = message or definition["safe_fallback_message"]
    return failure(error_code, safe_message, details=details, **extra)
