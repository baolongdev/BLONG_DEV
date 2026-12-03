"""Depth colorization: Turbo, Hot, Gray LUTs and colorize functions."""

from typing import Tuple

import numpy as np

from .constants import DEPTH_RANGE_HI_M, DEPTH_RANGE_LO_M, DEPTH_STYLE


def build_turbo_lut() -> np.ndarray:
    """LUT Turbo colormap 256 màu (Anton Mikhailov / Google)."""
    lut = np.zeros((256, 3), dtype=np.uint8)
    t = np.arange(1, 256, dtype=np.float64) / 255.0
    r = 34.61 + t * (1172.33 + t * (-10793.56 + t * (33300.12 + t * (-38394.49 + t * 14825.05))))
    g = 23.31 + t * (557.33 + t * (1225.33 + t * (-3574.96 + t * (1073.77 + t * 707.56))))
    b = 27.2 + t * (3211.1 + t * (-15327.97 + t * (27814 + t * (-22569.18 + t * 6838.66))))
    lut[1:] = np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8)
    return lut


def build_hot_lut() -> np.ndarray:
    """LUT 'hot' 256 màu — gần trắng, xa đỏ sậm."""
    lut = np.zeros((256, 3), dtype=np.uint8)
    t = np.arange(1, 256, dtype=np.float64) / 255.0
    r = np.clip(3.0 * t, 0.0, 1.0)
    g = np.clip(3.0 * t - 1.0, 0.0, 1.0)
    b = np.clip(3.0 * t - 2.0, 0.0, 1.0)
    lut[1:] = (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)
    return lut


TURBO_LUT = build_turbo_lut()
HOT_LUT = build_hot_lut()
GRAY_LUT = np.stack([np.arange(256)] * 3, axis=-1).astype(np.uint8)


def turbo_colorize(depth_m: np.ndarray, valid: np.ndarray, lo_m: float, hi_m: float) -> np.ndarray:
    """Z (m) → RGB Turbo tuyến tính trong dải [lo_m, hi_m]."""
    span = max(hi_m - lo_m, 1e-3)
    idx = np.zeros(depth_m.shape, dtype=np.uint8)
    if valid.any():
        v = (depth_m[valid] - lo_m) / span * 254.0 + 1.0
        idx[valid] = np.clip(v, 1, 255).astype(np.uint8)
    return TURBO_LUT[idx]


def colorize_depth_m(depth_m: np.ndarray, valid=None) -> Tuple[np.ndarray, dict]:
    """Z (m) → RGB + stats trên dải màu CỐ ĐỊNH."""
    from .constants import MIN_DEPTH_M, MAX_DEPTH_M

    if valid is None:
        valid = (depth_m > MIN_DEPTH_M) & (depth_m < MAX_DEPTH_M)
    h, w = depth_m.shape
    stats = {
        "min_depth_m": float(np.min(depth_m[valid])) if valid.any() else 0.0,
        "max_depth_m": float(np.max(depth_m[valid])) if valid.any() else 0.0,
        "center_depth_m": float(depth_m[h // 2, w // 2]) if depth_m.size else 0.0,
        "range_lo_m": DEPTH_RANGE_LO_M,
        "range_hi_m": DEPTH_RANGE_HI_M,
        "color_style": DEPTH_STYLE,
    }
    span = DEPTH_RANGE_HI_M - DEPTH_RANGE_LO_M
    idx = np.zeros(depth_m.shape, dtype=np.uint8)
    if valid.any():
        t01 = (depth_m[valid] - DEPTH_RANGE_LO_M) / span
        if DEPTH_STYLE in ("gray", "hot"):
            t01 = 1.0 - t01
        idx[valid] = np.clip(t01 * 254.0 + 1.0, 1, 255).astype(np.uint8)
    lut = (GRAY_LUT if DEPTH_STYLE == "gray"
           else HOT_LUT if DEPTH_STYLE == "hot"
           else TURBO_LUT)
    return lut[idx], stats
