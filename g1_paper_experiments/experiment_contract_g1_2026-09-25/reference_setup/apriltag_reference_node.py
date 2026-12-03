#!/usr/bin/env python3
"""AprilTag fiducial reference from the onboard aligned D435i color stream.

This is an algorithmically independent reference for FoundationPose, but it
uses the same physical camera. It must be described as a fiducial reference or
pseudo-ground-truth, not as an independent-sensor ground truth.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import rclpy
import yaml
from geometry_msgs.msg import PoseStamped
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, Image
from std_msgs.msg import String


def tag_object_points(size_m: float) -> np.ndarray:
    s = float(size_m) / 2.0
    return np.array(
        [[-s, s, 0.0], [s, s, 0.0], [s, -s, 0.0], [-s, -s, 0.0]],
        dtype=np.float64,
    )


def matrix_to_quaternion_xyzw(rotation: np.ndarray) -> np.ndarray:
    """Convert a proper 3x3 rotation matrix to normalized xyzw quaternion."""
    m = np.asarray(rotation, dtype=np.float64)
    q = np.empty(4, dtype=np.float64)
    trace = float(np.trace(m))
    if trace > 0.0:
        s = np.sqrt(trace + 1.0) * 2.0
        q[3] = 0.25 * s
        q[0] = (m[2, 1] - m[1, 2]) / s
        q[1] = (m[0, 2] - m[2, 0]) / s
        q[2] = (m[1, 0] - m[0, 1]) / s
    else:
        i = int(np.argmax(np.diag(m)))
        if i == 0:
            s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
            q[:] = [0.25 * s, (m[0, 1] + m[1, 0]) / s,
                    (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
        elif i == 1:
            s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
            q[:] = [(m[0, 1] + m[1, 0]) / s, 0.25 * s,
                    (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
        else:
            s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
            q[:] = [(m[0, 2] + m[2, 0]) / s,
                    (m[1, 2] + m[2, 1]) / s, 0.25 * s,
                    (m[1, 0] - m[0, 1]) / s]
    norm = float(np.linalg.norm(q))
    if norm == 0.0:
        raise ValueError("rotation produced a zero quaternion")
    return q / norm


def image_to_bgr(msg: Image) -> np.ndarray:
    channels_by_encoding = {
        "bgr8": 3, "rgb8": 3, "bgra8": 4, "rgba8": 4, "mono8": 1,
    }
    if msg.encoding not in channels_by_encoding:
        raise ValueError(f"unsupported image encoding: {msg.encoding}")
    channels = channels_by_encoding[msg.encoding]
    row = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)
    image = row[:, : msg.width * channels].reshape(msg.height, msg.width, channels)
    if msg.encoding == "rgb8":
        return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    if msg.encoding == "rgba8":
        return cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
    if msg.encoding == "bgra8":
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if msg.encoding == "mono8":
        return cv2.cvtColor(image.reshape(msg.height, msg.width), cv2.COLOR_GRAY2BGR)
    return image.copy()


def matrix_to_pose_message(matrix: np.ndarray, source: Image) -> PoseStamped:
    q = matrix_to_quaternion_xyzw(matrix[:3, :3])
    msg = PoseStamped()
    msg.header = source.header
    p = matrix[:3, 3]
    msg.pose.position.x = float(p[0])
    msg.pose.position.y = float(p[1])
    msg.pose.position.z = float(p[2])
    msg.pose.orientation.x = float(q[0])
    msg.pose.orientation.y = float(q[1])
    msg.pose.orientation.z = float(q[2])
    msg.pose.orientation.w = float(q[3])
    return msg


class FiducialReferenceNode(Node):
    def __init__(self, config_path: Path) -> None:
        super().__init__("g1_apriltag_reference")
        self.config_path = config_path.resolve()
        self.cfg = yaml.safe_load(self.config_path.read_text())
        self.tag_id = int(self.cfg["tag_id"])
        self.tag_size_m = float(self.cfg["tag_size_m"])
        self.tag_T_box = np.asarray(self.cfg["tag_T_box"], dtype=np.float64)
        if self.tag_T_box.shape != (4, 4):
            raise ValueError("tag_T_box must be a 4x4 matrix")
        self.minimum_tag_edge_px = float(self.cfg["minimum_tag_edge_px"])
        self.maximum_reprojection_error_px = float(
            self.cfg["maximum_reprojection_error_px"]
        )
        self.image_border_margin_px = float(self.cfg["image_border_margin_px"])

        family_name = str(self.cfg.get("family", "tag36h11")).lower()
        families = {
            "tag36h11": cv2.aruco.DICT_APRILTAG_36h11,
            "tag36h10": cv2.aruco.DICT_APRILTAG_36h10,
            "tag25h9": cv2.aruco.DICT_APRILTAG_25h9,
            "tag16h5": cv2.aruco.DICT_APRILTAG_16h5,
        }
        if family_name not in families:
            raise ValueError(f"unsupported AprilTag family: {family_name}")
        self.dictionary = cv2.aruco.getPredefinedDictionary(families[family_name])
        if hasattr(cv2.aruco, "DetectorParameters"):
            self.detector_params = cv2.aruco.DetectorParameters()
        else:
            self.detector_params = cv2.aruco.DetectorParameters_create()
        self.detector = None
        if hasattr(cv2.aruco, "ArucoDetector"):
            self.detector = cv2.aruco.ArucoDetector(
                self.dictionary, self.detector_params
            )

        image_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=ReliabilityPolicy.BEST_EFFORT,
            durability=DurabilityPolicy.VOLATILE,
        )
        info_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
        )
        self.camera_matrix: Optional[np.ndarray] = None
        self.distortion: Optional[np.ndarray] = None
        self.info_frame = ""
        self.tag_pub = self.create_publisher(
            PoseStamped, str(self.cfg["tag_pose_topic"]), 10
        )
        self.box_pub = self.create_publisher(
            PoseStamped, str(self.cfg["box_pose_topic"]), 10
        )
        self.status_pub = self.create_publisher(String, str(self.cfg["status_topic"]), 10)
        self.create_subscription(
            CameraInfo, str(self.cfg["camera_info_topic"]), self.on_camera_info, info_qos
        )
        self.create_subscription(
            Image, str(self.cfg["image_topic"]), self.on_image, image_qos
        )
        self.get_logger().info(
            f"reference tag ID={self.tag_id}, size={self.tag_size_m:.6f} m, "
            f"config={self.config_path}"
        )

    def on_camera_info(self, msg: CameraInfo) -> None:
        self.camera_matrix = np.asarray(msg.k, dtype=np.float64).reshape(3, 3)
        self.distortion = np.asarray(msg.d, dtype=np.float64).reshape(-1, 1)
        self.info_frame = msg.header.frame_id

    def publish_status(self, payload: dict) -> None:
        msg = String()
        msg.data = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        self.status_pub.publish(msg)

    def on_image(self, msg: Image) -> None:
        stamp_ns = int(msg.header.stamp.sec) * 1_000_000_000 + int(msg.header.stamp.nanosec)
        receive_ns = int(self.get_clock().now().nanoseconds)
        base = {
            "source_timestamp_ns": stamp_ns,
            "receive_timestamp_ns": receive_ns,
            "frame_id": msg.header.frame_id,
            "tag_id": self.tag_id,
            "tag_size_m": self.tag_size_m,
            "object_id": self.cfg.get("object_id", ""),
        }
        if self.camera_matrix is None or self.distortion is None:
            self.publish_status({**base, "valid": False, "reason": "NO_CAMERA_INFO"})
            return
        if self.info_frame and msg.header.frame_id != self.info_frame:
            self.publish_status({**base, "valid": False, "reason": "FRAME_MISMATCH"})
            return
        try:
            bgr = image_to_bgr(msg)
        except Exception as exc:
            self.publish_status({**base, "valid": False, "reason": "IMAGE_DECODE", "detail": str(exc)})
            return
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        def detect(image):
            if self.detector is not None:
                return self.detector.detectMarkers(image)
            return cv2.aruco.detectMarkers(
                image, self.dictionary, parameters=self.detector_params
            )

        corners_list, ids, _ = detect(gray)
        preprocessing = "grayscale"
        if ids is None or self.tag_id not in ids.reshape(-1):
            # The printed carton tag can be low contrast under current room
            # lighting. Keep raw detection first and use this deterministic
            # enhancement only when the requested tag is absent.
            enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
            fallback_corners, fallback_ids, _ = detect(enhanced)
            if fallback_ids is not None and self.tag_id in fallback_ids.reshape(-1):
                corners_list, ids = fallback_corners, fallback_ids
                preprocessing = "clahe_fallback"
        if ids is None:
            self.publish_status({**base, "valid": False, "reason": "TAG_NOT_FOUND",
                                 "detector_preprocessing": preprocessing})
            return
        indices = [i for i, value in enumerate(ids.reshape(-1)) if int(value) == self.tag_id]
        if not indices:
            self.publish_status({**base, "valid": False, "reason": "TARGET_TAG_NOT_FOUND",
                                 "detector_preprocessing": preprocessing})
            return
        corners = np.asarray(corners_list[indices[0]], dtype=np.float64).reshape(4, 2)
        edges = np.linalg.norm(corners - np.roll(corners, -1, axis=0), axis=1)
        minimum_edge = float(np.min(edges))
        margin = self.image_border_margin_px
        border_ok = bool(
            np.all(corners[:, 0] >= margin)
            and np.all(corners[:, 0] < msg.width - margin)
            and np.all(corners[:, 1] >= margin)
            and np.all(corners[:, 1] < msg.height - margin)
        )
        ok, rvec, tvec = cv2.solvePnP(
            tag_object_points(self.tag_size_m), corners, self.camera_matrix,
            self.distortion, flags=cv2.SOLVEPNP_IPPE_SQUARE,
        )
        if not ok:
            self.publish_status({**base, "valid": False, "reason": "PNP_FAILED"})
            return
        projected, _ = cv2.projectPoints(
            tag_object_points(self.tag_size_m), rvec, tvec,
            self.camera_matrix, self.distortion,
        )
        reprojection_error = float(
            np.sqrt(np.mean(np.sum((projected.reshape(4, 2) - corners) ** 2, axis=1)))
        )
        reasons = []
        if minimum_edge < self.minimum_tag_edge_px:
            reasons.append("TAG_TOO_SMALL")
        if not border_ok:
            reasons.append("TAG_NEAR_BORDER")
        if reprojection_error > self.maximum_reprojection_error_px:
            reasons.append("REPROJECTION_ERROR")

        rotation, _ = cv2.Rodrigues(rvec)
        camera_T_tag = np.eye(4, dtype=np.float64)
        camera_T_tag[:3, :3] = rotation
        camera_T_tag[:3, 3] = np.asarray(tvec).reshape(3)
        camera_T_box = camera_T_tag @ self.tag_T_box
        valid = not reasons
        payload = {
            **base,
            "valid": valid,
            "reason": "OK" if valid else "+".join(reasons),
            "minimum_tag_edge_px": minimum_edge,
            "reprojection_error_px": reprojection_error,
            "corners_px": corners.tolist(),
            "camera_T_tag": camera_T_tag.tolist(),
            "camera_T_box": camera_T_box.tolist(),
            "detector_preprocessing": preprocessing,
        }
        self.publish_status(payload)
        if valid:
            self.tag_pub.publish(matrix_to_pose_message(camera_T_tag, msg))
            self.box_pub.publish(matrix_to_pose_message(camera_T_box, msg))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    rclpy.init()
    node = FiducialReferenceNode(args.config)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
