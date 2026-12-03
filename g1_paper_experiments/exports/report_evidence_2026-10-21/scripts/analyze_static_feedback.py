#!/usr/bin/env python3
"""Summarize no-motion feedback captures; temporal pose deltas are not accuracy."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def stats(values):
    vals = np.asarray([float(value) for value in values if value not in (None, "")], dtype=float)
    if not len(vals):
        return {"n": 0, "mean": None, "median": None, "p95": None, "min": None, "max": None}
    return {
        "n": int(vals.size), "mean": float(np.mean(vals)), "median": float(np.median(vals)),
        "p95": float(np.percentile(vals, 95)), "min": float(np.min(vals)), "max": float(np.max(vals)),
    }


def angle_deg(rotation):
    cosine = float(np.clip((np.trace(rotation) - 1.0) / 2.0, -1.0, 1.0))
    return math.degrees(math.acos(cosine))


def symmetry_rotation_delta_deg(first, second):
    relative = first[:3, :3].T @ second[:3, :3]
    return min(angle_deg(relative @ np.diag(diagonal)) for diagonal in (
        [1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_dir", type=Path)
    args = parser.parse_args()
    folder = args.capture_dir

    summary = json.loads((folder / "capture_summary.json").read_text(encoding="utf-8"))
    cmds = read_csv(folder / "cmd_vel_safe.csv")
    safety = read_csv(folder / "safety_status.csv")
    odom = read_csv(folder / "dog_odom.csv")
    lowstate_imu = read_csv(folder / "lowstate_imu.csv")
    motors = read_csv(folder / "lowstate_motors.csv")
    secondary_imu = read_csv(folder / "secondary_imu.csv")
    dex = read_csv(folder / "dex3_motors.csv")
    fp_status_rows = read_csv(folder / "foundationpose_status.csv")
    fp_pose_rows = read_csv(folder / "foundationpose_pose.csv")
    fp_status = [json.loads(row["payload_json"]) for row in fp_status_rows]
    valid_poses = []
    for row in fp_pose_rows:
        payload = json.loads(row["payload_json"])
        matrix = np.asarray(payload.get("matrix", []), dtype=float)
        source = row.get("source_frame_time_ns", "")
        if row.get("valid", "").lower() == "true" and matrix.shape == (4, 4) and source:
            valid_poses.append((int(source), int(row["host_receive_time_ns"]), payload, matrix))
    valid_poses.sort(key=lambda item: item[0])

    delta_rows = []
    for previous, current in zip(valid_poses, valid_poses[1:]):
        source0, host0, payload0, matrix0 = previous
        source1, host1, payload1, matrix1 = current
        diag0 = payload0.get("diagnostic", {})
        diag1 = payload1.get("diagnostic", {})
        raw_rotation = angle_deg(matrix0[:3, :3].T @ matrix1[:3, :3])
        symmetry_rotation = symmetry_rotation_delta_deg(matrix0, matrix1)
        delta_rows.append({
            "source0_ns": source0, "source1_ns": source1,
            "host_receive0_ns": host0, "host_receive1_ns": host1,
            "source_interval_ms": (source1 - source0) / 1e6,
            "translation_delta_mm": float(np.linalg.norm(matrix1[:3, 3] - matrix0[:3, 3]) * 1000.0),
            "rotation_delta_raw_deg": raw_rotation,
            "rotation_delta_box_D2_symmetry_deg": symmetry_rotation,
            "source_to_host_receive0_ms": (host0 - source0) / 1e6,
            "source_to_host_receive1_ms": (host1 - source1) / 1e6,
            "reported_mask_cad_iou0": diag0.get("yolo_cad_iou"),
            "reported_mask_cad_iou1": diag1.get("yolo_cad_iou"),
            "reported_depth_coverage0": diag0.get("projected_depth_coverage"),
            "reported_depth_coverage1": diag1.get("projected_depth_coverage"),
        })

    delta_path = folder / "pose_temporal_deltas.csv"
    if delta_path.exists():
        parser.error(f"output already exists: {delta_path}")
    columns = list(delta_rows[0]) if delta_rows else [
        "source0_ns", "source1_ns", "host_receive0_ns", "host_receive1_ns", "source_interval_ms",
        "translation_delta_mm", "rotation_delta_raw_deg", "rotation_delta_box_D2_symmetry_deg",
        "source_to_host_receive0_ms", "source_to_host_receive1_ms", "reported_mask_cad_iou0",
        "reported_mask_cad_iou1", "reported_depth_coverage0", "reported_depth_coverage1",
    ]
    with delta_path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(delta_rows)

    cmd_magnitudes = [max(abs(float(row[key])) for key in ("vx_m_s", "vy_m_s", "wz_rad_s")) for row in cmds]
    diag = [pose.get("diagnostic", {}) for _, _, pose, _ in valid_poses]
    status_state_counts = Counter(str(row.get("session_state")) for row in fp_status)
    status_valid_counts = Counter(str(row.get("pose_valid")) for row in fp_status)
    safety_ready_counts = Counter(str(row.get("ready")) for row in safety)
    safety_reason_counts = Counter(row.get("reason", "") for row in safety)

    limitations = [
        "Consecutive-frame pose deltas quantify temporal stability only, not pose accuracy or calibrated uncertainty.",
        "Frames are correlated observations from one object placement and one camera; they are not independent trials.",
        "Host receive timestamps and camera source timestamps require clock-consistency verification before precise latency claims.",
        "No motion command was published; a zero /cmd_vel_safe topic does not independently prove zero physical motion.",
    ]
    if len(lowstate_imu) <= 1 or len(secondary_imu) <= 1 or len(odom) <= 1:
        limitations.append("There are too few lowstate/IMU/odometry samples for temporal body/joint-motion claims.")
    if not valid_poses:
        limitations.append("No valid FoundationPose message was captured; this segment was not a tracking trial.")

    result = {
        "capture": summary,
        "counts": {
            "lowstate_imu_samples": len(lowstate_imu), "lowstate_motor_joint_rows": len(motors),
            "secondary_imu_samples": len(secondary_imu), "dex3_motor_rows": len(dex),
            "dog_odom_samples": len(odom), "cmd_vel_samples": len(cmds),
            "safety_status_samples": len(safety), "foundationpose_status_samples": len(fp_status),
            "foundationpose_valid_pose_samples": len(valid_poses),
            "adjacent_pose_pairs": len(delta_rows),
        },
        "cmd_vel_safe": {
            "nonzero_samples": sum(value > 1e-9 for value in cmd_magnitudes),
            "max_abs_component": float(max(cmd_magnitudes)) if cmd_magnitudes else None,
        },
        "safety": {"ready_counts": dict(safety_ready_counts), "reason_counts": dict(safety_reason_counts)},
        "foundationpose": {
            "session_state_counts": dict(status_state_counts),
            "pose_valid_status_counts": dict(status_valid_counts),
            "source_to_host_receive_ms": stats(row["source_to_host_receive1_ms"] for row in delta_rows),
            "adjacent_translation_delta_mm": stats(row["translation_delta_mm"] for row in delta_rows),
            "adjacent_rotation_delta_raw_deg": stats(row["rotation_delta_raw_deg"] for row in delta_rows),
            "adjacent_rotation_delta_box_D2_symmetry_deg": stats(row["rotation_delta_box_D2_symmetry_deg"] for row in delta_rows),
            "mask_cad_iou": stats(item.get("yolo_cad_iou") for item in diag),
            "depth_coverage": stats(item.get("projected_depth_coverage") for item in diag),
            "visible_fraction": stats(item.get("projected_visible_fraction") for item in diag),
            "pipeline_fps": stats(item.get("pipeline_fps") for item in diag),
            "cycle_compute_ms": stats(item.get("cycle_compute_ms") for item in diag),
        },
        "limitations": limitations,
    }
    output = folder / "analysis_summary.json"
    if output.exists():
        parser.error(f"output already exists: {output}")
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
