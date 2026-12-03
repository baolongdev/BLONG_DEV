#!/usr/bin/env python3
"""
G1 Sensor Dashboard Server — FastAPI app + entrypoint.

API-only backend for Unitree G1 monitoring dashboard.
Serves JSON API and SSE stream. Does NOT serve frontend HTML/static files.

Frontend is served separately:
  - Dev:     Next.js dev server (port 3001)
  - Prod:    Nginx reverse proxy (port 80 → frontend/out + /api/* → :8080)

Usage:
    python backend/server.py <networkInterface>
    python backend/server.py <networkInterface> --port 8080
"""

import argparse
import faulthandler
import logging
import math
import os
import json
import signal
import sys

# `kill -USR1 <pid>` in stack của MỌI thread ra stderr. Rẻ (chỉ cài handler,
# không tốn gì khi không dùng) và là cách duy nhất nhìn thấy thread nào đang
# kẹt ở đâu khi một luồng nền chết im lặng — py-spy trên máy này cần sudo.
try:
    faulthandler.register(signal.SIGUSR1, all_threads=True)
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Apply before any Unitree DDS entity is created.  The dashboard owns several
# RPC services in one process; without separate participants, sport replies
# can be lost and locomotion reports SDK timeout 3104 intermittently.
try:
    from drivers import dds_fix  # noqa: F401
except Exception as exc:
    print(f"[dds] warning: RPC participant isolation unavailable: {exc}")

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

import config
from api import sensors_api
from api import processing_api
from api import state_api
from api import map2d_api
from api import locomotion_api
from api import arm_api
from api import joint_control_api
from api import hand_api
from api import extended_vacuum_hand_api
from api import script_api
from api import speech_api
# navigation_api — scaffold cho g1_nav_web_bridge (CHƯA tồn tại, xem
# docstring api/navigation_api.py) — mount an toàn song song stack cũ
# (locomotion_api/map2d_api), không route nào trùng, không đụng gì tới stack
# đang chạy thật.
from api import navigation_api
from api import xiaozhi_api
from api.errors import normalize_error_payload
# foundationpose_api — (2026-08-19) CHUYỂN sang camera_process.py, KHÔNG còn
# mount ở đây — xem docstring camera_process.py + drivers/foundationpose_dds.py
# (lý do: tách MJPEG overlay serialize + DDS callback khỏi process chính đang
# bận FSM/joint control, giống RGB/Depth đã tách trước đó). sensors_api.py
# proxy các route /api/perception/foundationpose/* sang camera_process.
from drivers import sensors
import state_store
from state_bus import state_bus
from security import (authorize_http, login as create_session, logout as destroy_session,
                      origin_allowed, session_status, issue_ws_ticket, validate_startup_security)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_startup_security()
    state_store.set_change_callback(state_bus.publish_state)

    try:
        state_store.init_state()
        # Seed state_bus's in-memory shared_state from the just-loaded
        # state.json — without this, state_bus keeps its {} default (its
        # own cache is only ever written by publish_state(), called from
        # state_store's change callback on the FIRST mutation) until
        # something else happens to change shared state. Any SSE client
        # that connects before that first mutation gets an EMPTY snapshot
        # (sharedState: {}), so every synced setting (audioAlerts, etc.)
        # renders as "unset" right after a fresh backend start.
        full = state_store.get_full_snapshot()
        state_bus.publish_state({}, full["revision"], full["sharedState"])
        try:
            from xiaozhi.connection_manager import manager as xiaozhi_manager
            await xiaozhi_manager.restore_auto_connections()
        except Exception as e:
            print(f"[startup] failed to restore Xiaozhi connections: {e}")
        if os.environ.get("G1_XIAOZHI_OFFLINE_WAKE", "1").lower() not in {"0", "false", "no"}:
            from xiaozhi.offline_wake import service as offline_wake
            offline_wake.start()
    except Exception as e:
        print(f"[startup] failed to load state: {e}")
    yield
    # Locomotion TRƯỚC TIÊN: tắt server thì việc đầu tiên phải là dừng robot,
    # không phải dọn camera. Nếu đang đi mà tiến trình chết thì robot vẫn đi
    # tiếp (Move dùng continous_move → duration=864000s, không có watchdog).
    try:
        from drivers import locomotion
        locomotion.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop locomotion: {e}")
    try:
        from drivers import arm
        arm.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop arm: {e}")
    try:
        from drivers import joint_control
        joint_control.stop()  # đồng bộ, tự release() an toàn nếu đang engage
    except Exception as e:
        print(f"[shutdown] failed to stop joint_control: {e}")
    try:
        from drivers import inspire_hand
        inspire_hand.stop()  # đồng bộ, tự release() an toàn nếu đang engage
    except Exception as e:
        print(f"[shutdown] failed to stop inspire_hand: {e}")
    try:
        from drivers import camera_supervisor
        camera_supervisor.stop()  # SIGTERM/SIGKILL camera_process.py, chờ xong
    except Exception as e:
        print(f"[shutdown] failed to stop camera_process: {e}")
    try:
        from drivers import livox_ros2
        livox_ros2.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop LiDAR: {e}")
    try:
        from drivers import occupancy_2d
        occupancy_2d.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop occupancy2d integrate loop: {e}")
    try:
        from drivers import battery
        battery.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop battery reader: {e}")
    try:
        from drivers import audio_monitor
        audio_monitor.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop audio event monitor: {e}")
    try:
        from drivers import audio_events
        audio_events.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop audio event dispatcher: {e}")
    try:
        from drivers import audio
        audio.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop audio reader: {e}")
    try:
        from drivers import odometry
        odometry.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop odometry: {e}")
    try:
        from xiaozhi.offline_wake import service as offline_wake
        await offline_wake.stop()
    except Exception as e:
        print(f"[shutdown] failed to stop offline wake detector: {e}")
    try:
        from xiaozhi.connection_manager import manager as xiaozhi_manager
        await xiaozhi_manager.shutdown()
    except Exception as e:
        print(f"[shutdown] failed to stop Xiaozhi connections: {e}")


def create_app() -> FastAPI:
    docs_url = os.environ.get("G1_DOCS_URL", "/docs")
    redoc_url = os.environ.get("G1_REDOC_URL", "/redoc")

    app = FastAPI(
        title="Unitree G1 Dashboard API",
        description="Real-time monitoring API for Unitree G1 humanoid robot (read-only, no control)",
        version="3.0.0",
        docs_url=docs_url if docs_url else None,
        redoc_url=redoc_url if redoc_url else None,
        lifespan=lifespan,
    )

    # CORS is an explicit allowlist. Wildcard origins cannot be combined with
    # credentialed session cookies and are unsafe for a control API.
    extra = os.environ.get("G1_ALLOWED_ORIGINS", os.environ.get("G1_CORS_ORIGINS", "")).strip()
    if extra:
        cors_origins = [o.strip() for o in extra.split(",") if o.strip()]
    else:
        cors_origins = ["http://localhost:3001", "http://127.0.0.1:3001"]

    cors_allow_all = (
        os.environ.get("G1_CORS_ALLOW_ALL", "0").strip().lower()
        in {"1", "true", "yes"}
        and os.environ.get("G1_ENV", "production").strip().lower()
        in {"development", "test"}
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[] if cors_allow_all else cors_origins,
        allow_origin_regex=r".*" if cors_allow_all else None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Robot-Token", "X-Operator-Token", "X-CSRF-Token"],
        # X-Map-Version: viewer đọc để bỏ qua tải lại map chưa đổi (dev cross-origin
        # không đọc được header nếu không expose).
        # X-Cloud-Seq: LivoxPointCloud3D đọc để bỏ qua cloud chưa đổi. Không
        # expose thì trình duyệt trả null ở dev cross-origin và client sẽ tải
        # lại vài trăm KB mỗi vòng poll như cũ.
        expose_headers=["Cache-Control", "X-Accel-Buffering", "X-Map-Version",
                        "X-Cloud-Seq", "X-Frame-Id", "X-Frame-Timestamp"],
        # FastAPI mặc định 600s (10 phút) — trình duyệt CACHE kết quả preflight
        # (OPTIONS) trong ngần ấy thời gian, kể cả sau khi server đã sửa xong
        # CORS (đã gặp thật: sửa allow_methods xong, browser vẫn báo lỗi CORS
        # y hệt cũ tới 10 phút vì không hỏi lại preflight). 10s đủ ngắn để một
        # lần sửa+deploy có hiệu lực gần như ngay, vẫn đủ dài để tránh preflight
        # lặp lại mỗi request trong lúc dùng bình thường.
        max_age=10,
    )

    # ── Request-validation errors must always be serializable ──
    # FastAPI's default handler renders jsonable_encoder(exc.errors()), and
    # each error carries the offending `input` value verbatim. Python's json
    # decoder accepts the non-standard NaN/Infinity/-Infinity literals, so a
    # client CAN post one; the moment any validator rejects such a value (e.g.
    # navigation_api.GoalRequest's finiteness check) the error report itself
    # contains a float json.dumps refuses to emit — "Out of range float values
    # are not JSON compliant" — and the clean 4xx turns into a 500. Stringify
    # non-finite floats inside the error payload so the rejection reaches the
    # client as the 4xx it is meant to be.
    def _json_safe(obj):
        if isinstance(obj, float) and not math.isfinite(obj):
            return repr(obj)
        if isinstance(obj, dict):
            return {k: _json_safe(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [_json_safe(v) for v in obj]
        return obj

    @app.exception_handler(RequestValidationError)
    async def _on_request_validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=normalize_error_payload({
                "detail": jsonable_encoder(_json_safe(exc.errors())),
                "message": "Request validation failed",
            }, 422),
        )

    @app.exception_handler(HTTPException)
    async def _on_http_error(request: Request, exc: HTTPException):
        detail = exc.detail
        content = {"detail": detail} if not isinstance(detail, dict) else dict(detail)
        if isinstance(detail, str):
            content["message"] = detail
        return JSONResponse(
            status_code=exc.status_code,
            content=normalize_error_payload(content, exc.status_code),
            headers=exc.headers,
        )

    @app.middleware("http")
    async def _normalize_api_errors(request: Request, call_next):
        """Apply the contract to legacy route/driver dictionaries at the edge."""
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            return response

        media_type = response.headers.get("content-type", "")
        if "application/json" not in media_type:
            return response
        try:
            body = getattr(response, "body", None)
            if body is None:
                chunks = []
                async for chunk in response.body_iterator:
                    chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
                body = b"".join(chunks)
            payload = json.loads(body)
            normalized = normalize_error_payload(payload, response.status_code)
            if normalized == payload:
                # Preserve repeated Set-Cookie headers (session + CSRF). A
                # dict(response.headers) collapses them and silently drops
                # the CSRF cookie during login.
                replacement = Response(content=body, status_code=response.status_code,
                                       media_type="application/json")
                replacement.raw_headers = [
                    (key, value) for key, value in response.raw_headers
                    if key.lower() != b"content-length"
                ]
                replacement.raw_headers.append((b"content-length", str(len(body)).encode()))
                return replacement
            headers = dict(response.headers)
            headers.pop("content-length", None)
            return JSONResponse(
                content=normalized,
                status_code=response.status_code,
                headers=headers,
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            return response

    @app.middleware("http")
    async def _authorize_control_api(request: Request, call_next):
        denied = authorize_http(request)
        if denied is not None:
            return denied
        return await call_next(request)

    # ── Root: JSON service metadata (NOT HTML) ──
    @app.get("/", tags=["meta"])
    def root():
        return JSONResponse(content={
            "service": "unitree-g1-dashboard-api",
            "ok": True,
            "version": "3.0.0",
            "api": "/api",
            "health": "/api/health",
            "state": "/api/state",
            "stream": "/api/stream",
            "docs": docs_url or None,
        })

    @app.post("/api/auth/login", tags=["auth"])
    async def auth_login(request: Request):
        if not origin_allowed(request.headers.get("origin")):
            return JSONResponse({"ok": False, "error": "origin is not allowed"}, status_code=403)
        try:
            data = await request.json()
        except Exception:
            data = {}
        username = str(data.get("username", ""))
        password = str(data.get("password", ""))
        response = JSONResponse({"ok": True})
        if not create_session(username, password, response, request):
            response = JSONResponse({"ok": False, "error": "invalid credentials"}, status_code=401)
        return response

    @app.get("/api/auth/session", tags=["auth"])
    async def auth_session(request: Request):
        return {"ok": True, "authenticated": session_status(request)}

    @app.post("/api/auth/ws-ticket", tags=["auth"])
    async def auth_ws_ticket(request: Request):
        if not origin_allowed(request.headers.get("origin")):
            return JSONResponse({"ok": False, "error": "origin is not allowed"}, status_code=403)
        if not session_status(request):
            return JSONResponse({"ok": False, "error": "authentication required"}, status_code=401)
        if os.environ.get("G1_AUTH_MODE", "required").strip().lower() == "disabled":
            return {"ok": True, "ticket": "development-bypass"}
        try:
            return {"ok": True, "ticket": issue_ws_ticket(request)}
        except PermissionError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=401)

    @app.post("/api/auth/logout", tags=["auth"])
    async def auth_logout(request: Request):
        response = JSONResponse({"ok": True})
        destroy_session(request, response)
        return response

    # ── Include API routers ──
    app.include_router(state_api.router)
    app.include_router(sensors_api.router)
    app.include_router(processing_api.router)
    app.include_router(map2d_api.router)
    app.include_router(locomotion_api.router)
    app.include_router(arm_api.router)
    app.include_router(joint_control_api.router)
    app.include_router(extended_vacuum_hand_api.router)
    app.include_router(hand_api.router)
    app.include_router(script_api.router)
    app.include_router(speech_api.router)
    app.include_router(navigation_api.router)
    app.include_router(xiaozhi_api.router)
    # FastAPI/Starlette 1.3 can keep WebSocket routes inside an included
    # router that is not matched correctly by the standalone Uvicorn upgrade
    # path. Mount the audio gateway explicitly as an application route while
    # keeping the REST Xiaozhi API in its normal router.
    app.add_api_websocket_route(
        "/api/xiaozhi/profiles/{profile_id}/audio/stream",
        xiaozhi_api.audio_stream,
        name="xiaozhi_audio_stream",
    )

    return app


app = create_app()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("iface", nargs="?", default=None,
                    help="network interface (auto-detect if omitted)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()

    iface, note = config.resolve_iface(args.iface)
    if note:
        print(f"INFO: {note}")

    # Get interface IP address
    iface_ip = "unknown"
    try:
        import socket, struct, fcntl
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ip_bytes = fcntl.ioctl(
            sock.fileno(),
            0x8915,  # SIOCGIFADDR
            struct.pack("256s", iface[:15].encode())
        )
        iface_ip = socket.inet_ntoa(ip_bytes[20:24])
        sock.close()
    except Exception:
        pass

    sensors.start_reader(iface)

    try:
        from drivers import livox_ros2
        livox_ros2.start(iface)
    except Exception as e:
        print(f"[livox] Failed to start ROS2 subscriber: {e}")

    # FoundationPose — (2026-08-19) CHUYỂN sang camera_process.py (mount +
    # configure() lười, xem docstring ở đó), KHÔNG còn start() ở process
    # chính này nữa.

    # Odometry: bắt buộc cho bản đồ 2D tích luỹ — không có pose thì mọi frame
    # LiDAR dồn về gốc toạ độ và occupancy_2d sẽ bỏ qua hết.
    try:
        from drivers import odometry
        odometry.start(iface)
    except Exception as e:
        print(f"[odom] Failed to start odometry subscriber: {e}")

    # Gộp frame vào bản đồ 2D ở nhịp CỐ ĐỊNH, độc lập với ai đang xem trang
    # Mapping — trước đây việc này bị kéo theo nhịp của SSE/costmap poll nên
    # bản đồ dựng lại không đều (xem occupancy_2d.start()).
    try:
        from drivers import occupancy_2d
        occupancy_2d.start()
    except Exception as e:
        print(f"[occ2d] Failed to start integrate loop: {e}")

    try:
        from drivers import battery
        battery.start(iface)
    except Exception as e:
        print(f"[bms] Failed to start battery reader: {e}")

    try:
        from drivers import audio
        audio.start(iface)
    except Exception as e:
        print(f"[audio] Failed to start audio reader: {e}")

    try:
        from drivers import audio_monitor
        audio_monitor.start()
    except Exception as e:
        print(f"[audio] Failed to start audio event monitor: {e}")

    # Locomotion: khởi tạo ở trạng thái DISARMED — mở dashboard không làm robot
    # đi. Phải sau odometry vì follower cần pose.
    try:
        from drivers import locomotion
        locomotion.start(iface)
    except Exception as e:
        print(f"[loco] Failed to start locomotion: {e}")

    # Start Nav2 lifecycle/control-state synchronization eagerly. Previously
    # this only started after the first GET /api/navigation/state, so a script
    # could fail with nav2_not_armed merely because the Nav2 panel had not yet
    # been opened after a backend restart.
    try:
        navigation_api.start_background()
        # Nav2 lifecycle autostart only activates Nav2 nodes.  The global
        # costmap also needs Unitree SLAM to publish map->odom; production
        # ``make start`` opts into this one-shot, non-motion bootstrap.
        navigation_api.start_mapping_on_boot()
    except Exception as e:
        print(f"[nav2] Failed to start background synchronization: {e}")

    # Arm: độc lập với locomotion (DDS/FSM riêng, xem drivers/arm.py) — không
    # cần đợi locomotion xong, nhưng đặt SAU để lỗi (nếu có) không che log walk.
    try:
        from drivers import arm
        arm.start(iface)
    except Exception as e:
        print(f"[arm] Failed to start arm: {e}")

    # Joint control: CHỈ import lớp/hằng số — KHÔNG dựng ArmJointController
    # (đo được: dựng thôi, chưa engage, đã mở subscriber rt/lowstate ~1000Hz
    # làm chết FSM RPC của locomotion, xem drivers/joint_control.py). Instance
    # thật chỉ sinh ra lúc engage() (người dùng tự bấm).
    try:
        from drivers import joint_control
        joint_control.start(iface)
    except Exception as e:
        print(f"[joints] Failed to start joint_control: {e}")

    # Inspire hand (rt/inspire/cmd, ngón tay) — CÙNG kỷ luật lazy-init như
    # joint_control ở trên (xem drivers/inspire_hand.py docstring): chỉ init
    # DDS factory chung, KHÔNG mở subscriber thật cho tới engage().
    try:
        from drivers import inspire_hand
        inspire_hand.start(iface)
    except Exception as e:
        print(f"[hand] Failed to start inspire_hand: {e}")

    # Camera: (2026-08-14) camera_process.py giờ CHỈ subscribe DDS từ
    # realsense_rgbd_service (unitreeg1_ws) — không mở /dev/video* nào nữa
    # (xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md), nên bật lại spawn
    # process này. Vẫn tách process riêng (không chạy chung với locomotion)
    # vì JPEG/base64/MJPEG work không nên cộng dồn vào process chính đang
    # bận (LiDAR/occupancy/SSE/heartbeat FSM), dù bản thân việc SUBSCRIBE DDS
    # nhẹ hơn hẳn capture V4L2/RealSense cũ.
    try:
        from drivers import camera_supervisor
        camera_supervisor.start(iface)
    except Exception as e:
        print(f"[camera-supervisor] Failed to start camera_process: {e}")

    bin_info = config.BIN if config.BIN else "NOT FOUND (set G1_SENSOR_BIN or build in SDK root)"
    print(f"\n{'='*60}")
    print(f"  G1 Dashboard Backend v3.0.0")
    print(f"{'='*60}")
    print(f"  API server : http://{iface_ip}:{args.port}")
    print(f"  Interface  : {iface} ({iface_ip})")
    print(f"  Sensor bin : {bin_info}")
    print(f"  SSE poll   : {os.environ.get('G1_SSE_POLL_MS', '4')}ms")
    print(f"  Sensor Hz  : {os.environ.get('G1_SENSOR_HZ', '50')}Hz")
    print(f"{'='*60}\n")
    if os.name == "posix" and config.iface_state(iface) != "up":
        print(f"WARNING: {iface} is not UP — no robot data until interface is linked")
        print("  Hint: on G1 onboard PC use eth1 (192.168.123.x robot LAN)")

    import uvicorn

    class _ShutdownFilter(logging.Filter):
        def filter(self, record):
            msg = record.getMessage()
            if "CancelledError" in msg and ("capture_signals" in msg or "lifespan" in msg):
                return False
            if "Exception in ASGI application" in msg:
                return False
            if "run_until_complete" in msg and "CancelledError" in msg:
                return False
            return True

    for _name in ("uvicorn.error", "uvicorn"):
        logging.getLogger(_name).addFilter(_ShutdownFilter())

    class _DDSFilter(logging.Filter):
        def filter(self, record):
            msg = record.getMessage()
            if "ChannelFactory" in msg and "create domain error" in msg:
                return False
            if "cyclonedds.domain.Domain" in msg:
                return False
            return True

    for _name in ("unitree_sdk2py", "cyclonedds", ""):
        logging.getLogger(_name).addFilter(_DDSFilter())

    # Long-lived SSE clients must not prevent shutdown from reaching the
    # robot/audio cleanup handlers during an attended backend restart.
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning",
                timeout_graceful_shutdown=10)


if __name__ == "__main__":
    main()
