#!/usr/bin/env python3
"""Compare FoundationPose with the same-camera AprilTag box reference in a ROS bag."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import rosbag2_py
from rclpy.serialization import deserialize_message
from std_msgs.msg import String


FP_TOPIC = "/foundationpose/pose"
REF_TOPIC = "/experiment/reference/status"


def stats(values, scale=1.0):
    data = np.asarray(values, dtype=float) * scale
    if not len(data):
        return None
    return {
        "count": int(len(data)),
        "mean": float(np.mean(data)),
        "median": float(np.median(data)),
        "p95": float(np.percentile(data, 95)),
        "min": float(np.min(data)),
        "max": float(np.max(data)),
    }


def rotation_angle_deg(rotation):
    value = float(np.clip((np.trace(rotation) - 1.0) / 2.0, -1.0, 1.0))
    return math.degrees(math.acos(value))


def box_symmetries():
    # Proper 180-degree rotations of a cuboid with three distinct dimensions.
    result = []
    for diagonal in ([1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]):
        transform = np.eye(4)
        transform[:3, :3] = np.diag(diagonal)
        result.append(transform)
    return result


def read_bag(uri):
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(uri), storage_id="sqlite3"),
        rosbag2_py.ConverterOptions("", ""),
    )
    foundationpose = []
    reference = []
    reference_reasons = Counter()
    while reader.has_next():
        topic, serialized, record_time_ns = reader.read_next()
        if topic not in (FP_TOPIC, REF_TOPIC):
            continue
        payload = json.loads(deserialize_message(serialized, String).data)
        if topic == FP_TOPIC:
            if payload.get("valid") and np.asarray(payload.get("matrix", [])).shape == (4, 4):
                foundationpose.append(
                    (record_time_ns * 1e-9, np.asarray(payload["matrix"], dtype=float), payload)
                )
        else:
            reference_reasons[str(payload.get("reason", "UNKNOWN"))] += 1
            if payload.get("valid") and np.asarray(payload.get("camera_T_box", [])).shape == (4, 4):
                reference.append(
                    (record_time_ns * 1e-9, np.asarray(payload["camera_T_box"], dtype=float), payload)
                )
    return foundationpose, reference, reference_reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    parser.add_argument("--max-pair-gap-ms", type=float, default=150.0)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--samples", type=Path)
    args = parser.parse_args()

    summary_path = args.summary or args.bag / "analysis_summary.json"
    samples_path = args.samples or args.bag / "paired_pose_samples.csv"
    fp, ref, reference_reasons = read_bag(args.bag)
    if not fp or not ref:
        raise SystemExit(f"need valid messages on both topics; got FoundationPose={len(fp)}, reference={len(ref)}")

    ref_times = np.asarray([item[0] for item in ref])
    symmetries = box_symmetries()
    rows = []
    for fp_time, fp_pose, fp_payload in fp:
        ref_index = int(np.argmin(np.abs(ref_times - fp_time)))
        ref_time, ref_pose, ref_payload = ref[ref_index]
        pair_gap_ms = abs(fp_time - ref_time) * 1000.0
        if pair_gap_ms > args.max_pair_gap_ms:
            continue
        relative = np.linalg.inv(ref_pose) @ fp_pose
        delta_xyz_mm = (fp_pose[:3, 3] - ref_pose[:3, 3]) * 1000.0
        raw_rotation = rotation_angle_deg(relative[:3, :3])
        symmetry_rotation = min(
            rotation_angle_deg((np.linalg.inv(ref_pose) @ fp_pose @ symmetry)[:3, :3])
            for symmetry in symmetries
        )
        diagnostic = fp_payload.get("diagnostic", {})
        rows.append({
            "foundationpose_record_time_s": fp_time,
            "reference_record_time_s": ref_time,
            "pair_gap_ms": pair_gap_ms,
            "translation_error_mm": float(np.linalg.norm(delta_xyz_mm)),
            "translation_error_x_mm": float(delta_xyz_mm[0]),
            "translation_error_y_mm": float(delta_xyz_mm[1]),
            "translation_error_z_mm": float(delta_xyz_mm[2]),
            "rotation_error_raw_deg": raw_rotation,
            "rotation_error_box_symmetry_deg": symmetry_rotation,
            "reference_reprojection_error_px": ref_payload.get("reprojection_error_px"),
            "reference_minimum_tag_edge_px": ref_payload.get("minimum_tag_edge_px"),
            "yolo_confidence": diagnostic.get("yolo_confidence"),
            "yolo_cad_iou": diagnostic.get("yolo_cad_iou"),
            "projected_visible_fraction": diagnostic.get("projected_visible_fraction"),
            "projected_depth_coverage": diagnostic.get("projected_depth_coverage"),
            "translation_speed_mps": diagnostic.get("translation_speed_mps"),
            "rotation_speed_degps": diagnostic.get("rotation_speed_degps"),
            "cycle_compute_ms": diagnostic.get("cycle_compute_ms"),
            "pipeline_fps": diagnostic.get("pipeline_fps"),
        })

    if not rows:
        raise SystemExit("no pairs satisfied --max-pair-gap-ms")

    samples_path.parent.mkdir(parents=True, exist_ok=True)
    with samples_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def values(name):
        return [row[name] for row in rows if isinstance(row.get(name), (int, float))]

    fp_xyz = np.asarray([pose[:3, 3] for _, pose, _ in fp])
    ref_xyz = np.asarray([pose[:3, 3] for _, pose, _ in ref])
    summary = {
        "bag": str(args.bag.resolve()),
        "reference_scope": (
            "same-camera algorithmically independent AprilTag reference; "
            "not independent-sensor ground truth"
        ),
        "pairing": {
            "method": "nearest rosbag record timestamp",
            "maximum_allowed_gap_ms": args.max_pair_gap_ms,
            "foundationpose_valid_messages": len(fp),
            "reference_valid_messages": len(ref),
            "paired_samples": len(rows),
            "pair_gap_ms": stats(values("pair_gap_ms")),
        },
        "reference_status_reasons": dict(reference_reasons),
        "pose_error": {
            "translation_mm": stats(values("translation_error_mm")),
            "translation_x_mm": stats(values("translation_error_x_mm")),
            "translation_y_mm": stats(values("translation_error_y_mm")),
            "translation_z_mm": stats(values("translation_error_z_mm")),
            "rotation_raw_deg": stats(values("rotation_error_raw_deg")),
            "rotation_box_symmetry_deg": stats(values("rotation_error_box_symmetry_deg")),
        },
        "static_repeatability": {
            "foundationpose_translation_std_xyz_mm": (np.std(fp_xyz, axis=0) * 1000.0).tolist(),
            "reference_translation_std_xyz_mm": (np.std(ref_xyz, axis=0) * 1000.0).tolist(),
        },
        "health": {
            name: stats(values(name))
            for name in (
                "yolo_confidence", "yolo_cad_iou", "projected_visible_fraction",
                "projected_depth_coverage", "translation_speed_mps",
                "rotation_speed_degps", "cycle_compute_ms", "pipeline_fps",
                "reference_reprojection_error_px", "reference_minimum_tag_edge_px",
            )
        },
        "limitations": [
            "This single static trial is a pipeline validation, not a statistical result.",
            "Pairing uses DDS/rosbag receive times because FoundationPose does not publish the RGB source timestamp.",
            "Palm-target error is not computed until the final grasp-target transforms are locked.",
        ],
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
