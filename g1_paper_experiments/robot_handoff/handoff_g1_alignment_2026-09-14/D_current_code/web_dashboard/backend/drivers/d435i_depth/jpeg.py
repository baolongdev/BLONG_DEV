"""JPEG encoding helpers."""

import base64
import io
from typing import Optional

import numpy as np

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore


def encode_jpeg_rgb_bytes(rgb: np.ndarray, quality: int = 82) -> bytes:
    if Image is None:
        raise RuntimeError("PIL not available for JPEG encode")
    img = Image.fromarray(rgb, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def encode_jpeg_rgb(rgb: np.ndarray, quality: int = 82) -> str:
    return base64.b64encode(encode_jpeg_rgb_bytes(rgb, quality)).decode("ascii")
