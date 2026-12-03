"""MJPEG frame generators for color and depth streams."""

import time
from typing import Optional


def _mjpeg_part(jpg: bytes) -> bytes:
    return (
        b"--frame\r\n"
        b"Content-Type: image/jpeg\r\n"
        b"Content-Length: " + str(len(jpg)).encode("ascii") + b"\r\n\r\n"
        + jpg + b"\r\n"
    )


def color_mjpeg_frames(camera_id=None, max_fps=25):
    from . import _get_color_hub
    hub = _get_color_hub()
    if camera_id:
        hub.set_active_camera(camera_id)
    interval = 1.0 / max(1, max_fps)
    last = None
    while True:
        jpg = hub.get_latest_jpeg()
        if jpg is not None and jpg is not last:
            last = jpg
            yield _mjpeg_part(jpg)
        time.sleep(interval)


def depth_mjpeg_frames(max_fps=25):
    from . import _get_depth_hub
    hub = _get_depth_hub()
    interval = 1.0 / max(1, max_fps)
    while True:
        jpg = hub.latest_jpeg()
        if jpg is not None:
            yield _mjpeg_part(jpg)
        time.sleep(interval)
