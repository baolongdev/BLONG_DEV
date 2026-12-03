"""
sensors_api.py — Endpoint cảm biến: SSE /stream, LiDAR/D435i specs,
camera RGB/depth (JSON + MJPEG), perception bundle.

CAMERA: (2026-08-14) capture D435i/RGB-D chạy ở TIẾN TRÌNH RIÊNG
(camera_process.py, xem docstring ở đó) — tách ra vì tranh CPU/GIL với FSM
heartbeat của locomotion.py khi chạy chung process. camera_process.py giờ
CHỈ subscribe DDS từ realsense_rgbd_service (unitreeg1_ws, xem
docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md) — không còn tự mở /dev/video*
nào, nhưng vẫn tách process để JPEG/base64/MJPEG work không cộng dồn vào
process chính đang bận (LiDAR/occupancy/SSE/heartbeat FSM). Route camera ở
đây là PROXY HTTP loopback sang tiến trình đó (127.0.0.1:$CAMERA_PROC_PORT) —
không gọi d435i_depth trực tiếp. state_store.apply_patch() cho camera (active
camera/power) vẫn làm Ở ĐÂY (main backend) sau khi proxy thành công — main
backend là nơi DUY NHẤT ghi state.json, camera_process.py không đụng vào.
"""

import asyncio
import base64
import json
import os
import threading
import time
from typing import Optional

import httpx
from fastapi import APIRouter, File, Form, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from drivers import livox_ros2, occupancy_2d, perception_sensors, sensors
import state_store
from state_bus import state_bus
from security import authorize_websocket

router = APIRouter(tags=["sensors"])

# --- Proxy sang camera_process.py (xem docstring module) ---
CAMERA_PROC_PORT = int(os.environ.get("CAMERA_PROC_PORT", "8091"))
_CAMERA_BASE = f"http://127.0.0.1:{CAMERA_PROC_PORT}"
# Timeout ngắn cho request một-lần (JSON/binary) — worker chết/chưa lên phải
# báo lỗi nhanh, không treo request của client. Stream MJPEG dùng client
# RIÊNG bên dưới (_camera_stream_client) vì kết nối phải sống lâu.
_camera_client = httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0))
_camera_stream_client = httpx.AsyncClient(timeout=httpx.Timeout(None, connect=2.0))


async def _proxy_once(method: str, path: str, **kwargs):
    """Proxy MỘT request JSON/binary sang camera_process, forward nguyên
    status/content/content-type. Worker chưa lên hoặc đã chết → lỗi rõ ràng
    (503), không để exception rơi thành 500 khó hiểu."""
    try:
        r = await _camera_client.request(method, f"{_CAMERA_BASE}{path}", **kwargs)
    except httpx.RequestError as e:
        return JSONResponse(
            content={"ok": False, "error": f"camera process chưa sẵn sàng: {e}"},
            status_code=503,
        )
    forwarded_headers = {
        name: r.headers[name]
        for name in ("cache-control", "pragma", "x-frame-id", "x-frame-timestamp")
        if name in r.headers
    }
    return Response(
        content=r.content,
        status_code=r.status_code,
        media_type=r.headers.get("content-type"),
        headers=forwarded_headers,
    )


def _proxy_mjpeg(path: str, params: Optional[dict] = None):
    async def gen():
        try:
            async with _camera_stream_client.stream(
                "GET", f"{_CAMERA_BASE}{path}", params=params,
            ) as r:
                # chunk_size NHỎ — mặc định (None) httpx gom byte tới khi đủ
                # một ngưỡng lớn mới yield, cộng dồn độ trễ cho luồng MJPEG
                # (mỗi khung vài chục KB, gom nhiều khung mới flush ra thì
                # trình duyệt nhận được ảnh CŨ hơn thực tế). 4KB đủ nhỏ để mỗi
                # khung JPEG được relay gần như ngay khi camera_process ghi
                # ra, không đợi gom thêm khung sau.
                async for chunk in r.aiter_bytes(chunk_size=4096):
                    yield chunk
        except httpx.RequestError:
            return
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

_MAX_SSE = 8
_sse_semaphore = threading.Semaphore(_MAX_SSE)

# Trần số frame sensor gửi cho MỖI client (Hz). Khớp với throttle 16ms của
# frontend; override bằng G1_SSE_MAX_HZ.
_SSE_MAX_HZ = max(1.0, float(os.environ.get("G1_SSE_MAX_HZ", "60")))
_SSE_MIN_FRAME_GAP = 1.0 / _SSE_MAX_HZ

# Chu kỳ chờ mỗi vòng lặp SSE (giây) — dùng làm timeout cho state_bus.drain(),
# KHÔNG còn time.sleep() riêng. drain() giờ chờ bằng condition variable (đánh
# thức ngay khi có state.updated, không busy-wait) nên timeout ở đây chỉ còn
# là trần độ trễ tối đa cho sensor/system/map check — đặt bằng nửa khung phát
# sensor (_SSE_MIN_FRAME_GAP, 60Hz→16.7ms) để không cộng trễ đáng kể, nhưng
# thưa hơn nhiều so với spin 4ms cũ (giảm ~4x số lần lặp/giây mỗi kết nối,
# vốn là nguồn CPU ~110% khi có 7 SSE client). Override bằng G1_SSE_POLL_MS.
_SSE_POLL_INTERVAL = max(1.0, float(os.environ.get("G1_SSE_POLL_MS", str(int(_SSE_MIN_FRAME_GAP * 1000 / 2))))) / 1000.0

# Nhịp đẩy occupancy grid 2D (Hz). Thấp hơn nhiều so với sensor frame vì payload
# lớn hơn hàng nghìn lần và bản đồ mặt bằng thì gần như không đổi giữa hai frame
# LiDAR. 8Hz (125ms) — integrate_frame() đo thực tế ~51-75ms/lần (occupancy_2d.py)
# nên vẫn còn đệm so với chu kỳ, không sát trần như 10Hz (khớp đúng tốc độ quét
# LiDAR nhưng ăn tới 50-75% chu kỳ, dễ nghẹt lại dưới tải). Đặt 0 để tắt hẳn.
_SSE_MAP_HZ = max(0.0, float(os.environ.get("G1_SSE_MAP_HZ", "0")))
_SSE_MAP_GAP = (1.0 / _SSE_MAP_HZ) if _SSE_MAP_HZ > 0 else None


def _occupancy_requested(request: Request) -> bool:
    """Occupancy is an explicit opt-in because no default dashboard consumer
    needs the large base64 SSE event."""
    return request.query_params.get("occupancy", "").strip().lower() in {"1", "true", "yes"}


@router.get("/api/sensors/livox-mid360")
def api_livox_mid360():
    return JSONResponse(content=perception_sensors.get_livox_mid360())


@router.get("/api/sensors/livox/status")
def api_livox_status():
    return JSONResponse(content=livox_ros2.get_status())


@router.get("/api/sensors/livox/pointcloud")
def api_livox_pointcloud(seq: Optional[int] = Query(None)):
    """Point cloud binary. Kèm X-Cloud-Seq để client bỏ qua frame chưa đổi.

    Client gửi ?seq=<số đã có>; nếu LiDAR chưa có frame mới thì trả 204 rỗng
    thay vì đẩy lại 200-400 KB. Trình duyệt poll 5 Hz nhưng LiDAR chỉ 10 Hz và
    có lúc ngưng, nên rất nhiều lượt poll đang tải lại đúng dữ liệu cũ — đó là
    phần lớn cảm giác lag.
    """
    cur = livox_ros2.get_frame_seq()
    if seq is not None and seq == cur:
        return Response(content=b"", status_code=204,
                        headers={"X-Cloud-Seq": str(cur)})
    data_seq, data = livox_ros2.get_pointcloud_binary()
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(content=data, media_type="application/octet-stream",
                    headers={"X-Cloud-Seq": str(data_seq)})


@router.get("/api/sensors/battery")
def api_battery():
    """Pin robot: SOC, SOH, điện áp, dòng, nhiệt độ, cell.

    connected=False nghĩa là mất tin BMS — KHÔNG phải pin cạn.
    """
    from drivers import battery
    return JSONResponse(content=battery.get_battery())


@router.get("/api/sensors/audio")
def api_audio():
    """Âm thanh: âm lượng loa (RPC audiohub) + PCM mic multicast UDP.

    mic_streaming=False là BÌNH THƯỜNG — mic chỉ phát khi firmware bật ghi âm.
    """
    from drivers import audio
    return JSONResponse(content=audio.get_audio())


class AudioVolumeRequest(BaseModel):
    volume: int


@router.post("/api/sensors/audio/volume")
def api_audio_volume(payload: AudioVolumeRequest):
    """Set G1 speaker volume, 0–100, through Unitree AudioClient."""
    from drivers import audio
    value = max(0, min(100, payload.volume))
    return JSONResponse(content=audio.set_volume(value))


@router.post("/api/sensors/audio/play")
async def api_audio_play(file: UploadFile = File(...)):
    """Upload file WAV và phát ra loa robot.

    Tự chuyển về 16 kHz mono 16-bit (định dạng duy nhất robot nhận). Trả 200
    kèm ok=False khi file sai định dạng — đó là kết quả bình thường của một lần
    chọn nhầm file, không phải lỗi HTTP.
    """
    from drivers import audio
    raw = await file.read()
    return JSONResponse(content=audio.play_wav_bytes(raw, name="dashboard"))


@router.post("/api/sensors/audio/stop")
def api_audio_stop():
    """Dừng phát ngay."""
    from drivers import audio
    return JSONResponse(content=audio.stop_play())


class AudioLibraryNameRequest(BaseModel):
    name: str


class AudioLibraryRenameRequest(BaseModel):
    name: str
    new_name: str


@router.get("/api/sensors/audio/library")
def api_audio_library_list():
    """Danh sách WAV trong audio_library, gồm cả các voice pack thư mục con."""
    from drivers import audio
    return JSONResponse(content=audio.list_library())


@router.post("/api/sensors/audio/library")
async def api_audio_library_upload(file: UploadFile = File(...), name: str = Form(...)):
    """Upload file WAV và LƯU vào thư viện (khác /audio/play: không phát ngay).
    Tự chuyển về 16kHz mono 16-bit trước khi lưu — phát lại sau này không cần
    convert nữa."""
    from drivers import audio
    raw = await file.read()
    return JSONResponse(content=audio.save_to_library(raw, name))


@router.delete("/api/sensors/audio/library/{name}")
def api_audio_library_delete(name: str):
    from drivers import audio
    return JSONResponse(content=audio.delete_from_library(name))


@router.post("/api/sensors/audio/library/rename")
def api_audio_library_rename(req: AudioLibraryRenameRequest):
    from drivers import audio
    return JSONResponse(content=audio.rename_in_library(req.name, req.new_name))


@router.post("/api/sensors/audio/library/play")
def api_audio_library_play(req: AudioLibraryNameRequest):
    """Phát một file đã lưu trong thư viện ra loa robot."""
    from drivers import audio
    return JSONResponse(content=audio.play_from_library(req.name))


@router.websocket("/api/sensors/audio/mic/ws")
async def ws_audio_mic(websocket: WebSocket):
    """Push-to-talk: nhận PCM 16kHz/mono/16-bit từng khối nhỏ từ trình duyệt
    (đã tự resample, xem AudioPanel.jsx), forward thẳng ra loa robot qua
    drivers/audio.py's PlayStream() — xem docstring stream_mic_chunk() ở đó.

    asyncio.to_thread() cho MỌI lệnh gọi audio.*: đây là RPC đồng bộ
    (unitree_sdk2py), gọi thẳng trong handler async này sẽ chặn CẢ event loop
    (mọi SSE/API khác) tới khi RPC xong — không chấp nhận được cho một stream
    có thể kéo dài nhiều giây.
    """
    from drivers import audio
    denied = authorize_websocket(websocket)
    if denied is not None:
        await websocket.close(code=4401, reason=denied.body.decode("utf-8"))
        return
    await websocket.accept()
    started = await asyncio.to_thread(audio.start_mic_stream)
    if not started.get("ok"):
        await websocket.send_json(started)
        await websocket.close()
        return
    try:
        while True:
            chunk = await websocket.receive_bytes()
            result = await asyncio.to_thread(audio.stream_mic_chunk, chunk)
            if not result.get("ok"):
                await websocket.send_json(result)
                break
    except WebSocketDisconnect:
        pass
    finally:
        await asyncio.to_thread(audio.stop_mic_stream)


@router.websocket("/api/sensors/audio/mic/stream")
async def ws_audio_mic_stream(websocket: WebSocket):
    """Robot microphone PCM stream -> dashboard.

    The backend listens to the G1 microphone multicast transport. It never
    fabricates audio and keeps only a small latest-frame buffer per process.
    Frames are PCM 16-bit mono at the Unitree audio stream rate (16 kHz).
    """
    from drivers import audio
    denied = authorize_websocket(websocket)
    if denied is not None:
        await websocket.close(code=4401, reason=denied.body.decode("utf-8"))
        return
    await websocket.accept()
    last_seq = 0
    try:
        await websocket.send_json({"ok": True, "sample_rate": 16000, "channels": 1, "format": "pcm_s16le"})
        while True:
            frame = await asyncio.to_thread(audio.wait_mic_frame, last_seq, 1.0)
            if frame is None:
                continue
            last_seq, payload = frame
            await websocket.send_bytes(payload)
    except WebSocketDisconnect:
        pass


@router.get("/api/sensors/d435i")
def api_d435i():
    return JSONResponse(content=perception_sensors.get_d435i())


@router.get("/api/sensors/d435i/depth")
async def api_d435i_depth(meta: Optional[int] = Query(None)):
    params = {"meta": meta} if meta else None
    return await _proxy_once("GET", "/api/sensors/d435i/depth", params=params)


@router.get("/api/sensors/d435i/depth/frame.jpg")
async def api_d435i_depth_frame_jpeg():
    return await _proxy_once("GET", "/api/sensors/d435i/depth/frame.jpg")


@router.get("/api/sensors/d435i/depth/points")
async def api_d435i_depth_points(stride: int = Query(8)):
    return await _proxy_once("GET", "/api/sensors/d435i/depth/points", params={"stride": stride})


@router.get("/api/sensors/d435i/depth/points.bin")
async def api_d435i_depth_points_bin(stride: int = Query(4)):
    return await _proxy_once("GET", "/api/sensors/d435i/depth/points.bin", params={"stride": stride})


@router.get("/api/sensors/d435i/depth/mjpeg")
def api_d435i_depth_mjpeg():
    return _proxy_mjpeg("/api/sensors/d435i/depth/mjpeg")


@router.get("/api/sensors/cameras")
async def api_cameras():
    return await _proxy_once("GET", "/api/sensors/cameras")


@router.post("/api/sensors/cameras/active")
async def api_cameras_active(request: Request):
    resp = await _proxy_once(
        "POST", "/api/sensors/cameras/active",
        content=await request.body(),
        headers={"content-type": request.headers.get("content-type", "application/json")},
        params=dict(request.query_params),
    )
    try:
        data = json.loads(resp.body)
    except Exception:
        return resp
    if data.get("ok"):
        state_store.apply_patch({"camera": {"activeId": data.get("active_camera_id")}})
    return resp


@router.get("/api/sensors/d435i/color")
async def api_d435i_color(
    camera: Optional[str] = Query(None),
    meta: Optional[int] = Query(None),
):
    params = {}
    if camera:
        params["camera"] = camera
    if meta:
        params["meta"] = meta
    return await _proxy_once("GET", "/api/sensors/d435i/color", params=params or None)


@router.get("/api/sensors/d435i/color/frame.jpg")
async def api_d435i_color_frame_jpeg(camera: Optional[str] = Query(None)):
    params = {"camera": camera} if camera else None
    return await _proxy_once("GET", "/api/sensors/d435i/color/frame.jpg", params=params)


@router.post("/api/sensors/cameras/power")
async def api_cameras_power(request: Request):
    resp = await _proxy_once(
        "POST", "/api/sensors/cameras/power",
        content=await request.body(),
        headers={"content-type": request.headers.get("content-type", "application/json")},
        params=dict(request.query_params),
    )
    try:
        data = json.loads(resp.body)
    except Exception:
        return resp
    if data.get("ok"):
        state_store.apply_patch({"camera": {"power": bool(data.get("powered"))}})
    return resp


@router.get("/api/sensors/d435i/color/mjpeg")
def api_d435i_color_mjpeg(camera: Optional[str] = Query(None)):
    return _proxy_mjpeg("/api/sensors/d435i/color/mjpeg", params={"camera": camera} if camera else None)


@router.get("/api/sensors/merged-fov")
def api_merged_fov():
    return JSONResponse(content=perception_sensors.get_merged_fov())


# --- FoundationPose — (2026-08-19) proxy sang camera_process.py, xem docstring
# module (đầu file) + camera_process.py/drivers/foundationpose_dds.py. Cùng
# lý do/cùng cơ chế proxy với camera RGB/Depth ở trên — route ở đây CHỈ
# forward, subscriber DDS lười (start khi có request đầu tiên, tự tắt khi
# không ai xem) sống ở camera_process.py.

@router.get("/api/perception/foundationpose/pose")
async def api_foundationpose_pose():
    resp = await _proxy_once("GET", "/api/perception/foundationpose/pose")
    if resp.status_code == 200:
        try:
            data = json.loads(resp.body)
            from drivers import audio_events
            audio_events.observe_target(bool(data.get("running")))
        except (TypeError, ValueError):
            pass
    return resp


@router.get("/api/perception/foundationpose/frame")
async def api_foundationpose_frame():
    return await _proxy_once("GET", "/api/perception/foundationpose/frame")


@router.get("/api/perception/foundationpose/mjpeg")
def api_foundationpose_mjpeg():
    return _proxy_mjpeg("/api/perception/foundationpose/mjpeg")


@router.post("/api/perception/foundationpose/start")
async def api_foundationpose_start():
    resp = await _proxy_once("POST", "/api/perception/foundationpose/start")
    if resp.status_code < 300:
        try:
            data = json.loads(resp.body)
            if data.get("ok"):
                from drivers import audio_events
                audio_events.emit("detectionStarted")
        except (TypeError, ValueError):
            pass
    return resp


@router.post("/api/perception/foundationpose/reset")
async def api_foundationpose_reset():
    return await _proxy_once("POST", "/api/perception/foundationpose/reset")


@router.post("/api/perception/foundationpose/stop")
async def api_foundationpose_stop():
    return await _proxy_once("POST", "/api/perception/foundationpose/stop")


@router.get("/api/sensors/perception")
def api_perception():
    return JSONResponse(content=perception_sensors.get_perception_bundle())


@router.get("/api/sensors/imu")
def api_imu():
    """IMU roll/pitch/yaw (rad, từ rt/lowstate — xem sensors.py's snapshot_from_lowstate).
    Dùng cho khối "Di chuyển" ở panel Kịch bản giữ hướng thẳng bằng yaw lúc
    tiến/lùi/né trái/phải (xem frontend/.../hooks/useScriptRunner.js's
    runMove) — poll đơn giản qua GET, không cần mở SSE chỉ để đọc 3 số."""
    snap = sensors.get_latest()
    rpy = snap.get("rpy")
    return JSONResponse(content={
        "ok": True,
        "connected": snap.get("connected", False),
        "rpy": rpy,
        "yaw": rpy[2] if rpy else None,
        "ts": snap.get("ts", 0),
    })


@router.get("/api/health")
def api_health():
    snap = sensors.get_latest()
    return JSONResponse(content={
        "status": "ok",
        "connected": snap.get("connected", False),
        "error": snap.get("error"),
        "timestamp": snap.get("ts", 0),
        "sse_active": _sse_semaphore._value if hasattr(_sse_semaphore, '_value') else "unknown",
    })


_frame_lock = threading.Lock()
_frame_cache_ts = None
_frame_cache_json = None


def _sensor_frame_json(snap: dict) -> str:
    """Serialize snapshot cảm biến, cache theo `ts`.

    Mở nhiều tab (dashboard + pose) là mỗi tab một generator SSE; không cache
    thì cùng một frame bị json_safe + dumps lại cho từng subscriber.
    """
    global _frame_cache_ts, _frame_cache_json  # noqa: PLW0603

    ts = snap.get("ts")
    with _frame_lock:
        if ts is not None and ts == _frame_cache_ts:
            return _frame_cache_json

    payload = json.dumps(sensors.json_safe(snap))
    with _frame_lock:
        _frame_cache_ts = ts
        _frame_cache_json = payload
    return payload


def _sse_stream(request: Request):
    """SSE: pushes typed events for sensor data, shared state, and device status.

    Events:
        event: snapshot        — full initial state on connect
        event: sensor.updated  — real-time sensor frame
        event: state.updated   — shared state changed (revision, patch)
        event: device.status   — device online/offline
    """
    occupancy_requested = _occupancy_requested(request)
    if not _sse_semaphore.acquire(blocking=False):
        headers = {
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Content-Type": "text/event-stream",
            "X-Accel-Buffering": "no",
        }
        return StreamingResponse(
            iter([f"data: {json.dumps({'error': f'too many SSE connections (max {_MAX_SSE})'})}\n\n"]),
            status_code=429,
            media_type="text/event-stream",
            headers=headers,
        )

    headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }

    def gen():
        subscriber_id = None
        try:
            subscriber_id, subscriber_queue = state_bus.subscribe()
            if not subscriber_id:
                yield f"data: {json.dumps({'error': 'too many subscribers'})}\n\n"
                return
            print(f"[SSE] subscriber {subscriber_id} connected")

            from drivers.system_monitor import get_system_stats

            snapshot = state_bus.build_snapshot_frame()
            snap = sensors.get_latest()
            payload = sensors.json_safe(snap)
            snapshot["sensor"] = payload
            snapshot["system"] = get_system_stats()
            yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"

            last_sensor_ts = snap.get("ts")
            last_sensor_emit = 0.0
            last_system_emit = 0.0
            last_map_emit = 0.0
            last_map_version = -1

            while True:
                # drain() tự chờ (condition variable, không busy-wait) tới
                # _SSE_POLL_INTERVAL nếu chưa có state event nào — đây CHÍNH
                # LÀ nhịp nghỉ của vòng lặp, không cần time.sleep() riêng nữa
                # (spin-poll 4ms cũ là nguồn CPU ~110% khi có nhiều SSE client).
                batch = state_bus.drain(subscriber_id, timeout=_SSE_POLL_INTERVAL)
                for event in batch:
                    yield f"event: {event['event']}\ndata: {json.dumps(event['data'])}\n\n"

                now = time.monotonic()

                snap = sensors.get_latest()
                ts = snap.get("ts")
                # Trần phát: nguồn có thể nhanh hơn nhiều (binary C++ in
                # ~500Hz) — đẩy hết ra chỉ làm nghẽn browser chứ không mượt hơn.
                if ts != last_sensor_ts and (now - last_sensor_emit) >= _SSE_MIN_FRAME_GAP:
                    last_sensor_ts = ts
                    last_sensor_emit = now
                    yield f"event: sensor.updated\ndata: {_sensor_frame_json(snap)}\n\n"

                if now - last_system_emit >= 0.5:
                    last_system_emit = now
                    # get_system_stats() đọc cache của thread nền → non-blocking.
                    sys_stats = get_system_stats()
                    yield f"event: system.updated\ndata: {json.dumps(sys_stats)}\n\n"

                # ── occupancy grid 2D ──
                # Gửi base64 (không phải binary thô) vì SSE là giao thức text:
                # byte 0x00 và 0x0a trong grid sẽ cắt đứt frame event. Frontend
                # giải bằng atob() trong useTrackedObstacles.
                #
                # Chỉ gửi khi bản đồ THỰC SỰ đổi version: robot đứng yên thì
                # grid không đổi, đẩy lại 200 KB mỗi 200ms là vô nghĩa.
                if occupancy_requested and _SSE_MAP_GAP is not None and (now - last_map_emit) >= _SSE_MAP_GAP:
                    last_map_emit = now
                    try:
                        # get_grid_wire() giờ CHỈ ĐỌC (occupancy_2d.start() gộp
                        # frame ở vòng nền riêng, nhịp INTEGRATE_HZ cố định) —
                        # version đọc trước/sau lệnh gọi này không còn lệch
                        # nhau nữa, khỏi phải đọc lại sau như trước.
                        version = occupancy_2d.get_map_version()
                        if version != last_map_version:
                            wire = occupancy_2d.get_grid_wire()
                            if wire:
                                last_map_version = version
                                b64 = base64.b64encode(wire).decode("ascii")
                                yield f"event: occupancy2d\ndata: {b64}\n\n"
                    except Exception as e:
                        # Bản đồ lỗi không được làm sập cả stream cảm biến.
                        print(f"[SSE] occupancy2d error: {e}")
        except Exception as e:
            print(f"[SSE] subscriber error: {e}")
        finally:
            if subscriber_id is not None:
                state_bus.unsubscribe(subscriber_id)
                print(f"[SSE] subscriber {subscriber_id} disconnected")
            _sse_semaphore.release()

    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)


@router.get("/api/stream")
def stream_canonical(request: Request):
    """Canonical SSE endpoint. Frontend should use this."""
    return _sse_stream(request)


@router.get("/stream")
def stream_deprecated(request: Request):
    """Deprecated: use /api/stream instead. Kept for backward compatibility."""
    return _sse_stream(request)
