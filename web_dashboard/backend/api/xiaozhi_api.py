import asyncio
import json
import secrets
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse

from xiaozhi import storage
from xiaozhi import activation, provisioning, verification
from xiaozhi import one_click
from xiaozhi.connection_manager import manager
from xiaozhi.mcp import dispatcher, registry
from xiaozhi.audio import OpusEncoder, resample_pcm16
from drivers import audio as robot_audio
from xiaozhi.identity import device_id_source, device_interface, generate_device_id
from xiaozhi.schemas import ProfileCreate, ProfilePatch
from security import authorize_websocket

router = APIRouter(tags=["xiaozhi"])


class McpConfigBody(BaseModel):
    enabled: bool = False
    tools: list[str] = Field(default_factory=list, max_length=9)
    policy: str = "read-only"
    timeout_ms: int = Field(default=2000, ge=250, le=10000)
    max_concurrency: int = Field(default=2, ge=1, le=4)


class OneClickConnectBody(BaseModel):
    profile_id: UUID | None = None


def _row_or_404(profile_id):
    row = storage.get_profile(profile_id)
    if not row:
        raise HTTPException(404, "Xiaozhi profile not found")
    return row


@router.post("/api/xiaozhi/connect")
async def one_click_connect(body: OneClickConnectBody):
    """Resolve/create profile, provision if needed, then verify the handshake."""
    try:
        result = await one_click.connect(body.profile_id)
        # Verification returns a compact workflow status plus the live
        # connection object.  Keep the public Connect contract consistent
        # with the polling/status endpoint: `status` is always an object.
        if isinstance(result.get("status"), str) and isinstance(result.get("connection"), dict):
            result["status"] = result["connection"]
        return result
    except (ValueError, RuntimeError) as exc:
        # Keep the actual sanitized backend reason instead of collapsing it to
        # the frontend's generic "Invalid request" message.
        return {"ok": True, "status": {"state": "ERROR", "last_error": str(exc)}, "workflow": "failed"}


@router.get("/api/xiaozhi/identity/generate")
def generate_identity():
    source = device_id_source()
    return {"ok": True, "device_id": generate_device_id(),
            "interface": device_interface() if source == "device_network_interface" else None,
            "source": source}


@router.get("/api/xiaozhi/identity/current")
def current_identity():
    return generate_identity()


@router.get("/api/xiaozhi/profiles")
def list_profiles():
    return {"ok": True, "items": storage.list_profiles()}


@router.post("/api/xiaozhi/profiles")
def create_profile(body: ProfileCreate):
    try:
        data = body.model_dump(mode="json")
        data["device_id"] = generate_device_id()
        return {"ok": True, "profile": storage.save_profile(data)}
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/api/xiaozhi/profiles/{profile_id}")
def get_profile(profile_id: UUID):
    row = _row_or_404(profile_id)
    view = storage.list_profiles()
    return {"ok": True, "profile": next(item for item in view if item["id"] == str(profile_id))}


@router.patch("/api/xiaozhi/profiles/{profile_id}")
def update_profile(profile_id: UUID, body: ProfilePatch):
    current = _row_or_404(profile_id)
    status = manager.status(profile_id)
    try:
        actual_device_id = generate_device_id()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    if status["state"] not in {"DISCONNECTED", "ERROR"} and current["device_id"] != actual_device_id:
        raise HTTPException(409, "disconnect before changing Device ID")
    data = body.model_dump(exclude_unset=True)
    data["device_id"] = actual_device_id
    try:
        return {"ok": True, "profile": storage.save_profile(data, profile_id)}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))


@router.delete("/api/xiaozhi/profiles/{profile_id}")
async def delete_profile(profile_id: UUID):
    await manager.disconnect(profile_id)
    if not storage.delete_profile(profile_id):
        raise HTTPException(404, "Xiaozhi profile not found")
    return {"ok": True}


@router.post("/api/xiaozhi/profiles/{profile_id}/connect")
async def connect_profile(profile_id: UUID):
    _row_or_404(profile_id)
    try:
        return {"ok": True, "status": await manager.connect(profile_id)}
    except (KeyError, ValueError, RuntimeError) as exc:
        raise HTTPException(503 if isinstance(exc, RuntimeError) else 400, str(exc))


@router.post("/api/xiaozhi/profiles/{profile_id}/disconnect")
async def disconnect_profile(profile_id: UUID):
    _row_or_404(profile_id)
    await manager.disconnect(profile_id)
    return {"ok": True, "status": manager.status(profile_id)}


@router.get("/api/xiaozhi/profiles/{profile_id}/status")
def profile_status(profile_id: UUID):
    _row_or_404(profile_id)
    return {"ok": True, "status": manager.status(profile_id)}


@router.get("/api/xiaozhi/profiles/{profile_id}/events")
async def profile_events(profile_id: UUID, request: Request):
    _row_or_404(profile_id)
    async def stream():
        # Do not replay the previous session's diagnostics on every page
        # refresh.  The sequence is monotonic even though the in-memory event
        # list is bounded to the latest 100 entries.
        initial = manager.events(profile_id)
        seen = initial[-1].get("seq", 0) if initial else 0
        while True:
            events = manager.events(profile_id)
            for event in events:
                sequence = event.get("seq", 0)
                if sequence > seen:
                    yield f"data: {json.dumps(event)}\n\n"
                    seen = sequence
            await asyncio.sleep(0.5)
            if await request.is_disconnected():
                break
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/api/xiaozhi/profiles/{profile_id}/provision")
async def provision_profile(profile_id: UUID):
    _row_or_404(profile_id)
    try:
        result = await provisioning.provision(profile_id)
        result["activation"] = activation.status(profile_id)
        return result
    except provisioning.ProvisioningError as exc:
        raise HTTPException(exc.status_code or 400, {"error_code": exc.code, "message": str(exc)})


@router.get("/api/xiaozhi/profiles/{profile_id}/provision/status")
def provision_status(profile_id: UUID):
    _row_or_404(profile_id)
    row = storage.get_profile(profile_id)
    return {"ok": True, "provisioning": {"mode": row.get("mode", "manual"), "status": row.get("activation_status", "NOT_CONFIGURED"), "last_error": row.get("last_provision_error"), "firmware_version": row.get("firmware_version")}}


@router.get("/api/xiaozhi/profiles/{profile_id}/activation")
def activation_status(profile_id: UUID):
    _row_or_404(profile_id)
    return {"ok": True, "activation": activation.status(profile_id)}


@router.post("/api/xiaozhi/profiles/{profile_id}/activation/check")
async def activation_check(profile_id: UUID):
    row = _row_or_404(profile_id)
    if row.get("mode") == "ota":
        try:
            result = await provisioning.provision(profile_id)
            return {"ok": True, "activation": activation.status(profile_id),
                    "provisioning": result.get("provisioning")}
        except provisioning.ProvisioningError as exc:
            raise HTTPException(exc.status_code or 400,
                                {"error_code": exc.code, "message": str(exc)}) from exc
    result = activation.check(profile_id)
    return {"ok": True, "activation": activation.status(profile_id)} if result else {"ok": False}


@router.post("/api/xiaozhi/profiles/{profile_id}/activation/cancel")
async def activation_cancel(profile_id: UUID):
    _row_or_404(profile_id)
    storage.update_provisioning(profile_id, activation_status="NOT_CONFIGURED", activation_code=None, activation_message=None, activation_challenge=None)
    return {"ok": True, "activation": activation.status(profile_id)}


@router.post("/api/xiaozhi/profiles/{profile_id}/connection/verify")
async def connection_verify(profile_id: UUID):
    _row_or_404(profile_id)
    return await verification.verify(profile_id)


@router.get("/api/xiaozhi/profiles/{profile_id}/connection/diagnostics")
def connection_diagnostics(profile_id: UUID):
    _row_or_404(profile_id)
    row = storage.get_profile(profile_id)
    return {"ok": True, "status": manager.status(profile_id), "activation": activation.status(profile_id), "mode": row.get("mode", "manual"), "last_events": manager.events(profile_id)[-20:]}


def _audio_state(profile_id):
    status = manager.status(profile_id)
    return {"ok": True, "status": status, "metrics": status.get("audio", {})}


@router.post("/api/xiaozhi/profiles/{profile_id}/audio/start")
async def audio_start(profile_id: UUID):
    _row_or_404(profile_id)
    state = manager.state_for_audio(profile_id)
    if not state or state["status"]["state"] != "READY":
        raise HTTPException(409, "Xiaozhi protocol is not READY")
    try:
        await manager.send_json(profile_id, {"session_id": state["status"].get("session_id"), "type": "listen", "state": "start", "mode": "manual"})
        state["status"]["audio_state"] = "LISTENING"
        return _audio_state(profile_id)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))


@router.post("/api/xiaozhi/profiles/{profile_id}/audio/stop")
async def audio_stop(profile_id: UUID):
    _row_or_404(profile_id)
    state = manager.state_for_audio(profile_id)
    if not state or state["status"]["state"] != "READY":
        raise HTTPException(409, "Xiaozhi protocol is not READY")
    await manager.send_json(profile_id, {"session_id": state["status"].get("session_id"), "type": "listen", "state": "stop", "mode": "manual"})
    await manager._stop_robot_input(state)
    state["status"]["audio_state"] = "PROCESSING"
    return _audio_state(profile_id)


@router.post("/api/xiaozhi/profiles/{profile_id}/audio/abort")
async def audio_abort(profile_id: UUID):
    _row_or_404(profile_id)
    state = manager.state_for_audio(profile_id)
    if not state or state["status"]["state"] != "READY":
        raise HTTPException(409, "Xiaozhi protocol is not READY")
    await manager.send_json(profile_id, {"session_id": state["status"].get("session_id"), "type": "abort", "reason": "user_interruption"})
    await manager._stop_robot_input(state)
    state["status"]["audio_state"] = "READY"
    return _audio_state(profile_id)


@router.get("/api/xiaozhi/profiles/{profile_id}/audio/status")
def audio_status(profile_id: UUID):
    _row_or_404(profile_id)
    return _audio_state(profile_id)


@router.get("/api/xiaozhi/profiles/{profile_id}/audio/metrics")
def audio_metrics(profile_id: UUID):
    _row_or_404(profile_id)
    return {"ok": True, "metrics": manager.status(profile_id).get("audio", {})}


@router.websocket("/api/xiaozhi/profiles/{profile_id}/audio/stream")
async def audio_stream(websocket: WebSocket, profile_id: UUID):
    denied = authorize_websocket(websocket)
    if denied is not None:
        print(f"[xiaozhi-audio] websocket denied before accept: status={denied.status_code}", flush=True)
        await websocket.close(code=4401 if denied.status_code == 401 else 4403)
        return
    owner = secrets.token_urlsafe(12)
    try:
        queue = await manager.subscribe_audio(profile_id, owner)
    except KeyError:
        print(f"[xiaozhi-audio] profile not found: {profile_id}", flush=True)
        await websocket.close(code=4404)
        return
    except PermissionError:
        print(f"[xiaozhi-audio] audio owner busy: {profile_id}", flush=True)
        await websocket.close(code=4409)
        return
    except RuntimeError:
        print(f"[xiaozhi-audio] Xiaozhi not READY: {profile_id}", flush=True)
        await websocket.close(code=4402)
        return
    await websocket.accept()
    state = manager.state_for_audio(profile_id)
    output_rate = (state["metrics"].get("downstream_sample_rate") if state else None) or 24000
    encoder = OpusEncoder(16000, 1)
    input_rate = 16000
    pcm_buffer = bytearray()
    input_source = "browser"
    robot_task = None
    sender = asyncio.create_task(_audio_sender(websocket, queue, output_rate))

    def report_sender_failure(task):
        if task.cancelled():
            return
        error = task.exception()
        if error:
            print(f"[xiaozhi-audio] gateway sender stopped: {type(error).__name__}: {error}", flush=True)

    sender.add_done_callback(report_sender_failure)

    async def stop_robot_input():
        nonlocal robot_task
        if robot_task is not None:
            robot_task.cancel()
            await asyncio.gather(robot_task, return_exceptions=True)
            robot_task = None

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("text"):
                control = json.loads(message["text"])
                if control.get("type") == "configure":
                    input_source = str(control.get("input_source") or "browser")
                    if input_source not in {"browser", "robot"}:
                        raise ValueError("unsupported audio input source")
                    input_rate = int(control.get("sample_rate") or 16000)
                    if input_rate < 8000 or input_rate > 96000:
                        raise ValueError("unsupported browser sample rate")
                    if state:
                        state["metrics"]["upstream_sample_rate"] = input_rate
                        state["metrics"]["input_source"] = input_source
                elif control.get("type") == "start":
                    if input_source == "robot":
                        # ConnectionManager owns the only G1 multicast reader.
                        # Starting another reader here duplicated microphone
                        # frames and caused repeated STT/TTS turns.
                        await manager.ensure_robot_input(profile_id)
                    else:
                        await audio_start(profile_id)
                elif control.get("type") == "stop":
                    await audio_stop(profile_id)
                    await stop_robot_input()
                elif control.get("type") == "abort":
                    await audio_abort(profile_id)
                    await stop_robot_input()
            elif message.get("bytes"):
                if not state or state["status"].get("audio_state") != "LISTENING":
                    continue
                pcm_buffer.extend(resample_pcm16(message["bytes"], input_rate, 16000))
                while len(pcm_buffer) >= 1920:
                    frame = bytes(pcm_buffer[:1920])
                    del pcm_buffer[:1920]
                    await manager.send_opus(profile_id, encoder.encode(frame, 960))
    except (WebSocketDisconnect, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"[xiaozhi-audio] gateway closed: {type(exc).__name__}: {exc}", flush=True)
    finally:
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)
        await stop_robot_input()
        encoder.close()
        await manager.unsubscribe_audio(profile_id, owner)


async def _audio_sender(websocket: WebSocket, queue, output_rate: int):
    await websocket.send_text(json.dumps({"type": "audio_format", "format": "pcm_s16le", "sample_rate": output_rate, "channels": 1}))
    while True:
        item = await queue.get()
        if item["kind"] == "pcm":
            await websocket.send_bytes(item["payload"])
        else:
            await websocket.send_text(json.dumps(item["data"], separators=(",", ":")))


async def _robot_audio_sender(profile_id, encoder, state):
    """Forward the G1 multicast PCM microphone to Xiaozhi as Opus v1."""
    sequence = 0
    pcm_buffer = bytearray()
    while True:
        frame = await asyncio.to_thread(robot_audio.wait_mic_frame, sequence, 1.0)
        if not frame:
            continue
        sequence, payload = frame
        if not payload:
            continue
        pcm_buffer.extend(payload)
        # Keep the real-time source bounded if the multicast reader bursts.
        if len(pcm_buffer) > 1920 * 4:
            del pcm_buffer[:-1920 * 4]
            state["metrics"]["dropped_frames"] += 1
        while len(pcm_buffer) >= 1920:
            opus = encoder.encode(bytes(pcm_buffer[:1920]), 960)
            del pcm_buffer[:1920]
            await manager.send_opus(profile_id, opus)


@router.get("/api/xiaozhi/profiles/{profile_id}/mcp/status")
def mcp_status(profile_id: UUID):
    row = _row_or_404(profile_id)
    configured_tools = json.loads(row.get("mcp_tools_json") or "[]") if row.get("mcp_enabled") else []
    tools = [name for name in configured_tools if name in registry.tools]
    connection = manager.status(profile_id)
    active = connection.get("state") == "READY" and bool(connection.get("mcp_enabled"))
    return {"ok": True, "enabled": bool(tools), "policy": row.get("mcp_policy", "read-only"), "tools": tools, "registry_ready": bool(registry.tools), "connection": active, "active_tools": connection.get("mcp_tools", []) if active else []}


@router.get("/api/xiaozhi/profiles/{profile_id}/mcp/tools")
def mcp_tools(profile_id: UUID):
    _row_or_404(profile_id)
    # The UI needs the complete safe allow-list even when MCP is disabled or
    # all tools are deselected; the selected subset belongs to mcp/status.
    tools, _ = registry.list(registry.tools.keys())
    return {"ok": True, "tools": tools, "all_read_only": True}


@router.patch("/api/xiaozhi/profiles/{profile_id}/mcp/config")
def mcp_config(profile_id: UUID, body: McpConfigBody):
    _row_or_404(profile_id)
    unknown = sorted(set(body.tools) - set(registry.tools))
    if unknown:
        raise HTTPException(400, {"error_code": "unknown_tool", "tools": unknown})
    if body.policy != "read-only":
        raise HTTPException(400, "only read-only MCP policy is supported")
    updated = storage.update_mcp(profile_id, enabled=body.enabled and bool(body.tools), policy=body.policy, tools=body.tools, timeout_ms=body.timeout_ms, max_concurrency=body.max_concurrency)
    connected = manager.status(profile_id).get("state") not in {"DISCONNECTED", "ERROR"}
    return {"ok": True, "config": storage._view(updated), "requires_reconnect": connected}


@router.post("/api/xiaozhi/profiles/{profile_id}/mcp/tools/{tool_name:path}/test")
async def mcp_test_tool(profile_id: UUID, tool_name: str, body: dict | None = None):
    row = _row_or_404(profile_id)
    enabled = json.loads(row.get("mcp_tools_json") or "[]") if row.get("mcp_enabled") else []
    if tool_name not in enabled:
        raise HTTPException(403, "tool is not enabled for this profile")
    result = await dispatcher.handle(profile_id, {"jsonrpc": "2.0", "id": "dashboard-test", "method": "tools/call", "params": {"name": tool_name, "arguments": body or {}}}, session_id=manager.status(profile_id).get("session_id"), enabled=enabled, source="dashboard")
    return {"ok": True, "result": result}


@router.get("/api/xiaozhi/profiles/{profile_id}/mcp/history")
def mcp_history(profile_id: UUID):
    _row_or_404(profile_id)
    return {"ok": True, "items": dispatcher.recent(profile_id)}
