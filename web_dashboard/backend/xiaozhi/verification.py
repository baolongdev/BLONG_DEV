"""Bounded connection verification workflow."""

import asyncio
from datetime import datetime, timezone

from . import activation, provisioning, storage
from .connection_manager import manager


def _step(name, state, message=None, **extra):
    return {"step": name, "state": state, "message": message, "timestamp": datetime.now(timezone.utc).isoformat(), **extra}


async def verify(profile_id, *, audio_test=False, provision=True, wake_word_mode=None):
    row = storage.get_profile(profile_id)
    if not row:
        return {"ok": False, "steps": [_step("profile", "FAILED", "profile not found")], "status": "NOT_FOUND"}
    steps = [_step("profile", "PASSED", "identity and profile validated", device_id=row["device_id"])]
    if row.get("mode") == "ota" and provision:
        steps.append(_step("provisioning", "RUNNING"))
        try:
            result = await provisioning.provision(profile_id)
            steps[-1] = _step("provisioning", "PASSED", result["provisioning"].get("last_provision_error"), activation=result["provisioning"])
        except provisioning.ProvisioningError as exc:
            steps[-1] = _step("provisioning", "FAILED", str(exc), error_code=exc.code)
            return {"ok": False, "status": "PROVISIONING_FAILED", "steps": steps}
    act = activation.status(profile_id)
    activation_state = act["status"]
    activation_passed = activation_state in {"ACTIVATED", "NOT_REQUIRED", "NOT_CONFIGURED"}
    steps.append(_step("activation", "PASSED" if activation_passed else "WAITING",
                       act.get("message") or act.get("explanation"), activation=act))
    if activation_state in {"WAITING_FOR_USER", "UNSUPPORTED_HARDWARE_ACTIVATION",
                            "UNSUPPORTED_TRANSPORT", "ACTIVATION_FAILED"}:
        return {"ok": False, "status": activation_state, "steps": steps}
    steps.append(_step("websocket", "RUNNING"))
    try:
        if wake_word_mode is None:
            await manager.connect(profile_id)
        else:
            await manager.connect(profile_id, wake_word_mode=wake_word_mode)
        for _ in range(50):
            state = manager.status(profile_id)
            if state["state"] == "READY":
                steps[-1] = _step("websocket", "PASSED", "transport and server hello verified", session_id=state.get("session_id"))
                break
            if state["state"] == "ERROR":
                raise RuntimeError(state.get("last_error") or "connection failed")
            await asyncio.sleep(0.2)
        else:
            raise RuntimeError("connection verification timed out")
    except Exception as exc:
        steps[-1] = _step("websocket", "FAILED", str(exc))
        return {"ok": False, "status": "CONNECTION_FAILED", "steps": steps}
    if audio_test:
        steps.append(_step("audio", "NOT_RUN", "audio test requires an operator microphone action"))
    return {"ok": True, "status": "READY", "steps": steps, "connection": manager.status(profile_id)}
