"""RGB camera hub — manages multiple cameras, only one active at a time."""

import base64
import threading
import time
from typing import Any, Dict, Optional

from .constants import DEFAULT_CAMERA_ID, STREAM_FPS
from .discovery import camera_by_id, discover_cameras
from .d435i_source import D435iHeadColorSource
from .opencv_capture import OpenCvColorCapture
from .simulated import build_simulated_color_payload


class RgbCameraHub:
    """Quản lý nhiều camera RGB — chỉ mở một camera tại một thời điểm."""

    def __init__(self):
        self._switch_lock = threading.Lock()
        self._active_id = DEFAULT_CAMERA_ID
        self._powered = True
        self._d435i = None
        self._uvc = {}
        if camera_by_id(self._active_id):
            self._activate_locked(self._active_id)

    @property
    def active_camera_id(self):
        return self._active_id

    @property
    def powered(self):
        return self._powered

    def set_power(self, on):
        with self._switch_lock:
            if on == self._powered:
                return True
            if on:
                self._activate_locked(self._active_id)
            else:
                self._deactivate_locked(self._active_id)
            self._powered = on
        return True

    def _off_payload(self):
        camera = camera_by_id(self._active_id) or {}
        return {
            "sensor": camera.get("label", "Camera"),
            "stream": "color",
            "mode": "off",
            "connected": False,
            "powered": False,
            "camera_id": self._active_id,
            "camera_label": camera.get("label"),
            "note": "Camera đang tắt — bật lại để xem",
        }

    def set_active_camera(self, camera_id):
        if not camera_by_id(camera_id):
            return False
        with self._switch_lock:
            if camera_id == self._active_id:
                return True
            self._deactivate_locked(self._active_id)
            self._active_id = camera_id
            self._activate_locked(camera_id)
        return True

    def _deactivate_locked(self, camera_id):
        cam = camera_by_id(camera_id)
        if not cam:
            return
        if cam["kind"] == "d435i":
            if self._d435i:
                self._d435i.disable()
        elif camera_id in self._uvc:
            self._uvc[camera_id].disable()

    def _activate_locked(self, camera_id):
        cam = camera_by_id(camera_id)
        if not cam:
            return
        if cam["kind"] == "d435i":
            if self._d435i is None:
                self._d435i = D435iHeadColorSource()
            self._d435i.enable()
        else:
            video_id = cam.get("video_id")
            if camera_id not in self._uvc:
                self._uvc[camera_id] = OpenCvColorCapture(
                    video_id=video_id,
                    width=int(cam.get("width", 640)),
                    height=int(cam.get("height", 480)),
                    name_hint=str(cam.get("name_hint", "")),
                )
            self._uvc[camera_id].enable(video_id)

    def _live_payload(self, camera, mode, jpg, meta, note, serial=None):
        payload = {
            "sensor": camera.get("label", "Camera"),
            "stream": "color",
            "mode": mode,
            "connected": True,
            "source": mode if mode != "live" else "realsense",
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

    def shutdown(self):
        with self._switch_lock:
            if self._d435i:
                self._d435i.stop()
            for cap in self._uvc.values():
                cap.stop()

    def get_latest_jpeg(self):
        if not self._powered:
            return None
        camera = camera_by_id(self._active_id)
        if camera and camera["kind"] == "d435i" and self._d435i:
            return self._d435i.latest_jpeg()
        capture = self._uvc.get(self._active_id)
        if capture:
            jpg, _ = capture.get_latest()
            if jpg and capture.alive:
                return jpg
        cam = camera or {"id": self._active_id, "label": self._active_id or "Camera"}
        payload = build_simulated_color_payload(cam)
        b64 = payload.get("image_jpeg_base64")
        if b64:
            return base64.b64decode(b64)
        return None

    def _no_camera_payload(self):
        return {
            "sensor": "Camera",
            "stream": "color",
            "mode": "disconnected",
            "connected": False,
            "powered": self._powered,
            "camera_id": self._active_id,
            "note": "Không tìm thấy camera RGB (kiểm tra /dev/video*)",
        }

    def get_frame(self):
        if not self._powered:
            return self._off_payload()
        camera = camera_by_id(self._active_id)
        if camera is None:
            cams = discover_cameras()
            camera = cams[0] if cams else None
        if camera is None:
            return self._no_camera_payload()
        if camera["kind"] == "d435i" and self._d435i:
            payload = self._d435i.build_payload(camera)
        else:
            capture = self._uvc.get(self._active_id)
            if capture:
                jpg, meta = capture.get_latest()
                if jpg and capture.alive:
                    payload = self._live_payload(
                        camera,
                        "opencv",
                        jpg,
                        meta,
                        f"RGB realtime — {camera.get('device_path', '/dev/video?')}",
                    )
                else:
                    payload = build_simulated_color_payload(camera, err_bits=[capture.error])
            else:
                payload = build_simulated_color_payload(camera)
        payload["powered"] = True
        return payload
