#!/usr/bin/env python3
"""Capture surveyed box pairs and fit a fixed-posture camera-to-base transform.

This tool only subscribes to ROS topics. It never publishes a robot command or
a canonical camera TF. The output is a candidate that requires physical review.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from collections import deque
from pathlib import Path

import numpy as np


LEGACY_FIELDS = [
    "sample_id", "setup_id", "head_posture_id", "base_box_yaw_method", "source_time_ns",
    "host_receive_time_ns", "camera_frame", "survey_uncertainty_mm",
    "odom_source_time_ns", "odom_skew_ms", "odom_z_m",
    "odom_qx", "odom_qy", "odom_qz", "odom_qw",
    "base_box_x_m", "base_box_y_m", "base_box_z_m",
    "base_box_qx", "base_box_qy", "base_box_qz", "base_box_qw",
    "camera_box_x_m", "camera_box_y_m", "camera_box_z_m",
    "camera_box_qx", "camera_box_qy", "camera_box_qz", "camera_box_qw",
]
FIELDS = LEGACY_FIELDS + ["odom_x_m", "odom_y_m", "odom_minus_pose_ms"]


def quaternion_matrix(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=float)
    if q.shape != (4,) or not np.all(np.isfinite(q)):
        raise ValueError("quaternion must contain four finite numbers")
    norm = np.linalg.norm(q)
    if not 0.95 <= norm <= 1.05:
        raise ValueError(f"quaternion norm {norm:.5f} is not near one")
    x, y, z, w = q / norm
    return np.array([
        [1 - 2 * (y*y + z*z), 2 * (x*y - z*w), 2 * (x*z + y*w)],
        [2 * (x*y + z*w), 1 - 2 * (x*x + z*z), 2 * (y*z - x*w)],
        [2 * (x*z - y*w), 2 * (y*z + x*w), 1 - 2 * (x*x + y*y)],
    ])


def pose_matrix(position: list[float], quaternion: list[float]) -> np.ndarray:
    p = np.asarray(position, dtype=float)
    if p.shape != (3,) or not np.all(np.isfinite(p)):
        raise ValueError("position must contain three finite numbers")
    result = np.eye(4)
    result[:3, :3] = quaternion_matrix(np.asarray(quaternion, dtype=float))
    result[:3, 3] = p
    return result


def invert(transform: np.ndarray) -> np.ndarray:
    result = np.eye(4)
    result[:3, :3] = transform[:3, :3].T
    result[:3, 3] = -result[:3, :3] @ transform[:3, 3]
    return result


def rotation_error_deg(a: np.ndarray, b: np.ndarray) -> float:
    cosine = (np.trace(a.T @ b) - 1.0) / 2.0
    return math.degrees(math.acos(float(np.clip(cosine, -1.0, 1.0))))


def fit_transform(samples: list[np.ndarray]) -> np.ndarray:
    if not samples:
        raise ValueError("at least one transform is required")
    result = np.eye(4)
    result[:3, 3] = np.median([s[:3, 3] for s in samples], axis=0)
    summed_rotation = sum((s[:3, :3] for s in samples), np.zeros((3, 3)))
    u, _, vt = np.linalg.svd(summed_rotation)
    correction = np.diag([1.0, 1.0, np.linalg.det(u @ vt)])
    result[:3, :3] = u @ correction @ vt
    return result


def fit_setup_weighted(rows: list[dict]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    if not rows:
        raise ValueError("no training rows")
    setup_ids = sorted({row["setup_id"] for row in rows})
    setup_transforms = {
        setup_id: fit_transform([row["base_T_camera"] for row in rows
                                 if row["setup_id"] == setup_id])
        for setup_id in setup_ids
    }
    return fit_transform(list(setup_transforms.values())), setup_transforms


def fit_points_setup_weighted(rows: list[dict]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Fit translation from surveyed centers after a setup-balanced rotation.

    A small planar-tag orientation error can move the inferred camera origin
    by centimeters at an 0.8 m range. Use the measured 3D center positions
    directly for translation rather than taking translation from each full
    SE(3) composition. The rotation remains conditional on surveyed box yaw.
    """
    rotation_estimate, _ = fit_setup_weighted(rows)
    rotation = rotation_estimate[:3, :3]
    setup_ids = sorted({row["setup_id"] for row in rows})
    setup_translations = {}
    for setup_id in setup_ids:
        subset = [row for row in rows if row["setup_id"] == setup_id]
        base_center = np.median([row["base_box_T"][:3, 3] for row in subset], axis=0)
        camera_center = np.median([row["camera_box_T"][:3, 3] for row in subset], axis=0)
        setup_translations[setup_id] = base_center - rotation @ camera_center
    estimate = np.eye(4)
    estimate[:3, :3] = rotation
    estimate[:3, 3] = np.median(list(setup_translations.values()), axis=0)
    return estimate, setup_translations


def read_pairs(paths: list[Path]) -> list[dict]:
    rows = []
    ids = set()
    for path in paths:
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            # CAL01 and the first CAL02 capture predate horizontal odometry
            # columns; retain them as calibration inputs without inventing data.
            missing = set(LEGACY_FIELDS) - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"{path}: missing columns {sorted(missing)}")
            for row in reader:
                sample_id = row["sample_id"]
                if sample_id in ids:
                    raise ValueError(f"duplicate sample_id: {sample_id}")
                ids.add(sample_id)
                if row["camera_frame"] != "camera_color_optical_frame":
                    raise ValueError(f"{sample_id}: unexpected camera frame")
                row["odom_skew_ms"] = float(row["odom_skew_ms"])
                row["odom_z_m"] = float(row["odom_z_m"])
                if not 0 <= row["odom_skew_ms"] <= 50.0:
                    raise ValueError(f"{sample_id}: odometry timestamp skew exceeds 50 ms")
                row["odom_rotation"] = quaternion_matrix(np.array([
                    float(row[f"odom_q{axis}"]) for axis in "xyzw"]))
                for prefix in ("base_box", "camera_box"):
                    position = [float(row[f"{prefix}_{axis}_m"]) for axis in "xyz"]
                    quaternion = [float(row[f"{prefix}_q{axis}"]) for axis in "xyzw"]
                    row[prefix + "_T"] = pose_matrix(position, quaternion)
                row["base_T_camera"] = row["base_box_T"] @ invert(row["camera_box_T"])
                row["survey_uncertainty_mm"] = float(row["survey_uncertainty_mm"])
                if row["survey_uncertainty_mm"] <= 0:
                    raise ValueError(f"{sample_id}: survey uncertainty must be positive")
                rows.append(row)
    if not rows:
        raise ValueError("no captured pose pairs")
    return rows


def quantiles(values: list[float]) -> dict:
    if not values:
        return {"median": None, "p95": None, "max": None}
    return {
        "median": float(np.median(values)),
        "p95": float(np.percentile(values, 95)),
        "max": float(np.max(values)),
    }


def capture(args: argparse.Namespace) -> None:
    import rclpy
    from geometry_msgs.msg import PoseStamped
    from nav_msgs.msg import Odometry
    from rclpy.node import Node
    from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy

    if args.output.exists():
        raise ValueError(f"output already exists: {args.output}")
    if args.survey_uncertainty_mm <= 0 or args.duration_s <= 0:
        raise ValueError("survey uncertainty and duration must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    half_yaw = args.base_box_yaw_rad / 2.0
    base_q = [0.0, 0.0, math.sin(half_yaw), math.cos(half_yaw)]

    class Recorder(Node):
        def __init__(self):
            super().__init__("surveyed_box_camera_capture")
            self.rows = []
            self.rejected_frames = 0
            self.rejected_odom_skew = 0
            self.last_stamp_ns = -1
            self.odom = deque(maxlen=200)
            self.pending_poses = deque()
            qos = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=20,
                             reliability=ReliabilityPolicy.BEST_EFFORT)
            self.create_subscription(PoseStamped, args.topic, self.on_pose, qos)
            self.create_subscription(Odometry, "/dog_odom", self.on_odom, qos)

        def on_odom(self, message):
            stamp = message.header.stamp.sec * 1_000_000_000 + message.header.stamp.nanosec
            self.odom.append((stamp, message.pose.pose))
            self.match_pending()

        def on_pose(self, message):
            stamp = message.header.stamp.sec * 1_000_000_000 + message.header.stamp.nanosec
            if message.header.frame_id != "camera_color_optical_frame" or stamp <= self.last_stamp_ns:
                self.rejected_frames += 1
                return
            p, q = message.pose.position, message.pose.orientation
            try:
                pose_matrix([p.x, p.y, p.z], [q.x, q.y, q.z, q.w])
            except ValueError:
                self.rejected_frames += 1
                return
            self.last_stamp_ns = stamp
            self.pending_poses.append((stamp, time.time_ns(), message.pose))
            self.match_pending()

        def match_pending(self):
            # The tag node may publish a pose before this subscriber has spun
            # the nearest odometry callback. Wait for future odometry instead
            # of rejecting every otherwise-valid source-time pair on arrival.
            while self.pending_poses and self.odom:
                stamp, host_receive_ns, pose = self.pending_poses[0]
                # Do not settle for an older odometry sample merely because
                # it is inside the tolerance. Wait until the odometry stream
                # has crossed the image source timestamp, then choose the
                # actual nearest sample on both sides.
                if self.odom[-1][0] < stamp:
                    break
                odom_stamp, odom_pose = min(
                    self.odom, key=lambda sample: abs(sample[0] - stamp))
                odom_skew_ms = abs(odom_stamp - stamp) / 1e6
                if odom_skew_ms > args.max_odom_skew_ms:
                    if self.odom[-1][0] <= stamp + int(args.max_odom_skew_ms * 1e6):
                        break
                    self.pending_poses.popleft()
                    self.rejected_odom_skew += 1
                    continue
                self.pending_poses.popleft()
                self.append_pair(stamp, host_receive_ns, pose, odom_stamp,
                                 odom_pose, odom_skew_ms)

        def append_pair(self, stamp, host_receive_ns, pose, odom_stamp,
                        odom_pose, odom_skew_ms):
            p, q = pose.position, pose.orientation
            oq = odom_pose.orientation
            self.rows.append({
                "sample_id": f"{args.setup_id}_{stamp}",
                "setup_id": args.setup_id,
                "head_posture_id": args.head_posture_id,
                "base_box_yaw_method": args.base_box_yaw_method,
                "source_time_ns": stamp,
                "host_receive_time_ns": host_receive_ns,
                "camera_frame": "camera_color_optical_frame",
                "survey_uncertainty_mm": args.survey_uncertainty_mm,
                "odom_source_time_ns": odom_stamp,
                "odom_skew_ms": odom_skew_ms,
                "odom_minus_pose_ms": (odom_stamp - stamp) / 1e6,
                "odom_z_m": odom_pose.position.z,
                "odom_x_m": odom_pose.position.x,
                "odom_y_m": odom_pose.position.y,
                "odom_qx": oq.x, "odom_qy": oq.y, "odom_qz": oq.z, "odom_qw": oq.w,
                "base_box_x_m": args.base_box_x_m,
                "base_box_y_m": args.base_box_y_m,
                "base_box_z_m": args.base_box_z_m,
                "base_box_qx": base_q[0], "base_box_qy": base_q[1],
                "base_box_qz": base_q[2], "base_box_qw": base_q[3],
                "camera_box_x_m": p.x, "camera_box_y_m": p.y, "camera_box_z_m": p.z,
                "camera_box_qx": q.x, "camera_box_qy": q.y,
                "camera_box_qz": q.z, "camera_box_qw": q.w,
            })

    rclpy.init()
    node = Recorder()
    try:
        end = time.monotonic() + args.duration_s
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=min(0.1, end - time.monotonic()))
    finally:
        node.rejected_odom_skew += len(node.pending_poses)
        rclpy.shutdown()
    with args.output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(node.rows)
    print(json.dumps({"output": str(args.output), "pose_samples": len(node.rows),
                      "rejected_frames": node.rejected_frames,
                      "rejected_odom_skew": node.rejected_odom_skew,
                      "max_odom_skew_ms": args.max_odom_skew_ms,
                      "robot_commands": 0}, indent=2))


def revise_survey(args: argparse.Namespace) -> None:
    """Version physical survey metadata without touching camera/odom evidence."""
    if args.output.exists() or args.output.with_suffix(".audit.json").exists():
        raise ValueError("revised CSV or audit file already exists")
    with args.input.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fieldnames = reader.fieldnames or []
        if set(LEGACY_FIELDS) - set(fieldnames):
            raise ValueError("input lacks required calibration columns")
        rows = list(reader)
    if not rows or {row["setup_id"] for row in rows} != {args.setup_id}:
        raise ValueError("input must contain only the requested setup")
    fields = ("base_box_x_m", "base_box_y_m", "base_box_z_m")
    old = {field: sorted({float(row[field]) for row in rows}) for field in fields}
    if any(len(values) != 1 for values in old.values()):
        raise ValueError("input survey values are not constant within setup")
    new = dict(zip(fields, (args.base_box_x_m, args.base_box_y_m,
                            args.base_box_z_m)))
    if not all(math.isfinite(value) for value in new.values()):
        raise ValueError("revised survey values must be finite")
    for row in rows:
        for field, value in new.items():
            row[field] = str(value)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    audit = {"setup_id": args.setup_id, "source_csv": str(args.input),
             "revised_csv": str(args.output), "row_count": len(rows),
             "old_survey": {key: values[0] for key, values in old.items()},
             "new_survey": new, "reason": args.reason,
             "camera_pose_and_timestamps_unchanged": True,
             "robot_commands": 0}
    args.output.with_suffix(".audit.json").write_text(
        json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


def fit(args: argparse.Namespace) -> None:
    rows = read_pairs(args.input)
    setup_ids = {row["setup_id"] for row in rows}
    if args.holdout_setup not in setup_ids:
        raise ValueError("holdout setup is absent from inputs")
    training = [row for row in rows if row["setup_id"] != args.holdout_setup]
    holdout = [row for row in rows if row["setup_id"] == args.holdout_setup]
    if not training:
        raise ValueError("no training setup remains after holdout")
    if len(set(row["setup_id"] for row in training)) < 2:
        raise ValueError("fit requires at least two distinct training setups plus holdout")
    posture_ids = {row["head_posture_id"] for row in rows}
    if len(posture_ids) != 1:
        raise ValueError("head posture differs across captures")

    # Frames within one stationary placement are highly correlated. Collapse
    # each physical setup first so an extra camera frame cannot dominate the
    # camera mount estimate or turn a two-setup median into one setup's value.
    estimate, training_setup_transforms = fit_setup_weighted(training)
    setup_candidates = list(training_setup_transforms.values())
    setup_translation_spread_mm = max(
        float(1000 * np.linalg.norm(a[:3, 3] - b[:3, 3]))
        for a in setup_candidates for b in setup_candidates)
    setup_rotation_spread_deg = max(
        rotation_error_deg(a[:3, :3], b[:3, :3])
        for a in setup_candidates for b in setup_candidates)
    residual_rows = []
    for row in rows:
        predicted = estimate @ row["camera_box_T"]
        residual_rows.append({
            "sample_id": row["sample_id"], "setup_id": row["setup_id"],
            "split": "holdout" if row["setup_id"] == args.holdout_setup else "train",
            "translation_error_mm": float(1000 * np.linalg.norm(
                predicted[:3, 3] - row["base_box_T"][:3, 3])),
            "rotation_error_deg": rotation_error_deg(
                predicted[:3, :3], row["base_box_T"][:3, :3]),
        })
    held = [row for row in residual_rows if row["split"] == "holdout"]
    summary = {
        "status": "candidate_unvalidated",
        "interpretation": "Fixed base-to-camera transform for one head/body posture; physical survey and palm frames still require independent validation.",
        "head_posture_id": next(iter(posture_ids)),
        "training_setup_ids": sorted(setup_ids - {args.holdout_setup}),
        "holdout_setup_id": args.holdout_setup,
        "training_samples": len(training), "holdout_samples": len(holdout),
        "training_physical_setups": len(training_setup_transforms),
        "training_setup_candidate_translation_spread_mm": setup_translation_spread_mm,
        "training_setup_candidate_rotation_spread_deg": setup_rotation_spread_deg,
        "fit_weighting": "equal_weight_per_physical_setup_after_within_setup_collapse",
        "base_T_camera_color_optical_frame": estimate.tolist(),
        "holdout_translation_error_mm": quantiles([r["translation_error_mm"] for r in held]),
        "holdout_rotation_error_deg": quantiles([r["rotation_error_deg"] for r in held]),
        "declared_survey_uncertainty_mm": sorted({r["survey_uncertainty_mm"] for r in rows}),
        "base_box_yaw_methods": sorted({r["base_box_yaw_method"] for r in rows}),
        "rotation_reference_independently_surveyed": all(
            r["base_box_yaw_method"] == "surveyed_angle" for r in rows),
        "maximum_pose_odom_source_skew_ms": max(r["odom_skew_ms"] for r in rows),
        "body_height_range_m": [min(r["odom_z_m"] for r in rows),
                                max(r["odom_z_m"] for r in rows)],
        "maximum_body_orientation_change_deg": max(rotation_error_deg(
            rows[0]["odom_rotation"], r["odom_rotation"]) for r in rows),
        "input_files": [str(path) for path in args.input],
        "robot_commands": 0,
    }
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise ValueError(f"output directory is not empty: {args.output_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "candidate_extrinsic.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (args.output_dir / "residuals.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(residual_rows[0]))
        writer.writeheader()
        writer.writerows(residual_rows)
    print(json.dumps(summary, indent=2))


def fit_points(args: argparse.Namespace) -> None:
    """Position-constrained alternative with a true setup-level holdout."""
    rows = read_pairs(args.input)
    setup_ids = {row["setup_id"] for row in rows}
    if args.holdout_setup not in setup_ids:
        raise ValueError("holdout setup is absent from inputs")
    training = [row for row in rows if row["setup_id"] != args.holdout_setup]
    holdout = [row for row in rows if row["setup_id"] == args.holdout_setup]
    if len({row["setup_id"] for row in training}) < 2:
        raise ValueError("point fit requires two training placements plus holdout")
    posture_ids = {row["head_posture_id"] for row in rows}
    if len(posture_ids) != 1:
        raise ValueError("head/body posture differs across captures")
    estimate, setup_translations = fit_points_setup_weighted(training)
    spread_mm = max(float(1000 * np.linalg.norm(a - b))
                    for a in setup_translations.values()
                    for b in setup_translations.values())
    residual_rows = []
    for row in rows:
        predicted = estimate @ row["camera_box_T"]
        residual_rows.append({
            "sample_id": row["sample_id"], "setup_id": row["setup_id"],
            "split": "holdout" if row["setup_id"] == args.holdout_setup else "train",
            "translation_error_mm": float(1000 * np.linalg.norm(
                predicted[:3, 3] - row["base_box_T"][:3, 3])),
            "rotation_error_deg": rotation_error_deg(
                predicted[:3, :3], row["base_box_T"][:3, :3]),
        })
    held = [row for row in residual_rows if row["split"] == "holdout"]
    summary = {
        "status": "candidate_unvalidated",
        "method": "setup_weighted_surveyed_centers_with_tag_orientation_prior",
        "interpretation": "Translation uses independently surveyed box centers; camera rotation still depends on visually assigned box yaw and tag PnP. Not a deployed TF or physical approach result.",
        "head_posture_id": next(iter(posture_ids)),
        "training_setup_ids": sorted(setup_ids - {args.holdout_setup}),
        "holdout_setup_id": args.holdout_setup,
        "training_samples": len(training), "holdout_samples": len(holdout),
        "training_physical_setups": len(setup_translations),
        "training_setup_translation_spread_mm": spread_mm,
        "base_T_camera_color_optical_frame": estimate.tolist(),
        "holdout_translation_error_mm": quantiles(
            [row["translation_error_mm"] for row in held]),
        "holdout_rotation_error_deg": quantiles(
            [row["rotation_error_deg"] for row in held]),
        "declared_survey_uncertainty_mm": sorted(
            {row["survey_uncertainty_mm"] for row in rows}),
        "base_box_yaw_methods": sorted({row["base_box_yaw_method"] for row in rows}),
        "rotation_reference_independently_surveyed": all(
            row["base_box_yaw_method"] == "surveyed_angle" for row in rows),
        "maximum_pose_odom_source_skew_ms": max(row["odom_skew_ms"] for row in rows),
        "input_files": [str(path) for path in args.input],
        "robot_commands": 0,
    }
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise ValueError(f"output directory is not empty: {args.output_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "candidate_extrinsic.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (args.output_dir / "residuals.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(residual_rows[0]))
        writer.writeheader()
        writer.writerows(residual_rows)
    print(json.dumps(summary, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    capture_parser = sub.add_parser("capture", help="subscribe to AprilTag box pose for one surveyed setup")
    capture_parser.add_argument("--topic", default="/experiment/reference/box_pose")
    capture_parser.add_argument("--output", type=Path, required=True)
    capture_parser.add_argument("--setup-id", required=True)
    capture_parser.add_argument("--head-posture-id", required=True)
    capture_parser.add_argument("--base-box-x-m", type=float, required=True)
    capture_parser.add_argument("--base-box-y-m", type=float, required=True)
    capture_parser.add_argument("--base-box-z-m", type=float, required=True)
    capture_parser.add_argument("--base-box-yaw-rad", type=float, required=True)
    capture_parser.add_argument("--base-box-yaw-method", choices=[
        "surveyed_angle", "visual_face_alignment"], required=True)
    capture_parser.add_argument("--survey-uncertainty-mm", type=float, required=True)
    capture_parser.add_argument("--duration-s", type=float, default=10.0)
    capture_parser.add_argument("--max-odom-skew-ms", type=float, default=50.0)
    capture_parser.set_defaults(func=capture)

    revise_parser = sub.add_parser(
        "revise-survey", help="write a versioned CSV with corrected physical survey metadata")
    revise_parser.add_argument("--input", type=Path, required=True)
    revise_parser.add_argument("--output", type=Path, required=True)
    revise_parser.add_argument("--setup-id", required=True)
    revise_parser.add_argument("--base-box-x-m", type=float, required=True)
    revise_parser.add_argument("--base-box-y-m", type=float, required=True)
    revise_parser.add_argument("--base-box-z-m", type=float, required=True)
    revise_parser.add_argument("--reason", required=True)
    revise_parser.set_defaults(func=revise_survey)

    fit_parser = sub.add_parser("fit", help="fit one fixed-posture candidate with setup-level holdout")
    fit_parser.add_argument("--input", type=Path, nargs="+", required=True)
    fit_parser.add_argument("--holdout-setup", required=True)
    fit_parser.add_argument("--output-dir", type=Path, required=True)
    fit_parser.set_defaults(func=fit)

    point_parser = sub.add_parser(
        "fit-points", help="fit position from surveyed centers; hold out one physical setup")
    point_parser.add_argument("--input", type=Path, nargs="+", required=True)
    point_parser.add_argument("--holdout-setup", required=True)
    point_parser.add_argument("--output-dir", type=Path, required=True)
    point_parser.set_defaults(func=fit_points)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
