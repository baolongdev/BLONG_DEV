"""
occupancy_grid.py — 3D Occupancy Grid từ LiDAR point cloud.

Thuần numpy — không cần OpenVDB/OctoMap. Dùng voxel grid + ray casting
để xây dựng bản đồ occupancy 3D real-time.

Binary output:
    [int32 dim_x, dim_y, dim_z]  — grid dimensions (số voxel mỗi trục)
    [uint8 …]                     — flattened occupancy grid
        0 = unknown
        1 = free
        2 = occupied

Env vars:
    OCCUPANCY_VOXEL_M  — voxel size (default 0.05 = 5 cm)
    OCCUPANCY_RANGE_M  — max range from sensor (default 10.0 m)
"""

import os
import struct
import threading
import time
from typing import Optional

import numpy as np

from drivers import livox_ros2

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
VOXEL_M: float = max(0.01, float(os.environ.get("OCCUPANCY_VOXEL_M", "0.05")))
RANGE_M: float = max(1.0, float(os.environ.get("OCCUPANCY_RANGE_M", "10.0")))
# Kích thước tối đa grid (số voxel trên mỗi trục). 200 voxel × 5cm = 10 m.
MAX_DIM: int = int(os.environ.get("OCCUPANCY_MAX_DIM", "200"))

_lock = threading.Lock()
_cache_seq: int = -1
_cache_bytes: Optional[bytes] = None
_last_update: float = 0.0
_grid_fps: float = 0.0
_frame_count: int = 0
_fps_t0: float = time.time()


def _build_occupancy(pts: np.ndarray, origin: np.ndarray) -> Optional[bytes]:
    """Xây occupancy grid từ point cloud.

    Parameters
    ----------
    pts : (N, 3|4) float32
        Point cloud trong sensor frame (đã flip, chưa transform world).
    origin : (3,) float64
        Sensor origin trong world frame (giả sử robot-centric = 0,0,0).

    Returns
    -------
    bytes or None
        Binary occupancy grid.
    """
    if len(pts) == 0:
        return None

    xyz = pts[:, :3].astype(np.float64)

    # Giới hạn khoảng cách
    dists = np.linalg.norm(xyz, axis=1)
    xyz = xyz[dists <= RANGE_M]
    if len(xyz) == 0:
        return None

    # Voxel keys
    keys = np.floor(xyz / VOXEL_M).astype(np.int32)

    # Giới hạn kích thước grid
    half = MAX_DIM // 2
    keys = np.clip(keys, -half, half - 1)

    # Shift về [0, MAX_DIM)
    keys += half
    dims = np.array([MAX_DIM, MAX_DIM, MAX_DIM], dtype=np.int32)

    # Flat index
    flat = (keys[:, 0] * dims[1] + keys[:, 1]) * dims[2] + keys[:, 2]

    # Mark occupied voxels
    occupied = np.zeros(MAX_DIM * MAX_DIM * MAX_DIM, dtype=np.uint8)
    occupied[np.unique(flat)] = 2  # occupied

    # Ray casting: đánh dấu free space từ sensor origin đến mỗi điểm
    origin_key = np.floor(origin / VOXEL_M).astype(np.int32) + half
    origin_key = np.clip(origin_key, 0, MAX_DIM - 1)

    # Sample ray casting (không cast tất cả — quá chậm)
    # Chỉ cast mỗi 50th điểm để tiết kiệm
    step = max(1, len(xyz) // 2000)
    for i in range(0, len(xyz), step):
        end_key = keys[i]
        _mark_ray_free(occupied, origin_key, end_key, dims)

    # Serialize: [int32 dims[3]] + [uint8 grid]
    header = struct.pack("<3i", dims[0], dims[1], dims[2])
    return header + occupied.tobytes()


def _mark_ray_free(grid: np.ndarray, start: np.ndarray, end: np.ndarray,
                   dims: np.ndarray):
    """Bresenham 3D — đánh dấu voxels free giữa start và end."""
    x0, y0, z0 = int(start[0]), int(start[1]), int(start[2])
    x1, y1, z1 = int(end[0]), int(end[1]), int(end[2])

    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    dz = abs(z1 - z0)
    sx = 1 if x1 > x0 else -1
    sy = 1 if y1 > y0 else -1
    sz = 1 if z1 > z0 else -1

    if dx >= dy and dx >= dz:
        err_y = dx / 2
        err_z = dx / 2
        while x0 != x1:
            if 0 <= x0 < dims[0] and 0 <= y0 < dims[1] and 0 <= z0 < dims[2]:
                idx = (x0 * dims[1] + y0) * dims[2] + z0
                if grid[idx] == 0:
                    grid[idx] = 1
            err_y -= dy
            if err_y < 0:
                y0 += sy
                err_y += dx
            err_z -= dz
            if err_z < 0:
                z0 += sz
                err_z += dx
            x0 += sx
    elif dy >= dz:
        err_x = dy / 2
        err_z = dy / 2
        while y0 != y1:
            if 0 <= x0 < dims[0] and 0 <= y0 < dims[1] and 0 <= z0 < dims[2]:
                idx = (x0 * dims[1] + y0) * dims[2] + z0
                if grid[idx] == 0:
                    grid[idx] = 1
            err_x -= dx
            if err_x < 0:
                x0 += sx
                err_x += dy
            err_z -= dz
            if err_z < 0:
                z0 += sz
                err_z += dy
            y0 += sy
    else:
        err_x = dz / 2
        err_y = dz / 2
        while z0 != z1:
            if 0 <= x0 < dims[0] and 0 <= y0 < dims[1] and 0 <= z0 < dims[2]:
                idx = (x0 * dims[1] + y0) * dims[2] + z0
                if grid[idx] == 0:
                    grid[idx] = 1
            err_x -= dx
            if err_x < 0:
                x0 += sx
                err_x += dz
            err_y -= dy
            if err_y < 0:
                y0 += sy
                err_y += dz
            z0 += sz


def get_occupancy_binary(resolution: Optional[float] = None) -> Optional[bytes]:
    """Trả occupancy grid dạng binary, cached theo frame sequence."""
    global _cache_seq, _cache_bytes, _last_update, _grid_fps
    global _frame_count, _fps_t0

    if resolution is not None and resolution > 0:
        voxel = resolution
    else:
        voxel = VOXEL_M

    with _lock:
        seq = livox_ros2._frame_seq
        if _cache_seq == seq and _cache_bytes is not None:
            return _cache_bytes

        pts = livox_ros2.get_pointcloud_points()
        if pts is None or len(pts) == 0:
            return None

        origin = np.zeros(3, dtype=np.float64)
        data = _build_occupancy(pts, origin)

        _cache_seq = seq
        _cache_bytes = data
        _last_update = time.time()

        # FPS counter
        _frame_count += 1
        now = time.time()
        elapsed = now - _fps_t0
        if elapsed >= 1.0:
            _grid_fps = _frame_count / elapsed
            _frame_count = 0
            _fps_t0 = now

        return data


def get_status() -> dict:
    """Trả trạng thái processing."""
    return {
        "voxel_m": VOXEL_M,
        "range_m": RANGE_M,
        "max_dim": MAX_DIM,
        "last_update": _last_update,
        "fps": round(_grid_fps, 1),
    }
