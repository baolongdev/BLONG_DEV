"""Camera discovery, templates, and singleton hubs."""

import threading
import time
from typing import Any, Dict, List, Optional

from .constants import CAMERA_TEMPLATES, DEFAULT_CAMERA_ID, GENERIC_CAMERA
from .v4l2 import scan_rgb_cameras, slug

# Scan cache
_scan_cache: Dict[str, Any] = {"ts": 0.0, "result": []}
_scan_lock = threading.Lock()

# Singleton hubs
_rs_hub = None
_rs_hub_lock = threading.Lock()


def discover_cameras(force=False):
    """Danh sách camera HIỆN TẠI (hot-plug tự cập nhật, cache 1.5s)."""
    now = time.time()
    with _scan_lock:
        if not force and now - _scan_cache["ts"] < 1.5:
            return [dict(c) for c in _scan_cache["result"]]

        found = scan_rgb_cameras()
        cameras = []
        used = set()

        for tpl in CAMERA_TEMPLATES:
            match = next(
                (f for f in found
                 if tpl["match"] in (f["name"] or "").lower() and f["usb"] not in used),
                None,
            )
            if not match:
                continue
            used.add(match["usb"])
            cam = {k: v for k, v in tpl.items() if k != "match"}
            cam["name_hint"] = tpl["match"]
            cam.update(
                video_id=match["video_id"],
                device_path=f"/dev/video{match['video_id']}",
                available=True,
                sysfs_name=match["name"],
            )
            cameras.append(cam)

        for f in found:
            if f["usb"] in used:
                continue
            base = slug(f["name"]) or f"cam_video{f['video_id']}"
            cam_id, n = base, 2
            while any(c["id"] == cam_id for c in cameras):
                cam_id, n = f"{base}_{n}", n + 1
            cam = dict(GENERIC_CAMERA)
            cam.update(
                id=cam_id,
                label=f["name"] or f"Camera video{f['video_id']}",
                name_hint=(f["name"] or "").lower()[:24],
                video_id=f["video_id"],
                device_path=f"/dev/video{f['video_id']}",
                available=True,
                sysfs_name=f["name"],
            )
            cameras.append(cam)

        _scan_cache.update(ts=now, result=[dict(c) for c in cameras])
        return cameras


def camera_by_id(camera_id):
    for cam in discover_cameras():
        if cam["id"] == camera_id:
            return cam
    return None


def get_rs_hub():
    global _rs_hub
    with _rs_hub_lock:
        if _rs_hub is None:
            from .realsense_hub import RealSenseD435iHub
            _rs_hub = RealSenseD435iHub()
        return _rs_hub
