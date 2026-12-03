#!/usr/bin/env python3
"""Extract auditable pose/status timing and static-repeatability metrics from a ROS 2 sqlite bag."""

import argparse
import csv
import glob
import json
import math
import sqlite3
import statistics
import struct
from pathlib import Path


def cdr_string(blob):
    # ROS 2 CDR encapsulation header followed by a uint32 length and UTF-8 string.
    length = struct.unpack_from("<I", blob, 4)[0]
    return blob[8:8 + length].rstrip(b"\0").decode("utf-8")


def percentile(values, q):
    xs = sorted(values)
    if not xs:
        return None
    return xs[max(0, math.ceil(q * len(xs)) - 1)]


def rotation_angle_deg(a, b):
    # Geodesic angle between 3x3 rotation matrices, clipped for numeric safety.
    rel = [[sum(a[k][i] * b[k][j] for k in range(3))
            for j in range(3)] for i in range(3)]
    cos_angle = max(-1.0, min(1.0, (sum(rel[i][i] for i in range(3)) - 1.0) / 2.0))
    return math.degrees(math.acos(cos_angle))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bag_dir", type=Path)
    parser.add_argument("--output-prefix", type=Path)
    args = parser.parse_args()
    prefix = args.output_prefix or args.bag_dir / "POSE_ANALYSIS"
    dbs = sorted(glob.glob(str(args.bag_dir / "*.db3")))
    if not dbs:
        raise SystemExit(f"no .db3 files under {args.bag_dir}")

    rows = []
    for db in dbs:
        con = sqlite3.connect(db)
        query = """SELECT m.timestamp, m.data FROM messages m JOIN topics t
                   ON t.id=m.topic_id WHERE t.name='/foundationpose/pose'
                   ORDER BY m.timestamp"""
        for bag_ns, blob in con.execute(query):
            message = json.loads(cdr_string(blob))
            diag = message.get("diagnostic", {})
            mat = message.get("matrix", [])
            if len(mat) != 4 or any(len(r) != 4 for r in mat):
                continue
            source_ns = int(round(float(message.get("timestamp", 0.0)) * 1e9))
            frame_id = diag.get("rgb_source_frame_id")
            rows.append({
                "bag_receive_timestamp_ns": int(bag_ns),
                "pose_source_timestamp_ns": source_ns,
                "source_to_bag_record_ms": (int(bag_ns) - source_ns) / 1e6,
                "rgb_source_frame_id": frame_id,
                "depth_source_frame_id": diag.get("depth_source_frame_id"),
                "pose_valid": bool(diag.get("pose_valid", message.get("valid", False))),
                "tracking_state": diag.get("tracking_state", diag.get("state", "")),
                "health_fail_count": diag.get("health_fail_count"),
                "visible_fraction": diag.get("projected_visible_fraction"),
                "depth_coverage": diag.get("projected_depth_coverage"),
                "yolo_cad_iou": diag.get("yolo_cad_iou"),
                "yolo_confidence": diag.get("yolo_confidence"),
                "pose_age_ms": diag.get("pose_age_ms"),
                "cycle_compute_ms": diag.get("cycle_compute_ms"),
                "pipeline_fps": diag.get("pipeline_fps"),
                "x_camera_m": mat[0][3], "y_camera_m": mat[1][3], "z_camera_m": mat[2][3],
                "rotation_matrix": [r[:3] for r in mat[:3]],
                "source_file": Path(db).name,
            })
        con.close()
    rows.sort(key=lambda r: r["pose_source_timestamp_ns"])
    unique = []
    seen = set()
    for row in rows:
        key = row["rgb_source_frame_id"] or row["pose_source_timestamp_ns"]
        if key not in seen:
            unique.append(row)
            seen.add(key)
    rows = unique
    if not rows:
        raise SystemExit("no parseable FoundationPose messages")

    matrices = [r["rotation_matrix"] for r in rows if r["pose_valid"]]
    valid_rows = [r for r in rows if r["pose_valid"]]
    # Medoid orientation avoids averaging rotation matrices into a non-rotation.
    angles = []
    if matrices:
        medoid = min(matrices, key=lambda candidate: sum(rotation_angle_deg(candidate, other)
                                                         for other in matrices))
        angles = [rotation_angle_deg(medoid, r["rotation_matrix"]) for r in valid_rows]

    out_csv = prefix.with_name(prefix.name + "_source_samples.csv")
    out_json = prefix.with_name(prefix.name + "_summary.json")
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = [k for k in rows[0] if k != "rotation_matrix"]
    with out_csv.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{k: r[k] for k in fields} for r in rows])
    summary = {
        "bag_dir": str(args.bag_dir.resolve()),
        "unique_pose_source_frames": len(rows),
        "pose_valid_frames": len(valid_rows),
        "pose_valid_fraction": len(valid_rows) / len(rows),
        "distinct_rgb_depth_frame_id_pairs": len({(r["rgb_source_frame_id"], r["depth_source_frame_id"])
                                                    for r in rows}),
        "rgb_depth_frame_ids_equal_fraction": sum(
            r["rgb_source_frame_id"] == r["depth_source_frame_id"] for r in rows
            if r["rgb_source_frame_id"] is not None and r["depth_source_frame_id"] is not None
        ) / max(1, sum(r["rgb_source_frame_id"] is not None and r["depth_source_frame_id"] is not None
                       for r in rows)),
        "tracking_states": sorted({r["tracking_state"] for r in rows}),
        "source_to_bag_record_ms_p50": statistics.median([r["source_to_bag_record_ms"] for r in rows]),
        "source_to_bag_record_ms_p95_nearest_rank": percentile([r["source_to_bag_record_ms"] for r in rows], .95),
        "cycle_compute_ms_p50": statistics.median([r["cycle_compute_ms"] for r in valid_rows if r["cycle_compute_ms"] is not None]) if any(r["cycle_compute_ms"] is not None for r in valid_rows) else None,
        "cycle_compute_ms_p95_nearest_rank": percentile([r["cycle_compute_ms"] for r in valid_rows if r["cycle_compute_ms"] is not None], .95),
        "translation_camera_frame_median_m": {
            axis: statistics.median([r[axis] for r in valid_rows]) if valid_rows else None
            for axis in ("x_camera_m", "y_camera_m", "z_camera_m")
        },
        "translation_camera_frame_std_m": {
            axis: statistics.pstdev([r[axis] for r in valid_rows]) if len(valid_rows) > 1 else 0.0
            for axis in ("x_camera_m", "y_camera_m", "z_camera_m")
        },
        "rotation_deviation_from_medoid_deg_p50": statistics.median(angles) if angles else None,
        "rotation_deviation_from_medoid_deg_p95_nearest_rank": percentile(angles, .95) if angles else None,
        "health_signal_medians": {
            key: statistics.median([r[key] for r in valid_rows if r[key] is not None])
            if any(r[key] is not None for r in valid_rows) else None
            for key in ("visible_fraction", "depth_coverage", "yolo_cad_iou", "yolo_confidence", "pose_age_ms", "pipeline_fps")
        },
        "interpretation_limits": [
            "Static repeatability in camera coordinates only; no independent reference pose was recorded in this capture.",
            "Source-to-bag-record delay is not sensor-to-decision or command latency.",
            "Health metrics and pose stability do not establish calibrated uncertainty or physical approach success.",
            "Rotation dispersion is ordinary SO(3) geodesic dispersion; no object symmetry quotient is applied.",
        ],
        "source_csv": str(out_csv.resolve()),
    }
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"\nsource rows: {out_csv}\nsummary: {out_json}")


if __name__ == "__main__":
    main()
