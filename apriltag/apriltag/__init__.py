"""
AprilTag detection & object mapping for Unitree G1 workspace.

Marker map (mặc định):
  ID 0 → Thùng carton
  ID 1 → Bàn 1
  ID 2 → Bàn 2
  ID 3 → Mặt đất
"""

from .markers import MarkerInfo, MarkerRegistry, load_registry
from .detector import AprilTagDetector, Detection
from .pose import (
    draw_object_bbox,
    estimate_pose,
    object_bbox_corners_from_extents,
    object_bbox_corners_tag_frame,
    rvec_tvec_to_matrix,
)

__all__ = [
    "MarkerInfo",
    "MarkerRegistry",
    "load_registry",
    "AprilTagDetector",
    "Detection",
    "estimate_pose",
    "rvec_tvec_to_matrix",
    "draw_object_bbox",
    "object_bbox_corners_from_extents",
    "object_bbox_corners_tag_frame",
]

__version__ = "0.1.0"
