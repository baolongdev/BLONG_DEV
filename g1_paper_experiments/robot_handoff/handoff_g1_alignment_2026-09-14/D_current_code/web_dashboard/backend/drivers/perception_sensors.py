"""
perception_sensors.py — Thông số cảm biến perception G1 (LIVOX-MID360, D435i).

Mount poses lấy từ g1_29dof.urdf (torso_link → mid360_link / d435_link).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

# --- URDF mount (torso_link → sensor link) ---
MID360_MOUNT = {
    "parent_link": "torso_link",
    "child_link": "mid360_link",
    "xyz": [0.0002835, 0.00003, 0.40618],
    "rpy": [0.0, 0.04014257279586953, 0.0],
}

D435I_MOUNT = {
    "parent_link": "torso_link",
    "child_link": "d435_link",
    "xyz": [0.0576235, 0.01753, 0.41987],
    "rpy": [0.0, 0.8307767239493009, 0.0],
}

HEAD_CAMERA_ANGLES = [
    {"deg": 92.3, "label": "Head main FOV"},
    {"deg": 7.0, "label": "Head center narrow"},
    {"deg": 52.0, "label": "Head side FOV"},
]

# Phần cứng bên trong D435i: 3 camera (IR Left/Right + RGB) + IR projector + IMU.
# Depth = stereo matching từ cặp IR (không phải 1 camera đơn). Thứ tự trái→phải.
D435I_COMPONENTS = (
    {
        "key": "ir_left",
        "label": "IR Left Camera",
        "count": 1,
        "kind": "ir_camera",
        "shutter": "global",
        "role": "Stereo IR trái — dùng tính depth",
    },
    {
        "key": "ir_projector",
        "label": "IR Projector",
        "count": 1,
        "kind": "emitter",
        "role": "Chiếu họa tiết IR tăng chất lượng đo sâu",
    },
    {
        "key": "ir_right",
        "label": "IR Right Camera",
        "count": 1,
        "kind": "ir_camera",
        "shutter": "global",
        "role": "Stereo IR phải — dùng tính depth",
    },
    {
        "key": "rgb",
        "label": "RGB Camera",
        "count": 1,
        "kind": "color_camera",
        "role": "Ảnh màu (căn chỉnh được với depth)",
    },
    {
        "key": "imu",
        "label": "IMU (6DoF)",
        "count": 1,
        "kind": "imu",
        "role": "Gia tốc kế + con quay hồi chuyển",
    },
)


class LivoxMID360:
    """LIVOX-MID360 LiDAR trên đầu G1 — omnidirectional scanning."""

    name = "LIVOX-MID360"
    sensor_type = "lidar"

    def __init__(self) -> None:
        self.horizontal_fov_deg = 360.0
        # MID360 quét lệch, KHÔNG đối xứng: ±29.5° là mô hình sai.
        # Datasheet Livox cho -7°..+52° trong frame CẢM BIẾN, và đo thực tế trên
        # rt/utlidar/cloud_livox_mid360 đúng vậy (elevation -7.4°..+50.8°).
        # NHƯNG trên G1 cảm biến gắn ÚP NGƯỢC (livox_ros2.FLIP_UPSIDE_DOWN),
        # nên trong frame mid360_link tầm quét lật thành -52°..+7° — quét XUỐNG,
        # đúng nhu cầu nhìn mặt sàn/vật cản của robot.
        self.vertical_min_deg = -52.0
        self.vertical_max_deg = 7.0
        self.vertical_fov_deg = self.vertical_max_deg - self.vertical_min_deg  # 59°
        self.max_range_m = 40.0
        self.points_per_second = 200_000
        self.mount = dict(MID360_MOUNT)

    def get_fov_info(self) -> Dict[str, Any]:
        return {
            "sensor": self.name,
            "type": self.sensor_type,
            "horizontal_fov_deg": self.horizontal_fov_deg,
            "vertical_fov_deg": self.vertical_fov_deg,
            "vertical_range_deg": [self.vertical_min_deg, self.vertical_max_deg],
            "description": (
                "Omnidirectional full-angle scanning — horizontal 360°, "
                f"vertical {self.vertical_min_deg:+g}°..{self.vertical_max_deg:+g}° "
                "(lệch lên, không đối xứng)"
            ),
        }

    def get_point_cloud_config(self) -> Dict[str, Any]:
        return {
            "max_range_m": self.max_range_m,
            "points_per_second": self.points_per_second,
            "vertical_angle_deg": [self.vertical_min_deg, self.vertical_max_deg],
            "resolution_deg": {"horizontal": 0.1, "vertical": 0.2},
        }

    def get_visualization_angles(self) -> List[Dict[str, Any]]:
        return [
            {"deg": self.vertical_fov_deg, "label": "Vertical FOV"},
            *[{"deg": a["deg"], "label": a["label"]} for a in HEAD_CAMERA_ANGLES],
        ]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "type": self.sensor_type,
            "fov": self.get_fov_info(),
            "point_cloud": self.get_point_cloud_config(),
            "mount": self.mount,
            "visualization_angles": self.get_visualization_angles(),
        }


class D435iDepthCamera:
    """Intel RealSense D435i — depth + RGB trên G1."""

    name = "Intel RealSense D435i"
    sensor_type = "depth_camera"

    def __init__(self) -> None:
        # D435i FOV theo spec sheet Intel. Depth (stereo) rộng hơn RGB.
        self.horizontal_fov_deg = 87.0
        self.vertical_fov_deg = 58.0
        self.diagonal_fov_deg = 95.0
        # RGB module hẹp hơn depth.
        self.color_horizontal_fov_deg = 69.0
        self.color_vertical_fov_deg = 42.0
        self.color_diagonal_fov_deg = 77.0
        self.min_range_m = 0.2
        self.max_range_m = 10.0
        self.mount = dict(D435I_MOUNT)
        # Trục quang nghiêng = mount pitch (Y). 0.83078 rad ≈ 47.6° dưới phương ngang
        # ⇔ 42.4° so với trục đứng robot.
        self.tilt_from_horizontal_deg = round(math.degrees(D435I_MOUNT["rpy"][1]), 1)
        self.tilt_from_vertical_deg = round(90.0 - self.tilt_from_horizontal_deg, 1)
        # Offset tâm quang trong khung d435_link (m): +X forward, +Y left, +Z up.
        # RGB lệch phải (~-Y ≈ 15mm) so với depth (left IR imager) theo layout D435i.
        self.depth_optical_offset = [0.0, 0.0, 0.0]
        self.color_optical_offset = [0.0, -0.015, 0.0]

    def get_fov_info(self) -> Dict[str, Any]:
        return {
            "sensor": self.name,
            "type": self.sensor_type,
            "horizontal_fov_deg": self.horizontal_fov_deg,
            "vertical_fov_deg": self.vertical_fov_deg,
            "diagonal_fov_deg": self.diagonal_fov_deg,
            "description": "Stereo depth + RGB for close-range spatial awareness",
        }

    def get_color_fov_info(self) -> Dict[str, Any]:
        return {
            "horizontal_fov_deg": self.color_horizontal_fov_deg,
            "vertical_fov_deg": self.color_vertical_fov_deg,
            "diagonal_fov_deg": self.color_diagonal_fov_deg,
        }

    def get_optical(self) -> Dict[str, Any]:
        """Hình học quang học để dựng frustum chính xác (tilt + tâm quang riêng)."""
        return {
            "tilt_from_horizontal_deg": self.tilt_from_horizontal_deg,
            "tilt_from_vertical_deg": self.tilt_from_vertical_deg,
            "min_range_m": self.min_range_m,
            "max_range_m": self.max_range_m,
            "depth_optical_offset": self.depth_optical_offset,
            "color_optical_offset": self.color_optical_offset,
        }

    def get_visual_angles(self) -> List[Dict[str, Any]]:
        return list(HEAD_CAMERA_ANGLES)

    def get_hardware(self) -> Dict[str, Any]:
        """Linh kiện bên trong D435i (3 camera + projector + IMU)."""
        cam_count = sum(
            c["count"]
            for c in D435I_COMPONENTS
            if c["kind"] in ("ir_camera", "color_camera")
        )
        return {
            "components": [dict(c) for c in D435I_COMPONENTS],
            "camera_count": cam_count,
            "imu": True,
            "depth_source": (
                "Depth = stereo matching từ IR Left + IR Right (Global Shutter) "
                "+ IR projector — không phải một camera đơn"
            ),
        }

    def get_depth_stream(self) -> Dict[str, Any]:
        return {
            "format": "Z16",
            "width": 848,
            "height": 480,
            "fps": 30,
            "min_depth_m": 0.2,
            "max_depth_m": self.max_range_m,
            "preview_endpoint": "/api/sensors/d435i/depth",
        }

    def get_color_stream(self) -> Dict[str, Any]:
        return {
            "format": "BGR8",
            "width": 1280,
            "height": 720,
            "fps": 30,
            "preview_endpoint": "/api/sensors/d435i/color",
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "type": self.sensor_type,
            "fov": self.get_fov_info(),
            "color_fov": self.get_color_fov_info(),
            "optical": self.get_optical(),
            "hardware": self.get_hardware(),
            "depth_stream": self.get_depth_stream(),
            "color_stream": self.get_color_stream(),
            "mount": self.mount,
            "visual_angles": self.get_visual_angles(),
        }


_livox = LivoxMID360()
_d435i = D435iDepthCamera()


def get_livox_mid360() -> Dict[str, Any]:
    return _livox.to_dict()


def get_d435i() -> Dict[str, Any]:
    return _d435i.to_dict()


def get_merged_fov() -> Dict[str, Any]:
    return {
        "description": "Combined FOV of LIVOX-MID360 + Intel D435i",
        "effective_coverage": (
            "Near 360° horizontal (LiDAR) with forward depth cone (D435i) "
            "for high-resolution close-range perception"
        ),
        "sensors": [_livox.name, _d435i.name],
        "horizontal_fov_deg": _livox.horizontal_fov_deg,
        "vertical_fov_deg": max(_livox.vertical_fov_deg, _d435i.vertical_fov_deg),
        "merged_with": "Intel D435i Depth Camera",
        "visualization_angles": _livox.get_visualization_angles(),
    }


def get_perception_bundle() -> Dict[str, Any]:
    return {
        "robot": "Unitree G1",
        "livox_mid360": get_livox_mid360(),
        "d435i": get_d435i(),
        "merged_fov": get_merged_fov(),
    }