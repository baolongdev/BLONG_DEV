"""Shared constants for D435i depth + RGB camera modules."""

import os
from typing import Any, Dict, Tuple

DEPTH_WIDTH = 848
DEPTH_HEIGHT = 480
COLOR_WIDTH = 1280
COLOR_HEIGHT = 720
# Giảm 30->15 vì capture depth D435i (wait_for_frames + 4 filter Intel
# decimation/spatial/temporal/hole-filling) tốn CPU đủ ảnh hưởng RPC GetFsmId
# của locomotion.py (fsm_age_s tăng vô hạn — xem drivers/locomotion.py
# _fsm_seen()). ĐÃ THỬ trả về 30fps sau khi tách camera ra tiến trình riêng
# (camera_process.py) — vẫn KHÔNG đủ: đo lại được FSM max gap 11.6s (tệ hơn
# 15fps's 4.2s) dù capture giờ ở process khác — có vẻ là tranh băng thông bộ
# nhớ/cache trên Jetson (8 core, không thiếu core) chứ không chỉ tranh GIL
# trong 1 process như tưởng ban đầu. Giữ 15fps làm mặc định AN TOÀN — camera
# mượt hơn phải đánh đổi với FSM kém tin cậy hơn khi robot đang đi.
STREAM_FPS = int(os.environ.get("D435I_STREAM_FPS", "15"))
MIN_DEPTH_M = 0.2
MAX_DEPTH_M = 10.0
STALE_SEC = 2.0

# (2026-08-14) Kích thước ảnh aligned RGB-D THẬT từ realsense_rgbd_service
# (unitreeg1_ws, xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md) — service
# đó là chủ camera DUY NHẤT, publish qua DDS ở 640×480@15Hz. Dashboard không
# còn tự mở /dev/video*/capture nữa nên DEPTH_WIDTH/HEIGHT, COLOR_WIDTH/HEIGHT,
# STREAM_FPS ở trên (848×480/1280×720, tune riêng cho capture V4L2/RealSense cũ
# trong Python) không còn áp dụng cho luồng thật — giữ nguyên chỉ vì code cũ
# (đã tắt, xem d435i_depth/__init__.py) còn tham chiếu, không xoá.
ALIGNED_WIDTH = 640
ALIGNED_HEIGHT = 480

TELEIMAGER_ZMQ_HOST = os.environ.get("TELEIMAGER_ZMQ_HOST", "127.0.0.1")
TELEIMAGER_ZMQ_PORT = int(os.environ.get("TELEIMAGER_ZMQ_PORT", "55555"))
TELEIMAGER_PYTHON = os.environ.get(
    "TELEIMAGER_PYTHON",
    "/home/unitree/miniforge3/envs/tv_conda/bin/python",
)
HEAD_CAMERA_VIDEO_ID = int(os.environ.get("D435I_VIDEO_ID", "-1"))  # -1 = tự dò
DEFAULT_CAMERA_ID = os.environ.get("DEFAULT_CAMERA_ID", "d435i_head")

# Template camera QUEN THUỘC — match theo tên thiết bị (sysfs name, lowercase).
CAMERA_TEMPLATES: Tuple[Dict[str, Any], ...] = (
    {
        "match": "realsense",
        "id": "d435i_head",
        "label": "D435i Head",
        "kind": "d435i",
        "width": 640,
        "height": 480,
        "horizontal_fov_deg": 87.0,
        "vertical_fov_deg": 58.0,
    },
    {
        "match": "ugreen",
        "id": "ugreen_2k",
        "label": "UGREEN 2K",
        "kind": "uvc",
        "width": 1280,
        "height": 720,
        "horizontal_fov_deg": 90.0,
        "vertical_fov_deg": 60.0,
    },
)

# Mặc định cho cam lạ (không có trong template).
GENERIC_CAMERA = {
    "kind": "uvc",
    "width": 1280,
    "height": 720,
    "horizontal_fov_deg": 78.0,
    "vertical_fov_deg": 45.0,
}

# Depth style
DEPTH_STYLE = os.environ.get("D435I_DEPTH_STYLE", "turbo").lower()


def parse_depth_range():
    """Dải màu depth CỐ ĐỊNH (m)."""
    raw = os.environ.get("D435I_DEPTH_RANGE", "0.3:3.0")
    try:
        lo, hi = (float(x) for x in raw.split(":"))
        if hi <= lo:
            raise ValueError
        return lo, hi
    except (ValueError, TypeError):
        return 0.3, 3.0


DEPTH_RANGE_LO_M, DEPTH_RANGE_HI_M = parse_depth_range()
