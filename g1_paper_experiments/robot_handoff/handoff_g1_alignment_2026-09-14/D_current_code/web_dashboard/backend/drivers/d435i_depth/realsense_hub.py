"""RealSense D435i hub — single pipeline for depth + color with Intel filters."""

import threading
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

try:
    import pyrealsense2 as rs
except ImportError:
    rs = None

from .constants import DEPTH_HEIGHT, DEPTH_WIDTH, STALE_SEC, STREAM_FPS

# Serialize mọi truy cập librealsense
_rs_lock = threading.Lock()


class RealSenseD435iHub:
    """MỘT rs.pipeline duy nhất làm chủ D435i — xuất cả DEPTH + COLOR."""

    def __init__(self):
        self._pipeline = None
        self._filters = ()
        self._scale = 0.001
        self._serial = None
        self._name = None
        self._depth_m = None
        self._depth_ts = 0.0
        self._color_jpg = None
        self._color_ts = 0.0
        self._color_meta = {}
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error = None
        self._running = False
        self._lock = threading.Lock()

    @property
    def error(self):
        return self._error

    @property
    def depth_alive(self):
        return self._running and (time.time() - self._depth_ts) < STALE_SEC

    @property
    def alive(self):
        return self._running and (time.time() - self._color_ts) < STALE_SEC

    def ensure_running(self):
        if rs is None:
            self._error = "pyrealsense2 not installed"
            return False
        if self.depth_alive:
            return True
        return self._start()

    def _start(self):
        self.stop()
        with _rs_lock:
            try:
                ctx = rs.context()
                devs = ctx.query_devices()
                if len(devs) == 0:
                    raise RuntimeError("No RealSense device found")
                dev = devs[0]
                self._serial = dev.get_info(rs.camera_info.serial_number)
                self._name = dev.get_info(rs.camera_info.name)
                cfg = rs.config()
                cfg.enable_device(self._serial)
                # Depth ONLY — color stream causes frame starvation on
                # D435i when both are enabled.  Color is handled by
                # d435i_source.py (teleimager / V4L2 / OpenCV) separately.
                cfg.enable_stream(rs.stream.depth, DEPTH_WIDTH, DEPTH_HEIGHT,
                                  rs.format.z16, STREAM_FPS)
                pipe = rs.pipeline()
                profile = pipe.start(cfg)
                sensor = profile.get_device().first_depth_sensor()
                self._scale = float(sensor.get_depth_scale())
                try:
                    if sensor.supports(rs.option.emitter_enabled):
                        sensor.set_option(rs.option.emitter_enabled, 1)
                    if sensor.supports(rs.option.laser_power):
                        rng = sensor.get_option_range(rs.option.laser_power)
                        sensor.set_option(rs.option.laser_power, rng.max)
                except Exception:
                    pass
                # magnitude 3->2 (2026-08-13, theo yêu cầu người dùng — muốn
                # ảnh depth nét hơn ở nguồn, không chấp nhận cách cũ là chụp
                # nhỏ rồi cv2.resize phóng to giả (xem depth_hub.py, đã bỏ
                # bước đó). CHƯA ĐO tác động của riêng decimation lên FSM sau
                # khi tách process — trước đây chỉ đo đổi FPS (30 tệ hơn 15,
                # xem constants.py's STREAM_FPS comment), không phải đổi
                # magnitude. Nếu đo lại thấy FSM giật (fsm_age_s tăng bất
                # thường khi camera bật), có thể cần trả lại 3.
                dec = rs.decimation_filter()
                dec.set_option(rs.option.filter_magnitude, 2)
                spat = rs.spatial_filter()
                spat.set_option(rs.option.filter_magnitude, 2)
                spat.set_option(rs.option.filter_smooth_alpha, 0.5)
                spat.set_option(rs.option.filter_smooth_delta, 20)
                temp = rs.temporal_filter()
                hole = rs.hole_filling_filter()
                hole.set_option(rs.option.holes_fill, 1)
                self._filters = (dec, spat, temp, hole)
                self._pipeline = pipe
                self._error = None
            except Exception as exc:
                self._error = str(exc)
                self._pipeline = None
                return False
        self._running = True
        threading.Thread(target=self._loop, daemon=True).start()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if self._depth_ts > 0:
                print("[rs-hub] D435i live qua librealsense (depth+color, filter Intel)")
                return True
            time.sleep(0.05)
        self.stop()
        self._error = self._error or "pipeline chạy nhưng không có frame"
        return False

    def _loop(self):
        while self._running and self._pipeline is not None:
            try:
                frames = self._pipeline.wait_for_frames(timeout_ms=1000)
            except Exception as exc:
                self._error = str(exc)
                break
            now = time.time()
            try:
                d = frames.get_depth_frame()
                if d:
                    f = d
                    for filt in self._filters:
                        f = filt.process(f)
                    arr = np.asanyarray(f.get_data()).astype(np.float32) * self._scale
                    with self._lock:
                        self._depth_m = arr
                        self._depth_ts = now
                # Color handled by d435i_source.py — skip here to avoid
                # frame starvation (depth-only pipeline is stable).
                self._frame_id += 1
                if self._last_fps_ts > 0:
                    dt = now - self._last_fps_ts
                    if dt > 0.01:
                        self._fps = round(1.0 / dt, 1)
                self._last_fps_ts = now
            except Exception as exc:
                self._error = str(exc)
        running = self._running
        self._running = False
        if running:
            self._close()

    def _close(self):
        with _rs_lock:
            if self._pipeline is not None:
                try:
                    self._pipeline.stop()
                except Exception:
                    pass
                self._pipeline = None

    def read_depth_m(self) -> Tuple[Optional[np.ndarray], float]:
        with self._lock:
            return self._depth_m, self._depth_ts

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        with self._lock:
            return self._color_jpg, dict(self._color_meta)

    def enable(self):
        self.ensure_running()

    def disable(self):
        pass

    def stop(self):
        self._running = False
        self._close()
        with self._lock:
            self._depth_m = None
            self._depth_ts = 0.0
            self._color_jpg = None
            self._color_ts = 0.0
