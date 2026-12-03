"""D435i head color source: teleimager → V4L2 fallback."""

import base64
import threading
import time
from typing import Any, Dict, Optional

from .constants import (
    DEFAULT_CAMERA_ID,
    HEAD_CAMERA_VIDEO_ID,
    STREAM_FPS,
    TELEIMAGER_ZMQ_PORT,
)
from .discovery import camera_by_id
from .opencv_capture import OpenCvColorCapture
from .teleimager import TeleimagerColorBridge, probe_zmq_once


class D435iHeadColorSource:
    """D435i head: teleimager ZMQ → V4L2.

    (2026-08-14) ĐÃ BỎ bước thử RealSense làm nguồn màu (get_rs_hub().enable()
    rồi chờ 3s xem "alive") — nhánh này KHÔNG BAO GIỜ thật sự trả ảnh: pipeline
    RealSense ở đây là depth-only (color stream bị bỏ qua có chủ đích, xem
    comment "Color handled by d435i_source.py" trong realsense_hub.py's
    _loop() — vậy nhưng CHÍNH FILE NÀY lại là nơi duy nhất khởi động pipeline
    đó), nên .alive luôn False và luôn rơi xuống opencv sau 3s — NHƯNG việc
    gọi enable() vẫn khởi động NGUYÊN pipeline RealSense (decimation/spatial/
    temporal/hole-filling filter) mỗi lần chạy vòng chọn nguồn, dù không dùng
    tới. Đây chính là lý do RealSense pipeline vẫn chạy dù Depth camera đã
    tắt hẳn (xem __init__.py) — bỏ hẳn bước này thay vì chỉ tắt Depth ở tầng
    API/DDS."""

    def __init__(self):
        self._teleimager = None
        self._opencv = None
        self._active_mode = "starting"
        self._enabled = False

    def enable(self):
        if self._enabled:
            return
        self._enabled = True
        cam = camera_by_id("d435i_head") or {}
        video_id = cam.get("video_id")
        if video_id is None and HEAD_CAMERA_VIDEO_ID >= 0:
            video_id = HEAD_CAMERA_VIDEO_ID
        self._teleimager = TeleimagerColorBridge()
        self._opencv = OpenCvColorCapture(video_id, autostart=False, name_hint="realsense")
        threading.Thread(target=self._select_source_loop, daemon=True).start()

    def disable(self):
        self._enabled = False
        if self._teleimager:
            self._teleimager.stop(join=False)
            self._teleimager = None
        if self._opencv:
            self._opencv.disable()
            self._opencv = None

    def stop(self):
        self._enabled = False
        if self._teleimager:
            self._teleimager.stop()
            self._teleimager = None
        if self._opencv:
            self._opencv.stop()
            self._opencv = None

    def _select_source_loop(self):
        while self._enabled:
            time.sleep(0.15)
            opencv = self._opencv
            teleimager = self._teleimager
            if not self._enabled or opencv is None:
                return
            if probe_zmq_once(500):
                self._active_mode = "teleimager"
                opencv.disable()
                return

            opencv.enable()
            deadline = time.time() + 2.5
            while time.time() < deadline and self._enabled:
                if opencv.alive:
                    self._active_mode = "opencv"
                    if teleimager:
                        teleimager.stop(join=False)
                    return
                time.sleep(0.1)

            if teleimager and teleimager.alive:
                self._active_mode = "teleimager"
                opencv.disable()
                return

            self._active_mode = "simulated"
            return

    def latest_jpeg(self):
        from .simulated import build_simulated_color_payload
        for src in (self._teleimager, self._opencv):
            if not src:
                continue
            jpg, _ = src.get_latest()
            if jpg and src.alive:
                return jpg
        cam = camera_by_id("d435i_head") or {}
        payload = build_simulated_color_payload(cam)
        b64 = payload.get("image_jpeg_base64")
        if b64:
            return base64.b64decode(b64)
        return None

    def build_payload(self, camera):
        from .simulated import build_simulated_color_payload
        sources = [
            ("teleimager", self._teleimager),
            ("opencv", self._opencv),
        ]
        for mode, src in sources:
            if not src:
                continue
            jpg, meta = src.get_latest()
            if jpg and src.alive:
                note = (
                    f"RGB realtime — teleimager ZMQ :{TELEIMAGER_ZMQ_PORT}"
                    if mode == "teleimager"
                    else f"RGB realtime — {camera.get('device_path') or 'V4L2'}"
                )
                serial = meta.get("device_serial")
                payload = {
                    "sensor": camera.get("label", "Camera"),
                    "stream": "color",
                    "mode": mode,
                    "connected": True,
                    "source": mode,
                    "camera_id": camera["id"],
                    "camera_label": camera["label"],
                    "device_path": camera.get("device_path"),
                    "width": meta.get("width", camera.get("width", 640)),
                    "height": meta.get("height", camera.get("height", 480)),
                    "fps": meta.get("fps", STREAM_FPS),
                    "target_fps": STREAM_FPS,
                    "horizontal_fov_deg": camera.get("horizontal_fov_deg", 87.0),
                    "vertical_fov_deg": camera.get("vertical_fov_deg", 58.0),
                    "ts": meta.get("ts", time.time()),
                    "frame_id": meta.get("frame_id", 0),
                    "image_jpeg_base64": base64.b64encode(jpg).decode("ascii"),
                    "note": note,
                }
                if serial:
                    payload["device_serial"] = serial
                return payload

        err_bits = [
            *([self._teleimager.error] if self._teleimager and self._teleimager.error else []),
            *([self._opencv.error] if self._opencv and self._opencv.error else []),
        ]
        return build_simulated_color_payload(camera, err_bits=err_bits)
