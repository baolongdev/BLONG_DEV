"""
semantic_segmentation.py — Phân vùng semantic từ LiDAR point cloud.

Sử dụng rule-based segmentation (không cần DL model):
    1. Height-based: ground, ceiling
    2. Normal-based: wall, flat surfaces
    3. Clustering: obstacle, furniture

Label IDs:
    0 = ground
    1 = wall
    2 = obstacle (furniture, objects)
    3 = ceiling
    4 = unknown

Binary output:
    [uint32 num_points]
    [float32 x, float32 y, float32 z, uint32 label] × num_points

Env vars:
    SEG_GROUND_Z_MAX    — max z for ground (default 0.1 m above median)
    SEG_CEILING_Z_MIN   — min z for ceiling (default 2.0 m)
    SEG_WALL_THICK      — wall plane thickness (default 0.15 m)
    SEG_NORMAL_SAMPLES  — RANSAC samples for normal estimation (default 50)
"""

import os
import struct
import threading
import time
from typing import Dict, Optional

import numpy as np

from drivers import livox_ros2

_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
GROUND_Z_MAX: float = float(os.environ.get("SEG_GROUND_Z_MAX", "0.1"))
CEILING_Z_MIN: float = float(os.environ.get("SEG_CEILING_Z_MIN", "2.0"))
WALL_THICK: float = float(os.environ.get("SEG_WALL_THICK", "0.15"))
NORMAL_SAMPLES: int = int(os.environ.get("SEG_NORMAL_SAMPLES", "50"))

# Labels
LABEL_GROUND = 0
LABEL_WALL = 1
LABEL_OBSTACLE = 2
LABEL_CEILING = 3
LABEL_UNKNOWN = 4

LABEL_NAMES = {
    LABEL_GROUND: "ground",
    LABEL_WALL: "wall",
    LABEL_OBSTACLE: "obstacle",
    LABEL_CEILING: "ceiling",
    LABEL_UNKNOWN: "unknown",
}

LABEL_COLORS = {
    LABEL_GROUND: [0.2, 0.6, 0.2],    # green
    LABEL_WALL: [0.8, 0.4, 0.0],      # orange
    LABEL_OBSTACLE: [0.8, 0.0, 0.0],  # red
    LABEL_CEILING: [0.4, 0.4, 0.8],   # blue
    LABEL_UNKNOWN: [0.5, 0.5, 0.5],   # gray
}

_cache_seq: int = -1
_cache_bytes: Optional[bytes] = None
_last_update: float = 0.0


def _estimate_normals(pts: np.ndarray, k: int = 10) -> np.ndarray:
    """Estimate surface normals bằng PCA trên k nearest neighbors."""
    n = len(pts)
    if n < k:
        return np.zeros((n, 3), dtype=np.float64)

    normals = np.zeros((n, 3), dtype=np.float64)

    # Dùng voxel grid để accelerate nearest neighbor search
    voxel_size = 0.1
    keys = np.floor(pts[:, :3] / voxel_size).astype(np.int32)
    hash_map: Dict[tuple, list] = {}
    for i, key in enumerate(keys):
        tk = (int(key[0]), int(key[1]), int(key[2]))
        if tk not in hash_map:
            hash_map[tk] = []
        hash_map[tk].append(i)

    for i in range(n):
        # Gather neighbors from nearby voxels
        pk = keys[i]
        neighbors = []
        for dx in range(-1, 2):
            for dy in range(-1, 2):
                for dz in range(-1, 2):
                    nk = (int(pk[0] + dx), int(pk[1] + dy), int(pk[2] + dz))
                    if nk in hash_map:
                        neighbors.extend(hash_map[nk])

        if len(neighbors) < 3:
            continue

        # Take closest k neighbors
        if len(neighbors) > k * 3:
            diffs = pts[neighbors, :3] - pts[i, :3]
            dists = np.sum(diffs ** 2, axis=1)
            idx = np.argpartition(dists, k * 3)[:k * 3]
            neighbors = [neighbors[j] for j in idx]

        neighbor_pts = pts[neighbors, :3]
        centroid = neighbor_pts.mean(axis=0)
        cov = np.cov((neighbor_pts - centroid).T)

        # Eigen decomposition — smallest eigenvalue → normal
        try:
            eigenvalues, eigenvectors = np.linalg.eigh(cov)
            normals[i] = eigenvectors[:, 0]  # smallest eigenvalue
        except np.linalg.LinAlgError:
            pass

    return normals


def _segment_labels(pts: np.ndarray) -> np.ndarray:
    """Phân loại mỗi điểm thành semantic label."""
    n = len(pts)
    labels = np.full(n, LABEL_UNKNOWN, dtype=np.uint32)
    xyz = pts[:, :3]

    # Median z để xác định ground level
    z_vals = xyz[:, 2]
    ground_z = np.median(z_vals)

    # 1. Ground: z gần ground_z (dùng ±abs để bắt cả trên và dưới median)
    ground_mask = np.abs(z_vals - ground_z) < GROUND_Z_MAX
    labels[ground_mask] = LABEL_GROUND

    # 2. Ceiling: z cao
    ceiling_mask = z_vals > CEILING_Z_MIN
    labels[ceiling_mask] = LABEL_CEILING

    # 3. Estimate normals cho non-ground, non-ceiling
    remaining = ~(ground_mask | ceiling_mask)
    if np.sum(remaining) > 20:
        normals = _estimate_normals(xyz[remaining])

        # Wall: normal gần như HORIZONTAL (|nz| < 0.2) — tức surface phẳng đứng
        # nz ≈ 1 → surface ngang (floor/ceiling), nz ≈ 0 → surface đứng (wall)
        wall_mask = np.abs(normals[:, 2]) < 0.2
        rem_indices = np.where(remaining)[0]
        wall_indices = rem_indices[wall_mask]
        labels[wall_indices] = LABEL_WALL

    # 4. Obstacle: còn lại (không ground, không wall, không ceiling)
    obstacle_mask = labels == LABEL_UNKNOWN
    labels[obstacle_mask] = LABEL_OBSTACLE

    return labels


def get_segmentation_binary() -> Optional[bytes]:
    """Trả segmentation dạng binary, cached theo frame sequence."""
    global _cache_seq, _cache_bytes, _last_update

    with _lock:
        seq = livox_ros2._frame_seq
        if _cache_seq == seq and _cache_bytes is not None:
            return _cache_bytes

        pts = livox_ros2.get_pointcloud_points()
        if pts is None or len(pts) == 0:
            return None

        labels = _segment_labels(pts)
        n = len(pts)

        # Pack: [uint32 n][float32 x,y,z, uint32 label] × n
        header = struct.pack("<I", n)
        interleaved = np.empty(n * 4, dtype=np.float32)
        interleaved[0::4] = pts[:, 0]
        interleaved[1::4] = pts[:, 1]
        interleaved[2::4] = pts[:, 2]
        interleaved[3::4] = labels.view(np.float32)

        data = header + interleaved.tobytes()
        _cache_seq = seq
        _cache_bytes = data
        _last_update = time.time()
        return data


def get_labels_info() -> Dict[str, list]:
    """Trả thông tin về các labels."""
    return {
        "labels": [
            {"id": k, "name": v, "color": LABEL_COLORS[k]}
            for k, v in LABEL_NAMES.items()
        ]
    }


def get_status() -> dict:
    return {
        "ground_z_max": GROUND_Z_MAX,
        "ceiling_z_min": CEILING_Z_MIN,
        "wall_thick": WALL_THICK,
        "last_update": _last_update,
    }
