"""
d435i_depth — D435i RGB-D, đọc qua DDS từ realsense_rgbd_service (ROS 2,
repo unitreeg1_ws) — xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md
(unitreeg1_ws) cho toàn bộ kiến trúc.

(2026-08-14) MIGRATION: package này TRƯỚC ĐÂY tự mở /dev/video*/RealSense
(RgbCameraHub/D435iHeadColorSource/OpenCvColorCapture/RealSenseD435iHub +
publish lại rt/dashboard/camera_rgb qua dds_publish.py) — nguồn gốc của việc
"chiếm port video" đã phải tắt hẳn trước đó. Giờ service ROS 2 riêng
(realsense_rgbd_service) là chủ sở hữu D435i DUY NHẤT (nhận diện qua serial
242322075905), publish sẵn RGB-D đã align qua DDS ở
rt/camera/aligned/color|depth|camera_info. Package này CHỈ còn subscribe qua
AlignedRgbdSubscriber (aligned_rgbd_subscriber.py) — KHÔNG mở thiết bị nào,
KHÔNG publish lại (dds_publish.py's rt/dashboard/camera_rgb/_depth/_depth_raw
đã lỗi thời, xem đó — không còn ai gọi).

Public API giữ tương thích với camera_api.py/sensors_api.py (get_color_frame,
color_mjpeg_frames, get_depth_frame, get_depth_points*, list_cameras...) —
chỉ đổi NGUỒN dữ liệu bên trong.
"""

import atexit
from typing import Any, Dict, Optional

from .aligned_rgbd_subscriber import ALIGNED_HEIGHT, ALIGNED_WIDTH, AlignedRgbdSubscriber, CAMERA_ID, CAMERA_LABEL

_rgbd = AlignedRgbdSubscriber()


def start(iface: Optional[str] = None) -> None:
    """Mở subscriber DDS (KHÔNG mở /dev/video* nào) — service ROS 2 ngoài đã
    tự capture/publish sẵn, ở đây chỉ lắng nghe. Giữ subscriber sống suốt vòng
    đời backend (đơn giản hơn mở/đóng theo viewer — xem "Add an aligned DDS
    cache" trong docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md, mục "For
    simpler code, keep readers alive")."""
    _rgbd.start(iface)


def shutdown() -> None:
    _rgbd.stop()


# Chỉ register 1 lần — tránh double atexit nếu package import lại
if not getattr(shutdown, "_atexit_registered", False):
    atexit.register(shutdown)
    shutdown._atexit_registered = True


def get_depth_frame(meta: bool = False) -> Dict[str, Any]:
    return _rgbd.get_depth_payload(meta=meta)


def get_depth_jpeg():
    return _rgbd.get_latest_depth_jpeg()


def get_depth_points(stride: int = 8) -> Dict[str, Any]:
    return _rgbd.get_depth_points(stride=stride)


def get_depth_points_binary(stride: int = 8) -> Optional[bytes]:
    return _rgbd.get_depth_points_binary(stride=stride)


def get_color_jpeg():
    return _rgbd.get_latest_color_jpeg()


def color_mjpeg_frames(camera_id=None, max_fps: int = 25):
    # camera_id bỏ qua có chủ đích — CHỈ MỘT camera cố định (CAMERA_ID), xem
    # docstring module: "expose one fixed camera ID... remove source switching".
    return _rgbd.color_mjpeg_frames(max_fps=max_fps)


def depth_mjpeg_frames(max_fps: int = 15):
    return _rgbd.depth_mjpeg_frames(max_fps=max_fps)


def set_camera_power(on: bool) -> bool:
    """KHÔNG còn điều khiển phần cứng USB (service ROS 2 ngoài mới là chủ sở
    hữu thật, tự bật/tắt camera theo subscriber count của CHÍNH NÓ — xem
    docs). Subscriber DDS ở đây giữ sống suốt vòng đời backend (xem start()),
    nên bật/tắt ở đây chỉ là no-op tương thích ngược cho
    POST /api/sensors/cameras/power — không có gì để đổi thật."""
    return True


def get_camera_power() -> bool:
    return _rgbd.get_status()["started"]


def get_camera_intrinsics() -> Optional[Dict[str, Any]]:
    """fx/fy/cx/cy + width/height của stream RGB aligned — cho DRIVER KHÁC
    cùng tiến trình dùng (vd foundationpose_dds's watchdog auto-reset cần
    chiếu pose sang pixel), KHÔNG build payload ảnh nặng như get_color_frame().
    None nếu camera_info chưa nhận được lần nào."""
    info = _rgbd.get_status().get("camera_info")
    return dict(info) if info else None


def list_cameras() -> Dict[str, Any]:
    status = _rgbd.get_status()
    available = bool(status["rgb_connected"] or status["depth_connected"])
    return {
        "active_camera_id": CAMERA_ID,
        "powered": status["started"],
        "cameras": [{
            "id": CAMERA_ID,
            "label": CAMERA_LABEL,
            "video_id": None,
            "device_path": None,
            "sysfs_name": "realsense_rgbd_service",
            "kind": "d435i",
            "width": ALIGNED_WIDTH,
            "height": ALIGNED_HEIGHT,
            "available": available,
            "active": True,
        }],
    }


def get_active_camera_id() -> str:
    return CAMERA_ID


def set_active_camera(camera_id: str) -> bool:
    # Chỉ MỘT camera cố định — không có gì để chuyển, xem docstring module.
    return camera_id == CAMERA_ID


def get_color_frame(camera_id=None, meta: bool = False) -> Dict[str, Any]:
    return _rgbd.get_color_payload(meta=meta)
