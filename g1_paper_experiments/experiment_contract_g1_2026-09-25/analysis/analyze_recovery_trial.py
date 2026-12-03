#!/usr/bin/env python3
"""Analyze a phase-marked FoundationPose loss/reacquisition ROS bag."""

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import rosbag2_py
from rclpy.serialization import deserialize_message
from std_msgs.msg import String


def stats(values):
    data = np.asarray(values, dtype=float)
    if not len(data):
        return None
    return {
        "count": int(len(data)), "mean": float(np.mean(data)),
        "median": float(np.median(data)), "p95": float(np.percentile(data, 95)),
        "min": float(np.min(data)), "max": float(np.max(data)),
    }


def angle_deg(rotation):
    value = float(np.clip((np.trace(rotation) - 1.0) / 2.0, -1.0, 1.0))
    return math.degrees(math.acos(value))


def symmetries():
    result = []
    for diagonal in ([1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]):
        transform = np.eye(4)
        transform[:3, :3] = np.diag(diagonal)
        result.append(transform)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    parser.add_argument("--max-pair-gap-ms", type=float, default=150.0)
    args = parser.parse_args()

    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(args.bag), storage_id="sqlite3"),
        rosbag2_py.ConverterOptions("", ""),
    )
    events = defaultdict(list)
    poses, references, statuses = [], [], []
    bag_start = bag_end = None
    while reader.has_next():
        topic, serialized, timestamp_ns = reader.read_next()
        timestamp = timestamp_ns * 1e-9
        bag_start = timestamp if bag_start is None else bag_start
        bag_end = timestamp
        if topic not in (
            "/experiment/phase_event", "/foundationpose/pose",
            "/foundationpose/status", "/experiment/reference/status",
        ):
            continue
        payload = json.loads(deserialize_message(serialized, String).data)
        if topic == "/experiment/phase_event":
            events[str(payload.get("phase"))].append(timestamp)
        elif topic == "/foundationpose/pose":
            if payload.get("valid"):
                poses.append((timestamp, np.asarray(payload["matrix"], dtype=float), payload))
        elif topic == "/foundationpose/status":
            statuses.append((timestamp, payload))
        elif topic == "/experiment/reference/status":
            references.append((timestamp, payload))

    required = ("strong_occlusion", "recovery_unoccluded")
    if any(not events[name] for name in required):
        raise SystemExit(f"missing required phase event(s): {required}")
    strong_start = min(events["strong_occlusion"])
    recovery_start = min(events["recovery_unoccluded"])

    def phase(timestamp):
        if timestamp < strong_start:
            return "baseline"
        if timestamp < recovery_start:
            return "strong_occlusion"
        return "recovery"

    valid_references = [
        (timestamp, np.asarray(payload["camera_T_box"], dtype=float), payload)
        for timestamp, payload in references
        if payload.get("valid")
    ]
    if not valid_references:
        raise SystemExit("no valid AprilTag reference poses")
    reference_times = np.asarray([row[0] for row in valid_references])
    sample_rows = []
    for pose_time, pose, payload in poses:
        index = int(np.argmin(np.abs(reference_times - pose_time)))
        reference_time, reference, reference_payload = valid_references[index]
        gap_ms = abs(reference_time - pose_time) * 1000.0
        if gap_ms > args.max_pair_gap_ms:
            continue
        delta_mm = (pose[:3, 3] - reference[:3, 3]) * 1000.0
        rotation_error = min(
            angle_deg((np.linalg.inv(reference) @ pose @ symmetry)[:3, :3])
            for symmetry in symmetries()
        )
        diagnostic = payload.get("diagnostic", {})
        sample_rows.append({
            "phase": phase(pose_time), "foundationpose_record_time_s": pose_time,
            "reference_record_time_s": reference_time, "pair_gap_ms": gap_ms,
            "translation_error_mm": float(np.linalg.norm(delta_mm)),
            "translation_error_x_mm": float(delta_mm[0]),
            "translation_error_y_mm": float(delta_mm[1]),
            "translation_error_z_mm": float(delta_mm[2]),
            "rotation_error_box_symmetry_deg": rotation_error,
            "yolo_confidence": diagnostic.get("yolo_confidence"),
            "yolo_cad_iou": diagnostic.get("yolo_cad_iou"),
            "projected_visible_fraction": diagnostic.get("projected_visible_fraction"),
            "projected_depth_coverage": diagnostic.get("projected_depth_coverage"),
        })

    sample_path = args.bag / "phase_pose_samples.csv"
    with sample_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sample_rows[0]))
        writer.writeheader()
        writer.writerows(sample_rows)

    phase_summaries = {}
    for name in ("baseline", "strong_occlusion", "recovery"):
        phase_samples = [row for row in sample_rows if row["phase"] == name]
        phase_statuses = [payload for timestamp, payload in statuses if phase(timestamp) == name]
        phase_references = [payload for timestamp, payload in references if phase(timestamp) == name]

        def sample_values(key):
            return [row[key] for row in phase_samples if isinstance(row.get(key), (int, float))]

        phase_summaries[name] = {
            "paired_pose_count": len(phase_samples),
            "translation_error_mm": stats(sample_values("translation_error_mm")),
            "rotation_error_box_symmetry_deg": stats(
                sample_values("rotation_error_box_symmetry_deg")
            ),
            "pair_gap_ms": stats(sample_values("pair_gap_ms")),
            "pose_health": {
                key: stats(sample_values(key)) for key in (
                    "yolo_confidence", "yolo_cad_iou",
                    "projected_visible_fraction", "projected_depth_coverage",
                )
            },
            "status_count": len(phase_statuses),
            "pose_valid_counts": dict(Counter(str(x.get("pose_valid")) for x in phase_statuses)),
            "tracking_state_counts": dict(
                Counter(str(x.get("tracking_state")) for x in phase_statuses)
            ),
            "reference_reason_counts": dict(
                Counter(str(x.get("reason")) for x in phase_references)
            ),
        }

    valid_duration = invalid_duration = 0.0
    transitions = []
    for index, (timestamp, payload) in enumerate(statuses):
        next_time = statuses[index + 1][0] if index + 1 < len(statuses) else bag_end
        duration = max(0.0, next_time - timestamp)
        if payload.get("pose_valid"):
            valid_duration += duration
        else:
            invalid_duration += duration
        if index == 0 or bool(payload.get("pose_valid")) != bool(statuses[index - 1][1].get("pose_valid")):
            transitions.append({
                "time_from_bag_start_s": timestamp - bag_start,
                "pose_valid": bool(payload.get("pose_valid")),
                "tracking_state": payload.get("tracking_state"),
                "state_reason": payload.get("state_reason"),
            })

    stable_recovery_time = None
    for index, (timestamp, payload) in enumerate(statuses):
        if (
            timestamp >= recovery_start and payload.get("pose_valid")
            and all(later.get("pose_valid") for _, later in statuses[index:])
        ):
            stable_recovery_time = timestamp
            break

    summary = {
        "bag": str(args.bag.resolve()),
        "duration_s": bag_end - bag_start,
        "phase_markers": {
            name: {
                "message_count": len(times),
                "first_time_from_bag_start_s": min(times) - bag_start,
                "last_time_from_bag_start_s": max(times) - bag_start,
            }
            for name, times in events.items()
        },
        "phases": phase_summaries,
        "tracking": {
            "valid_duration_s": valid_duration,
            "invalid_duration_s": invalid_duration,
            "validity_transitions": transitions,
            "reported_stable_pose_valid_latency_after_recovery_marker_s": (
                stable_recovery_time - recovery_start if stable_recovery_time else None
            ),
        },
        "interpretation": (
            "A reported transition back to pose_valid/tracking is not evidence of physical "
            "recovery; compare the recovery-phase pose with the fiducial reference."
        ),
        "limitations": [
            "Human occluder motion and DDS phase markers are not hardware-synchronized.",
            "AprilTag and FoundationPose share the D435i and are not independent-sensor ground truth.",
            "Some reference frames are unavailable while the tag is transiently occluded.",
        ],
    }
    (args.bag / "phase_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
