"""Idempotent orchestration for the primary Xiaozhi Connect action."""

import os
import secrets
from uuid import UUID

from . import activation, provisioning, storage, verification
from .connection_manager import manager
from .identity import generate_device_id, synchronize_profile_device_id

DEFAULT_OTA_URL = os.environ.get("G1_XIAOZHI_DEFAULT_OTA_URL", "https://api.tenclass.net/xiaozhi/ota/")


def _new_profile():
    return storage.save_profile({
        "name": "Unitree G1 Xiaozhi",
        "device_id": generate_device_id(),
        "client_id": None,
        "websocket_url": "",
        "mode": "ota",
        "ota_url": DEFAULT_OTA_URL,
        "virtual_model": "xiaozhi-virtual-device",
        "app_version": "1.0.0",
        "auto_reconnect": True,
    })


async def connect(profile_id: UUID | None = None, *, wake_triggered=False):
    operation_id = secrets.token_urlsafe(12)
    row = storage.get_profile(profile_id) if profile_id else None
    if row is None:
        existing = storage.list_profiles()
        row = storage.get_profile(existing[0]["id"]) if existing else _new_profile()
    profile_id = UUID(row["id"])
    # Upgrade only an unconfigured legacy profile. Explicit manual profiles
    # remain manual and are never overwritten.
    if not row.get("websocket_url") and not row.get("ota_url") and row.get("mode") == "manual":
        storage.save_profile({"device_id": row["device_id"], "mode": "ota", "ota_url": DEFAULT_OTA_URL}, profile_id)
        row = storage.get_profile(profile_id)
    manager.workflow_event(profile_id, "PROFILE_RESOLUTION", "PASSED", operation_id=operation_id)

    current = manager.status(profile_id)
    if current["state"] in {"READY", "CONNECTING", "WAIT_SERVER_HELLO", "RECONNECTING"}:
        return {"ok": True, "profile": storage._view(row), "status": current, "workflow": "already_running"}

    try:
        row = synchronize_profile_device_id(profile_id, row)
    except RuntimeError as exc:
        manager.workflow_event(profile_id, "PROFILE_VALIDATION", "FAILED", operation_id=operation_id,
                               error_code="DEVICE_MAC_UNAVAILABLE", message=str(exc))
        return {"ok": True, "profile": storage._view(row),
                "status": {"state": "ERROR", "last_error": str(exc), "error_code": "DEVICE_MAC_UNAVAILABLE"},
                "workflow": "failed"}

    if row.get("mode") == "ota":
        if not row.get("ota_url"):
            manager.workflow_event(profile_id, "PROFILE_VALIDATION", "FAILED", operation_id=operation_id, error_code="OTA_URL_MISSING", message="OTA URL is not configured")
            return {"ok": True, "profile": storage._view(row), "setup_required": True,
                    "status": {"state": "SETUP_REQUIRED", "last_error": "OTA URL is not configured"},
                    "required": ["ota_url"]}
        activation_state = activation.status(profile_id)
        if activation_state["status"] in {"WAITING_FOR_USER", "UNSUPPORTED_HARDWARE_ACTIVATION", "UNSUPPORTED_TRANSPORT"}:
            detail = activation_state.get("message") or activation_state.get("explanation")
            manager.workflow_event(profile_id, "ACTIVATION_CHECK", activation_state["status"], operation_id=operation_id,
                                   error_code=activation_state["status"], message=detail,
                                   retryable=activation_state["status"] == "WAITING_FOR_USER")
            return {"ok": True, "profile": storage._view(row), "activation": activation_state,
                    "status": {"state": activation_state["status"], "last_error": detail},
                    "workflow": "activation_required"}

        # OTA is a provisioning exchange, not a liveness poll. Repeating it on
        # every Connect can rotate a pending activation code. Reuse the last
        # successful OTA result while its WebSocket endpoint is present; only
        # an explicit Recheck OTA action should issue another provisioning call.
        provisioning_cached = bool(row.get("websocket_url")) and activation_state["status"] in {"NOT_REQUIRED", "ACTIVATED"}
        if provisioning_cached and row.get("token_ciphertext"):
            try:
                storage.token_for(row)
            except RuntimeError:
                # A restored database may have been encrypted with another
                # server key. Keep the ciphertext intact and request fresh
                # OTA credentials for this same device identity.
                provisioning_cached = False
                manager.workflow_event(profile_id, "OTA_PROVISIONING", "REQUIRED",
                                       operation_id=operation_id,
                                       error_code="TOKEN_DECRYPT_FAILED",
                                       message="Saved token cannot be decrypted; refreshing OTA credentials")
        if not provisioning_cached:
            try:
                manager.workflow_event(profile_id, "OTA_PROVISIONING", "RUNNING", operation_id=operation_id)
                await provisioning.provision(profile_id)
            except provisioning.ProvisioningError as exc:
                manager.workflow_event(profile_id, "OTA_PROVISIONING", "FAILED", operation_id=operation_id, error_code=exc.code, message=str(exc), retryable=exc.code in {"TIMEOUT", "NETWORK_ERROR"})
                refreshed = storage.get_profile(profile_id)
                return {"ok": True, "profile": storage._view(refreshed), "status": {"state": "ERROR", "last_error": str(exc), "error_code": exc.code}, "workflow": "provisioning_failed"}
            row = storage.get_profile(profile_id)
            activation_state = activation.status(profile_id)
            if activation_state["status"] in {"WAITING_FOR_USER", "UNSUPPORTED_HARDWARE_ACTIVATION", "UNSUPPORTED_TRANSPORT"}:
                manager.workflow_event(profile_id, "ACTIVATION_CHECK", activation_state["status"], operation_id=operation_id,
                                       error_code=activation_state["status"], message=activation_state.get("message") or activation_state.get("explanation"),
                                       retryable=activation_state["status"] == "WAITING_FOR_USER")
                return {"ok": True, "profile": storage._view(row), "activation": activation_state,
                        "status": {"state": activation_state["status"], "last_error": activation_state.get("message") or activation_state.get("explanation")},
                        "workflow": "activation_required"}

    if not row.get("websocket_url"):
        manager.workflow_event(profile_id, "PROFILE_VALIDATION", "FAILED", operation_id=operation_id, error_code="WEBSOCKET_URL_MISSING", message="WebSocket URL is not configured")
        return {"ok": True, "profile": storage._view(row), "setup_required": True,
                "status": {"state": "SETUP_REQUIRED", "last_error": "WebSocket URL is not configured"},
                "required": ["websocket_url"]}

    manager.workflow_event(profile_id, "WS_CONNECTING", "RUNNING", operation_id=operation_id)
    # Provisioning above is the single OTA request for this operation.
    verify_options = {"provision": False}
    if wake_triggered:
        # A wake-triggered connection must remain in wake mode through hello;
        # the offline detector will arm the microphone after READY.
        verify_options["wake_word_mode"] = True
    result = await verification.verify(profile_id, **verify_options)
    if result.get("ok") and not wake_triggered:
        # A single text greeting on an explicit Connect gives the operator
        # immediate feedback that Xiaozhi is reachable. Keep it out of the
        # reconnect loop so a flaky transport cannot repeat the greeting.
        try:
            await send_greeting(profile_id)
        except Exception as exc:
            manager._event(profile_id, "greeting_error", message=str(exc)[:160])
    manager.workflow_event(profile_id, "READY" if result.get("ok") else "ERROR", "PASSED" if result.get("ok") else "FAILED", operation_id=operation_id, error_code=None if result.get("ok") else result.get("status"), message=None if result.get("ok") else "connection verification failed", retryable=not result.get("ok"))
    result["profile"] = storage._view(storage.get_profile(profile_id))
    return result


async def send_greeting(profile_id: UUID, *, preserve_wake_mode=False):
    """Send a protocol-defined text/wake event after audio is attached."""
    state = manager.status(profile_id)
    session_id = state.get("session_id")
    if state.get("state") != "READY" or not session_id:
        return False
    connection = manager._connections.get(str(profile_id))
    if connection:
        # protocol_ready starts the wake probe immediately. Stop that capture
        # and mark this server-requested greeting as an allowed response so
        # wake-word suppression does not discard its TTS audio.
        await manager._stop_robot_input(connection)
        connection.update(awaiting_wake_word=False,
                          # Explicit Connect permits hands-free conversation;
                          # a wake greeting keeps the Alex standby lifecycle.
                          wake_word_mode=bool(preserve_wake_mode),
                          wake_command_active=True,
                          wake_command_transcript_seen=True,
                          wake_word_detected=True,
                          wake_probe_rejected=False,
                          wake_probe_in_flight=False,
                          wake_probe_waiting_stt=False,
                          turn_blocked=False,
                          hallucination_rearm_pending=False,
                          offline_wake_turn=False,
                          stt_deadline=None,
                          suppress_tts=False,
                          hallucination_blocked=False)
        connection["status"]["wake_word_mode"] = bool(preserve_wake_mode)
        connection["status"]["wake_detector_ready"] = False
    await manager.send_json(profile_id, {
        "session_id": session_id,
        "type": "listen",
        "state": "detect",
        "mode": "manual",
        "text": "Hello",
    })
    manager._event(profile_id, "greeting_sent", text="Hello", session_id=session_id)
    return True
