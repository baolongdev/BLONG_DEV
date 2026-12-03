from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Iterable

import numpy as np


OPTICAL_TO_ROBOT = np.array(
    [[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]], dtype=float
)


def wrap_angle(value: float) -> float:
    return math.atan2(math.sin(value), math.cos(value))


def rpy_matrix(roll: float, pitch: float, yaw: float) -> np.ndarray:
    cr, sr = math.cos(roll), math.sin(roll)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    return np.array([
        [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
        [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
        [-sp, cp * sr, cp * cr],
    ])


def parse_pose_json(text: str) -> tuple[float, np.ndarray]:
    root = json.loads(text)
    if not root.get("valid", False):
        raise ValueError("FoundationPose pose is invalid")
    if root.get("transform") != "camera_T_object":
        raise ValueError("unexpected FoundationPose transform contract")
    matrix = np.asarray(root.get("matrix"), dtype=float)
    if matrix.shape != (4, 4) or not np.all(np.isfinite(matrix)):
        raise ValueError("FoundationPose matrix must be finite 4x4")
    if not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-5):
        raise ValueError("FoundationPose matrix bottom row is invalid")
    rotation = matrix[:3, :3]
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=0.05):
        raise ValueError("FoundationPose rotation is not orthonormal")
    stamp = float(root["timestamp"])
    if not math.isfinite(stamp):
        raise ValueError("FoundationPose timestamp is non-finite")
    return stamp, matrix


def parse_status_json(text: str) -> tuple[float, bool]:
    root = json.loads(text)
    stamp = float(root["timestamp"])
    return stamp, bool(root.get("pose_valid", False))


def base_object(camera_object: np.ndarray, xyz: Iterable[float], rpy: Iterable[float],
                object_z_correction: float) -> np.ndarray:
    xyz = np.asarray(tuple(xyz), dtype=float)
    angles = tuple(rpy)
    result = np.eye(4)
    result[:3, :3] = rpy_matrix(*angles) @ OPTICAL_TO_ROBOT
    result[:3, 3] = xyz
    correction = np.eye(4)
    correction[:3, :3] = rpy_matrix(0.0, 0.0, object_z_correction)
    return result @ camera_object @ correction


def box_planar_pose(transform: np.ndarray) -> tuple[float, float, float]:
    """Return box center x/y in base and yaw error of the nearest side face."""
    object_xy = transform[:2, 3]
    if np.linalg.norm(object_xy) < 1e-6:
        raise ValueError("box is at robot center")
    object_to_robot = -object_xy / np.linalg.norm(object_xy)
    best = None
    for normal_object in (
        np.array([1.0, 0.0, 0.0]), np.array([-1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]), np.array([0.0, -1.0, 0.0]),
    ):
        normal = transform[:3, :3] @ normal_object
        horizontal = normal[:2]
        if np.linalg.norm(horizontal) < 1e-6:
            continue
        horizontal /= np.linalg.norm(horizontal)
        score = float(horizontal @ object_to_robot)
        if best is None or score > best[0]:
            best = (score, horizontal)
    if best is None or best[0] < 0.5:
        raise ValueError("no stable box side face points toward robot")
    normal = best[1]
    yaw_error = wrap_angle(math.atan2(-normal[1], -normal[0]))
    return float(object_xy[0]), float(object_xy[1]), yaw_error


@dataclass(frozen=True)
class GraspRegion:
    x_min: float
    x_max: float
    y_abs_max: float
    yaw_abs_max: float

    def __post_init__(self):
        if not (0.0 < self.x_min < self.x_max):
            raise ValueError("grasp x bounds must satisfy 0 < min < max")
        if self.y_abs_max <= 0.0 or self.yaw_abs_max <= 0.0:
            raise ValueError("grasp lateral/yaw bounds must be positive")

    def contains(self, pose: tuple[float, float, float]) -> bool:
        x, y, yaw = pose
        return self.x_min <= x <= self.x_max and abs(y) <= self.y_abs_max \
            and abs(yaw) <= self.yaw_abs_max

    def margins(self, pose: tuple[float, float, float]) -> tuple[float, float, float]:
        x, y, yaw = pose
        x_margin = min(x - self.x_min, self.x_max - x)
        return x_margin, self.y_abs_max - abs(y), self.yaw_abs_max - abs(yaw)


@dataclass(frozen=True)
class Primitive:
    name: str
    vx: float = 0.0
    vy: float = 0.0
    wz: float = 0.0
    duration: float = 0.0


def choose_primitive(pose: tuple[float, float, float], region: GraspRegion,
                     primitives: dict[str, Primitive], allow_backward: bool) -> Primitive | None:
    """Deterministic, non-chattering priority: yaw, lateral, then distance."""
    x, y, yaw = pose
    if yaw > region.yaw_abs_max:
        return primitives["yaw_left"] if "yaw_left" in primitives else None
    if yaw < -region.yaw_abs_max:
        return primitives["yaw_right"] if "yaw_right" in primitives else None
    if y > region.y_abs_max:
        return primitives["left"]
    if y < -region.y_abs_max:
        return primitives["right"]
    if x > region.x_max:
        return primitives["forward"]
    if x < region.x_min and allow_backward:
        return primitives["backward"]
    return None


def median_pose(samples: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    if not samples:
        raise ValueError("at least one sample is required")
    values = np.asarray(samples, dtype=float)
    return (float(np.median(values[:, 0])), float(np.median(values[:, 1])),
            float(math.atan2(np.median(np.sin(values[:, 2])),
                             np.median(np.cos(values[:, 2])))))
