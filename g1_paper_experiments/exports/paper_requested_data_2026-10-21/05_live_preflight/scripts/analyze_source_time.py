#!/usr/bin/env python3
"""Reanalyse G1 pilot bags using the RGB image source timestamp."""

import argparse
import csv
import json
import math
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import rosbag2_py
from rclpy.serialization import deserialize_message
from std_msgs.msg import String


FP_POSE = "/foundationpose/pose"
FP_STATUS = "/foundationpose/status"
REFERENCE = "/experiment/reference/status"
PHASE = "/experiment/phase_event"


def load_bag(path):
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(path), storage_id="sqlite3"),
        rosbag2_py.ConverterOptions("", ""),
    )
    poses, references, statuses, events = [], [], [], defaultdict(list)
    while reader.has_next():
        topic, serialized, record_ns = reader.read_next()
        if topic not in (FP_POSE, FP_STATUS, REFERENCE, PHASE):
            continue
        payload = json.loads(deserialize_message(serialized, String).data)
        if topic == FP_POSE:
            if payload.get("valid") and np.asarray(payload.get("matrix", [])).shape == (4, 4):
                poses.append((record_ns, payload))
        elif topic == FP_STATUS:
            statuses.append((record_ns, payload))
        elif topic == REFERENCE:
            references.append((record_ns, payload))
        else:
            events[str(payload.get("phase"))].append(record_ns)
    return poses, references, statuses, events


def angle_deg(rotation):
    trace = float(np.clip((np.trace(rotation) - 1.0) / 2.0, -1.0, 1.0))
    return math.degrees(math.acos(trace))


def rotation_errors(reference, estimate):
    relative = reference[:3, :3].T @ estimate[:3, :3]
    raw = angle_deg(relative)
    # D2 is the geometric symmetry of a box with three distinct edge lengths.
    sym = min(
        angle_deg(relative @ np.diag(diagonal))
        for diagonal in ([1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1])
    )
    return raw, sym


def stats(values):
    array = np.asarray(values, dtype=float)
    if not len(array):
        return None
    return {
        "n": int(len(array)),
        "mean": float(np.mean(array)),
        "median": float(np.median(array)),
        "p95": float(np.percentile(array, 95)),
        "min": float(np.min(array)),
        "max": float(np.max(array)),
    }


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def analyse_one(bag, output, max_skew_ms=33.0):
    poses, references, statuses, events = load_bag(bag)
    valid_references = [
        (record_ns, payload)
        for record_ns, payload in references
        if payload.get("valid") and isinstance(payload.get("source_timestamp_ns"), int)
        and np.asarray(payload.get("camera_T_box", [])).shape == (4, 4)
    ]
    by_source = defaultdict(list)
    for record_ns, payload in valid_references:
        by_source[payload["source_timestamp_ns"]].append((record_ns, payload))
    source_times = np.asarray(sorted(by_source), dtype=np.int64)
    status_times = [record_ns for record_ns, _ in statuses]

    event_starts = {name: min(times) for name, times in events.items() if times}

    def phase_at(record_ns):
        if "strong_occlusion" not in event_starts or "recovery_unoccluded" not in event_starts:
            return "static"
        if record_ns < event_starts["strong_occlusion"]:
            return "baseline"
        if record_ns < event_starts["recovery_unoccluded"]:
            return "strong_occlusion"
        return "recovery"

    trial_id = bag.parent.name if bag.name == "rosbag" else bag.name.replace("_2026-09-25", "")
    paired = []
    rejected = Counter()
    for fp_record_ns, fp in poses:
        diagnostic = fp.get("diagnostic", {})
        source_ns = diagnostic.get("rgb_source_frame_id")
        if not isinstance(source_ns, int):
            rejected["missing_source_timestamp"] += 1
            continue
        if not len(source_times):
            rejected["no_valid_reference"] += 1
            continue
        insertion = int(np.searchsorted(source_times, source_ns))
        candidates = [source_times[index] for index in (insertion - 1, insertion)
                      if 0 <= index < len(source_times)]
        nearest_ns = min(candidates, key=lambda value: abs(int(value) - source_ns))
        skew_ms = abs(int(nearest_ns) - source_ns) / 1e6
        if skew_ms > max_skew_ms:
            rejected["source_skew_over_limit"] += 1
            continue
        ref_record_ns, ref = min(
            by_source[int(nearest_ns)], key=lambda pair: abs(pair[0] - fp_record_ns)
        )
        estimate = np.asarray(fp["matrix"], dtype=float)
        reference = np.asarray(ref["camera_T_box"], dtype=float)
        delta_mm = (estimate[:3, 3] - reference[:3, 3]) * 1000.0
        raw_deg, symmetry_deg = rotation_errors(reference, estimate)
        status_index = bisect_right(status_times, fp_record_ns) - 1
        status_record_ns, status = statuses[status_index] if status_index >= 0 else (None, {})
        paired.append({
            "trial_id": trial_id,
            "phase": phase_at(source_ns),
            "phase_at_pose_record": phase_at(fp_record_ns),
            "fp_source_timestamp_ns": source_ns,
            "reference_source_timestamp_ns": int(nearest_ns),
            "source_skew_ms": skew_ms,
            "fp_record_timestamp_ns": fp_record_ns,
            "reference_record_timestamp_ns": ref_record_ns,
            "fp_record_minus_source_ms": (fp_record_ns - source_ns) / 1e6,
            "reference_record_minus_source_ms": (ref_record_ns - int(nearest_ns)) / 1e6,
            "record_pair_gap_ms": abs(fp_record_ns - ref_record_ns) / 1e6,
            "fp_pose_valid": bool(fp.get("valid")),
            "fp_diagnostic_pose_valid": diagnostic.get("pose_valid"),
            "last_status_pose_valid_at_pose_record": status.get("pose_valid"),
            "last_status_tracking_state_at_pose_record": status.get("tracking_state"),
            "last_status_age_at_pose_record_ms": (
                (fp_record_ns - status_record_ns) / 1e6 if status_record_ns is not None else None
            ),
            "translation_error_mm": float(np.linalg.norm(delta_mm)),
            "translation_error_x_mm": float(delta_mm[0]),
            "translation_error_y_mm": float(delta_mm[1]),
            "translation_error_z_mm": float(delta_mm[2]),
            "rotation_error_raw_deg": raw_deg,
            "rotation_error_box_symmetry_deg": symmetry_deg,
            "yolo_confidence": diagnostic.get("yolo_confidence"),
            "yolo_cad_iou": diagnostic.get("yolo_cad_iou"),
            "projected_visible_fraction": diagnostic.get("projected_visible_fraction"),
            "projected_depth_coverage": diagnostic.get("projected_depth_coverage"),
            "tracking_state": diagnostic.get("tracking_state"),
            "reference_reprojection_error_px": ref.get("reprojection_error_px"),
        })
    write_csv(output / "source_time_pairs.csv", paired, [
        "trial_id", "phase", "phase_at_pose_record", "fp_source_timestamp_ns", "reference_source_timestamp_ns",
        "source_skew_ms", "fp_record_timestamp_ns", "reference_record_timestamp_ns",
        "fp_record_minus_source_ms", "reference_record_minus_source_ms", "record_pair_gap_ms",
        "fp_pose_valid", "fp_diagnostic_pose_valid", "last_status_pose_valid_at_pose_record",
        "last_status_tracking_state_at_pose_record", "last_status_age_at_pose_record_ms",
        "translation_error_mm",
        "translation_error_x_mm", "translation_error_y_mm", "translation_error_z_mm",
        "rotation_error_raw_deg", "rotation_error_box_symmetry_deg", "yolo_confidence",
        "yolo_cad_iou", "projected_visible_fraction", "projected_depth_coverage",
        "tracking_state", "reference_reprojection_error_px",
    ])

    write_csv(output / "reference_status_timeline.csv", [
        {
            "record_timestamp_ns": record_ns,
            "source_timestamp_ns": ref.get("source_timestamp_ns"),
            "phase_at_record": phase_at(record_ns),
            "phase_at_source": phase_at(ref.get("source_timestamp_ns", record_ns)),
            "valid": ref.get("valid"),
            "reason": ref.get("reason"),
            "minimum_tag_edge_px": ref.get("minimum_tag_edge_px"),
            "reprojection_error_px": ref.get("reprojection_error_px"),
            "box_x_m": (ref.get("camera_T_box") or [[None] * 4] * 4)[0][3],
            "box_y_m": (ref.get("camera_T_box") or [[None] * 4] * 4)[1][3],
            "box_z_m": (ref.get("camera_T_box") or [[None] * 4] * 4)[2][3],
        }
        for record_ns, ref in references
    ], [
        "record_timestamp_ns", "source_timestamp_ns", "phase_at_record",
        "phase_at_source", "valid", "reason", "minimum_tag_edge_px",
        "reprojection_error_px", "box_x_m", "box_y_m", "box_z_m",
    ])

    summary = {
        "trial_id": trial_id,
        "source_bag": str(bag.resolve()),
        "pairing_method": "nearest RGB source timestamp; no interpolation",
        "phase_assignment": "RGB source timestamp relative to first DDS phase marker",
        "event_starts_ns": event_starts,
        "max_source_skew_ms": max_skew_ms,
        "foundationpose_pose_valid_messages": len(poses),
        "reference_valid_messages": len(valid_references),
        "paired_samples": len(paired),
        "rejected": dict(rejected),
        "exact_same_source_samples": sum(row["source_skew_ms"] == 0.0 for row in paired),
        "record_pair_gap_ms": stats([row["record_pair_gap_ms"] for row in paired]),
        "fp_record_minus_source_ms": stats([row["fp_record_minus_source_ms"] for row in paired]),
        "reference_record_minus_source_ms": stats([
            row["reference_record_minus_source_ms"] for row in paired
        ]),
        "phases": {},
        "reference_reason_counts": dict(Counter(str(ref.get("reason")) for _, ref in references)),
        "limitation": (
            "AprilTag and FoundationPose share the same RealSense; the reference is not "
            "independent-sensor ground truth. Frame samples within one trial are correlated."
        ),
    }
    for phase in sorted(set(row["phase"] for row in paired)):
        rows = [row for row in paired if row["phase"] == phase]
        last_status_valid_rows = [
            row for row in rows if row["last_status_pose_valid_at_pose_record"] is True
        ]
        summary["phases"][phase] = {
            "paired_samples": len(rows),
            "translation_error_mm": stats([row["translation_error_mm"] for row in rows]),
            "rotation_error_raw_deg": stats([row["rotation_error_raw_deg"] for row in rows]),
            "rotation_error_box_symmetry_deg": stats([
                row["rotation_error_box_symmetry_deg"] for row in rows
            ]),
            "last_status_valid_at_pose_record": {
                "n": len(last_status_valid_rows),
                "translation_error_mm": stats([
                    row["translation_error_mm"] for row in last_status_valid_rows
                ]),
                "rotation_error_raw_deg": stats([
                    row["rotation_error_raw_deg"] for row in last_status_valid_rows
                ]),
                "status_age_ms": stats([
                    row["last_status_age_at_pose_record_ms"] for row in last_status_valid_rows
                ]),
            },
            "yolo_cad_iou": stats([
                row["yolo_cad_iou"] for row in rows
                if isinstance(row["yolo_cad_iou"], (int, float))
            ]),
        }

    if statuses:
        first_ns = min(record_ns for record_ns, _ in statuses)
        timeline = []
        for index, (record_ns, status) in enumerate(statuses):
            next_ns = statuses[index + 1][0] if index + 1 < len(statuses) else record_ns
            timeline.append({
                "record_timestamp_ns": record_ns,
                "time_from_first_status_s": (record_ns - first_ns) / 1e9,
                "phase": phase_at(record_ns),
                "model_state": status.get("model_state"),
                "session_state": status.get("session_state"),
                "pose_valid": status.get("pose_valid"),
                "tracking_state": status.get("tracking_state"),
                "state_reason": status.get("state_reason"),
                "last_error": status.get("last_error"),
                "pose_age_ms": status.get("pose_age_ms"),
                "yolo_confidence": status.get("yolo_confidence"),
                "yolo_cad_iou": status.get("yolo_cad_iou"),
                "last_yolo_result": status.get("last_yolo_result"),
                "interval_until_next_status_s": (next_ns - record_ns) / 1e9,
            })
        write_csv(output / "status_timeline.csv", timeline, list(timeline[0]))
        summary["status_pose_valid_counts"] = dict(Counter(
            str(status.get("pose_valid")) for _, status in statuses
        ))
        summary["status_tracking_state_counts"] = dict(Counter(
            str(status.get("tracking_state")) for _, status in statuses
        ))
        summary["status_by_phase"] = {}
        for phase in sorted(set(row["phase"] for row in timeline)):
            phase_rows = [row for row in timeline if row["phase"] == phase]
            summary["status_by_phase"][phase] = {
                "n": len(phase_rows),
                "pose_valid_counts": dict(Counter(
                    str(row["pose_valid"]) for row in phase_rows
                )),
                "invalid_duration_s_from_status_intervals": sum(
                    row["interval_until_next_status_s"]
                    for row in phase_rows if not row["pose_valid"]
                ),
            }
        recovery_start = event_starts.get("recovery_unoccluded")
        if recovery_start is not None:
            later = [
                (record_ns, status) for record_ns, status in statuses
                if record_ns >= recovery_start
            ]
            first_valid = next((
                record_ns for record_ns, status in later
                if status.get("pose_valid") is True
            ), None)
            three_valid = next((
                later[index][0] for index in range(len(later) - 2)
                if all(later[index + offset][1].get("pose_valid") is True
                       for offset in range(3))
            ), None)
            summary["status_recovery_latency_after_marker_s"] = {
                "first_valid": (
                    (first_valid - recovery_start) / 1e9 if first_valid is not None else None
                ),
                "first_three_consecutive_valid_start": (
                    (three_valid - recovery_start) / 1e9 if three_valid is not None else None
                ),
                "caveat": "Marker follows chat confirmation; not hardware-synchronized to physical removal.",
            }

    (output / "source_time_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--bag", type=Path, help="Analyse one completed rosbag directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-source-skew-ms", type=float, default=33.0)
    args = parser.parse_args()
    if bool(args.data_root) == bool(args.bag):
        parser.error("pass exactly one of --data-root or --bag")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.bag:
        result = analyse_one(args.bag, args.output, args.max_source_skew_ms)
        print(result["trial_id"], result["paired_samples"], result["rejected"])
        return
    results = []
    for bag in sorted(args.data_root.glob("pilot_static_???_2026-09-25")):
        results.append(analyse_one(bag, args.output / bag.name, args.max_source_skew_ms))
    recovery = args.data_root / "pilot_recovery_001_2026-09-25"
    results.append(analyse_one(recovery, args.output / recovery.name, args.max_source_skew_ms))
    (args.output / "all_trials_source_time_summary.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    for result in results:
        print(result["trial_id"], result["paired_samples"],
              result["exact_same_source_samples"], result["rejected"],
              result["phases"])


if __name__ == "__main__":
    main()
