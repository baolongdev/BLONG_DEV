"""OpenCV V4L2 color capture — hot-plug aware."""

import threading
import time
from typing import Any, Dict, Optional, Tuple

from .constants import STALE_SEC, STREAM_FPS
from .v4l2 import candidate_capture_ids

try:
    import cv2
except ImportError:
    cv2 = None


class OpenCvColorCapture:
    """Đọc /dev/videoN qua V4L2 — bật/tắt theo camera đang chọn."""

    def __init__(
        self,
        video_id=None,
        width=640,
        height=480,
        *,
        autostart=False,
        name_hint="",
    ):
        self._video_id = video_id
        self._name_hint = name_hint
        self._resolved_id = None
        self._width = width
        self._height = height
        self._cap = None
        self._cap_lock = threading.Lock()
        self._open_fails = 0
        self._latest_jpeg = None
        self._latest_wh = (width, height)
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error = None
        self._running = True
        self._disabled = True
        self._thread_started = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        if autostart:
            self.enable()

    def enable(self, video_id=None):
        if video_id is not None:
            self._video_id = video_id
        self._disabled = False
        self._open_fails = 0
        self._resolved_id = None
        if not self._thread_started:
            self._thread_started = True
            self._thread.start()

    def disable(self):
        self._disabled = True
        with self._cap_lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None

    def _try_open(self, idx):
        for target in (idx, f"/dev/video{idx}"):
            try:
                cap = cv2.VideoCapture(target, cv2.CAP_V4L2)
            except Exception:
                cap = None
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
        return None

    def _open_locked(self):
        if self._disabled or cv2 is None:
            if cv2 is None:
                self._error = "opencv not available"
            return False
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

        if self._resolved_id is not None:
            candidates = [self._resolved_id]
        else:
            candidates = candidate_capture_ids(self._video_id, self._name_hint)
        if not candidates:
            hint = self._name_hint or f"/dev/video{self._video_id}"
            self._error = f"chưa thấy camera ({hint}) — chờ cắm thiết bị"
            return False

        for idx in candidates:
            cap = self._try_open(idx)
            if cap is None:
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
            cap.set(cv2.CAP_PROP_FPS, STREAM_FPS)
            self._cap = cap
            self._error = None
            if idx != self._video_id and self._resolved_id != idx:
                print(f"[camera] auto-detect: hint video{self._video_id} → /dev/video{idx}")
            self._resolved_id = idx
            return True

        self._resolved_id = None
        self._error = f"cannot open capture node (thử: {candidates})"
        return False

    def _loop(self):
        while self._running:
            if self._disabled:
                time.sleep(0.5)
                continue
            open_failed = False
            with self._cap_lock:
                if self._disabled:
                    continue
                if self._cap is None or not self._cap.isOpened():
                    if not self._open_locked():
                        open_failed = True
                        ok, frame = False, None
                    else:
                        ok, frame = self._cap.read()
                else:
                    ok, frame = self._cap.read()
            if open_failed:
                self._open_fails += 1
                self._resolved_id = None
                time.sleep(min(5.0, 1.0 + 0.5 * self._open_fails))
                continue
            self._open_fails = 0
            if not ok or frame is None:
                if "busy" in (self._error or "").lower():
                    self._disabled = True
                time.sleep(0.05)
                continue
            ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if not ok_enc:
                continue
            now = time.time()
            self._latest_jpeg = buf.tobytes()
            self._latest_wh = (frame.shape[1], frame.shape[0])
            self._latest_ts = now
            self._frame_id += 1
            if self._last_fps_ts > 0:
                dt = now - self._last_fps_ts
                if dt > 0.01:
                    self._fps = round(1.0 / dt, 1)
            self._last_fps_ts = now

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        w, h = self._latest_wh
        return self._latest_jpeg, {
            "frame_id": self._frame_id,
            "ts": self._latest_ts,
            "fps": self._fps or float(STREAM_FPS),
            "width": w,
            "height": h,
        }

    @property
    def error(self):
        return self._error

    @property
    def alive(self):
        return (
            not self._disabled
            and self._latest_jpeg is not None
            and (time.time() - self._latest_ts) < STALE_SEC
        )

    def stop(self):
        self._running = False
        self._disabled = True
        if self._thread_started:
            self._thread.join(timeout=1.5)
        with self._cap_lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
