#!/usr/bin/env python3
"""
camera_process.py — Tiến trình RIÊNG cho DDS RGB-D cache của D435i.

(2026-08-14) MIGRATION sang realsense_rgbd_service (ROS 2, repo
unitreeg1_ws) — xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md. Service đó
là chủ sở hữu D435i DUY NHẤT (capture + align + publish qua DDS), process
này KHÔNG còn tự mở /dev/video*/RealSense nào — chỉ subscribe DDS
(drivers/d435i_depth/aligned_rgbd_subscriber.py) rồi phục vụ HTTP/MJPEG.

VÌ SAO VẪN TÁCH PROCESS RIÊNG dù nhẹ hơn hẳn capture cũ: JPEG/base64/MJPEG
serialize work vẫn tốn CPU/GIL đáng kể ở tần suất người xem trình duyệt, tách
riêng để không cộng dồn vào process chính đang bận (LiDAR/occupancy/SSE/
heartbeat FSM của locomotion.py) — lịch sử đo được FSM refresh rơi 0-17/59
lần/60s khi camera cũ (capture+filter) chạy chung process là lý do TÁCH ban
đầu; giờ chỉ còn nguy cơ nhỏ hơn (subscribe DDS + serialize) nhưng vẫn giữ
tách để không phải đo lại từ đầu.

server.py spawn + giám sát tiến trình này (subprocess.Popen, tự respawn nếu
chết — xem drivers/camera_supervisor.py), TRUYỀN SẴN --iface đã resolve
(KHÔNG tự config.resolve_iface() lại ở đây — tránh hai tiến trình dò ra hai
kết quả khác nhau).

Bind CHỈ 127.0.0.1 (không lộ ra ngoài mạng robot) — sensors_api.py (main
backend) proxy các route camera sang cổng này, xem docstring ở đó.

(2026-08-19) foundationpose_api cũng chuyển vào ĐÂY (trước ở main backend
server.py) — cùng lý do tách camera ra process riêng ở trên: MJPEG overlay
serialize + DDS callback không được cộng dồn vào process chính đang bận
FSM/joint control. Khác d435i_depth (giữ subscriber sống suốt đời process):
foundationpose_dds chỉ configure() iface ở đây, KHÔNG start() ngay —
touch()-lười ở get_pose()/get_overlay_jpeg() (gọi từ foundationpose_api.py)
mới thật sự subscribe, tự ngắt sau vài giây không ai xem (xem
drivers/foundationpose_dds.py's IDLE_STOP_S).
"""

import argparse
import os
import socket
import sys
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from api import camera_api, foundationpose_api
from drivers import d435i_depth, foundationpose_dds


@asynccontextmanager
async def lifespan(app: FastAPI):
    iface = app.state.iface
    try:
        d435i_depth.start(iface)
    except Exception as e:
        print(f"[camera-process] lỗi start({iface!r}): {e}")
    foundationpose_dds.configure(iface)
    yield
    d435i_depth.shutdown()
    foundationpose_dds.stop()


def create_app(iface: str) -> FastAPI:
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.iface = iface
    app.include_router(camera_api.router)
    app.include_router(foundationpose_api.router)

    @app.get("/health")
    def health():
        # Dùng cho server.py's supervisor + state_store's retry lúc khôi phục
        # trạng thái camera — CHỈ xác nhận process này còn sống và đã include
        # router xong, KHÔNG kiểm tra camera vật lý có kết nối hay không (đó
        # là việc của /api/sensors/cameras).
        return JSONResponse(content={"ok": True})

    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", required=True,
                    help="network interface đã resolve sẵn (server.py truyền vào)")
    ap.add_argument("--port", type=int,
                    default=int(os.environ.get("CAMERA_PROC_PORT", "8091")))
    args = ap.parse_args()

    import uvicorn
    # Claim the HTTP port before lifespan creates DDS subscribers. Previously
    # a duplicate process initialized all camera readers and only then failed
    # to bind, repeatedly consuming resources during supervisor restarts.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", args.port))
        listener.listen(128)
        app = create_app(args.iface)
        # Pass the socket itself so Uvicorn closes the only listener before
        # waiting on DDS shutdown. fd= duplicates the descriptor and leaves
        # the original accepting connections if lifespan shutdown gets stuck.
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
