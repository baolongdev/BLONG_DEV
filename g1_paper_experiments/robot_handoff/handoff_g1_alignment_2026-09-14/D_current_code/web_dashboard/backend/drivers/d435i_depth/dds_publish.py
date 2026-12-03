"""
dds_publish.py — Publish camera frames (RGB) ra DDS.

VÌ SAO: camera trước giờ chỉ phục vụ qua HTTP (JSON base64) và MJPEG — công
cụ/tiến trình KHÁC trên mạng DDS của robot (không phải trình duyệt) muốn xem
ảnh phải tự mở lại /dev/video*/RealSense pipeline, đúng lớp lỗi "chiếm quyền
thiết bị" vừa sửa ở chỗ bật/tắt camera. Giờ publish thêm ảnh JPEG đã có sẵn
(không mở thêm thiết bị nào) lên topic DDS riêng — ai cần chỉ subscribe,
không tranh giành /dev/video* với backend nữa.

KHÔNG mở /dev/video*/RealSense trực tiếp: đọc lại get_latest_jpeg() đã có sẵn
từ camera_hub (đúng ảnh đang phục vụ HTTP/MJPEG) — publish là một NGƯỜI ĐỌC
THÊM, không phải một nguồn capture mới.

Publish best-effort ở nhịp CAMERA_DDS_HZ (mặc định 10Hz, thấp hơn STREAM_FPS
gốc — ảnh JPEG vài chục KB/khung, không cần đúng full-rate cho việc xem trực
quan qua DDS) — bỏ qua khung trùng (so sánh identity, giống de-dup ở
mjpeg.py). Lỗi ở đây (DDS chưa sẵn sàng, publish lỗi...) chỉ log, KHÔNG được
làm hỏng luồng HTTP/MJPEG hiện có — camera vẫn phải xem được qua web dù DDS
publish thất bại vì bất kỳ lý do gì.

(2026-08-14) ĐÃ TẮT publish Depth + Depth RAW (camera_depth/camera_depth_raw)
— không dùng tới nữa (xem cùng đợt tắt ở camera_api.py/sensors_api.py/
__init__.py — không còn ai gọi _get_depth_hub() nữa nên depth hub/RealSense
pipeline cũng không tự khởi động). Chỉ còn RGB.
"""

import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

from cyclonedds.idl import IdlStruct
import cyclonedds.idl.types as types

from .. import dds

PUBLISH_HZ = float(os.environ.get("CAMERA_DDS_HZ", "10"))
TOPIC_RGB = "rt/dashboard/camera_rgb"


@dataclass
class CameraFrame(IdlStruct, typename="g1_dashboard.msg.dds_.CameraFrame_"):
    stream: str            # "rgb"
    ts: types.float64
    frame_id: types.uint32
    jpeg: types.sequence[types.uint8]


_lock = threading.Lock()
_iface: Optional[str] = None
_pub_rgb = None
_thread: Optional[threading.Thread] = None
_running = False


def _ensure_publishers() -> bool:
    global _pub_rgb
    with _lock:
        if _pub_rgb is not None:
            return True
        ok, err = dds.ensure_factory(_iface)
        if not ok:
            return False
        try:
            from unitree_sdk2py.core.channel import ChannelPublisher
            with dds.entity_lock:
                if _pub_rgb is None:
                    p = ChannelPublisher(TOPIC_RGB, CameraFrame)
                    p.Init()
                    _pub_rgb = p
            print(f"[camera-dds] publish {TOPIC_RGB} @ {PUBLISH_HZ}Hz")
            return True
        except Exception as e:
            print(f"[camera-dds] lỗi tạo publisher: {type(e).__name__}: {e}")
            return False


def _loop():
    from . import _get_color_hub

    last_rgb = None
    frame_id_rgb = 0
    period = 1.0 / max(0.1, PUBLISH_HZ)
    while _running:
        t0 = time.monotonic()
        if _ensure_publishers():
            try:
                jpg = _get_color_hub().get_latest_jpeg()
                if jpg is not None and jpg is not last_rgb:
                    last_rgb = jpg
                    frame_id_rgb += 1
                    _pub_rgb.Write(CameraFrame(
                        stream="rgb", ts=time.time(), frame_id=frame_id_rgb, jpeg=jpg,
                    ))
            except Exception as e:
                print(f"[camera-dds] lỗi publish rgb: {type(e).__name__}: {e}")
        elapsed = time.monotonic() - t0
        time.sleep(max(0.0, period - elapsed))


def start(iface: Optional[str] = None) -> None:
    """NON-BLOCKING — tự thử tạo publisher trong vòng lặp nền (DDS/mạng có
    thể chưa sẵn sàng lúc gọi), không chặn phần còn lại của backend khởi
    động. Gọi lại lần 2 là no-op (đã có thread chạy)."""
    global _thread, _running, _iface
    if _thread is not None:
        return
    _iface = iface
    _running = True
    _thread = threading.Thread(target=_loop, daemon=True, name="camera_dds_pub")
    _thread.start()


def stop() -> None:
    global _thread, _running, _pub_rgb
    _running = False
    if _thread is not None:
        _thread.join(timeout=2.0)
        _thread = None
    with _lock:
        if _pub_rgb is not None:
            try:
                _pub_rgb.Close()
            except Exception:
                pass
            _pub_rgb = None
