"""Simulated color/depth frames for when no camera is available."""

import time
from typing import Any, Dict, List, Optional

import numpy as np

from .constants import COLOR_HEIGHT, COLOR_WIDTH, STREAM_FPS
from .jpeg import encode_jpeg_rgb


def build_simulated_color_payload(camera, err_bits=None):
    t = time.time()
    # Sinh ảnh giả ĐÚNG kích thước camera này khai báo (vd d435i_head=640x480)
    # — trước đây luôn sinh ở COLOR_WIDTH/COLOR_HEIGHT (1280x720) bất kể
    # camera nào, lệch với "width"/"height" báo ở payload bên dưới (đọc từ
    # camera.get(...)) — ảnh thật ra 1280x720 dù metadata ghi 640x480.
    width = int(camera.get("width", COLOR_WIDTH))
    height = int(camera.get("height", COLOR_HEIGHT))
    ys = np.linspace(0, 1, height, dtype=np.float32)
    xs = np.linspace(0, 1, width, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    r = (0.5 + 0.5 * np.sin(xx * 6 + t)).astype(np.float32)
    g = (0.5 + 0.5 * np.sin(yy * 5 + t * 0.8)).astype(np.float32)
    b = (0.5 + 0.5 * np.cos((xx + yy) * 4 - t * 1.1)).astype(np.float32)
    rgb = (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)

    if not camera.get("available", True) or not camera.get("device_path"):
        note = (
            f"Chưa phát hiện {camera.get('label', 'camera')} trên USB — "
            "cắm camera vào là tự nhận (không cần restart)"
        )
    else:
        note = (
            f"Không đọc được {camera.get('label', 'camera')} — kiểm tra "
            f"{camera.get('device_path', '/dev/video?')}"
        )
    if err_bits and any("busy" in e.lower() for e in err_bits if e):
        note = "Camera bận — đổi sang camera khác hoặc dừng teleimager-server"

    payload = {
        "sensor": camera.get("label", "Camera"),
        "stream": "color",
        "mode": "simulated",
        "connected": False,
        "camera_id": camera.get("id", "unknown"),
        "camera_label": camera.get("label", "Camera"),
        "device_path": camera.get("device_path"),
        "width": width,
        "height": height,
        "fps": STREAM_FPS,
        "target_fps": STREAM_FPS,
        "horizontal_fov_deg": camera.get("horizontal_fov_deg", 87.0),
        "vertical_fov_deg": camera.get("vertical_fov_deg", 58.0),
        "ts": t,
        "frame_id": int(t * 1000),
        "note": note,
    }
    try:
        payload["image_jpeg_base64"] = encode_jpeg_rgb(rgb, quality=85)
    except Exception as exc:
        payload["image_error"] = str(exc)
    return payload
