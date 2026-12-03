"""Activation policy for virtual devices."""

from . import storage

_VIRTUAL_HARDWARE_ACTIVATION_EXPLANATION = (
    "The OTA server sent an activation challenge. This dashboard virtual device "
    "does not have the ESP32 eFuse serial number/HMAC key required to sign it. "
    "Activation cannot be completed by fabricating a proof; use a server-supported "
    "software/v1 enrollment path or register a device that has the required hardware key."
)


def status(profile_id):
    row = storage.get_profile(profile_id)
    if not row:
        return None
    current = row.get("activation_status", "NOT_CONFIGURED")
    challenge = row.get("activation_challenge")
    code = row.get("activation_code")
    # The evidence fields are authoritative. This also repairs stale status
    # labels left by older releases after an OTA response removed its challenge.
    if challenge:
        current = "UNSUPPORTED_HARDWARE_ACTIVATION"
    elif code or (row.get("activation_message") and current == "WAITING_FOR_USER"):
        current = "WAITING_FOR_USER"
    elif current == "ACTIVATED":
        # This client has no server-side activation proof endpoint. A bare
        # persisted label is not evidence either of activation or of it being
        # unnecessary, so require a fresh server result.
        current = "NOT_CONFIGURED"
    elif current in {"UNSUPPORTED_HARDWARE_ACTIVATION", "WAITING_FOR_USER"}:
        current = "NOT_CONFIGURED"
    result = {
        "status": current,
        "code": code, "message": row.get("activation_message"),
        "timeout_ms": row.get("activation_timeout_ms"),
        "has_challenge": bool(challenge),
        "firmware_version": row.get("firmware_version"),
    }
    if current == "UNSUPPORTED_HARDWARE_ACTIVATION":
        result["explanation"] = _VIRTUAL_HARDWARE_ACTIVATION_EXPLANATION
    return result


def check(profile_id):
    row = storage.get_profile(profile_id)
    if not row:
        return None
    current = row.get("activation_status", "NOT_CONFIGURED")
    if row.get("activation_challenge"):
        return storage.update_provisioning(profile_id, activation_status="UNSUPPORTED_HARDWARE_ACTIVATION")
    if row.get("activation_code") or (row.get("activation_message") and current == "WAITING_FOR_USER"):
        return storage.update_provisioning(profile_id, activation_status="WAITING_FOR_USER")
    if current in {"PROVISIONING", "PROVISIONING_FAILED"}:
        return row
    if row.get("mode") == "ota" and current in {"UNSUPPORTED_HARDWARE_ACTIVATION", "WAITING_FOR_USER"}:
        return storage.update_provisioning(profile_id, activation_status="NOT_CONFIGURED")
    return storage.update_provisioning(profile_id, activation_status="NOT_REQUIRED")
