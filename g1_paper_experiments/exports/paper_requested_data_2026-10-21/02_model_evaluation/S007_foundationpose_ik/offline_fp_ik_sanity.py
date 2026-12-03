#!/usr/bin/env python3
"""Replay S007 FoundationPose frames through the current G1 bimanual IK solver.

The script is read-only with respect to the robot. It assumes zero body
roll/pitch because S007 did not record body state; its result is diagnostic.
"""

import argparse
import csv
import importlib
import json
from pathlib import Path
import sys

import numpy as np

import rosbag2_py
from rclpy.serialization import deserialize_message
from std_msgs.msg import String


def read_fp_poses(bag):
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(bag), storage_id="sqlite3"),
        rosbag2_py.ConverterOptions("", ""),
    )
    topics = {item.name for item in reader.get_all_topics_and_types()}
    topic_counts = {topic: 0 for topic in topics}
    poses = []
    while reader.has_next():
        topic, encoded, record_ns = reader.read_next()
        topic_counts[topic] = topic_counts.get(topic, 0) + 1
        if topic != "/foundationpose/pose":
            continue
        payload = json.loads(deserialize_message(encoded, String).data)
        matrix = np.asarray(payload.get("matrix"), dtype=float)
        source_ns = payload.get("diagnostic", {}).get("rgb_source_frame_id")
        if payload.get("valid") and matrix.shape == (4, 4) and isinstance(source_ns, int):
            poses.append((source_ns, record_ns, matrix))
    return topics, sorted(poses, key=lambda item: item[0]), topic_counts


def operational_box_pose(ik, camera_T_box):
    """Replicate deployed box_grip_ik pose mapping, assuming zero body RPY."""
    local_pos = ik._R_PERM @ camera_T_box[:3, 3]
    local_rot = ik._R_PERM @ camera_T_box[:3, :3] @ ik._R_Z_CORRECTION
    camera_pos = np.array([ik._ALIGN_XY[0], ik._ALIGN_XY[1], ik._ALIGN_Z]) + ik._D435_MOUNT_XYZ
    world_pos = ik._D435_MOUNT_R @ local_pos + camera_pos
    world_rot = ik._D435_MOUNT_R @ local_rot
    return world_pos, ik.rpy_from_rotation(world_rot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, required=True)
    parser.add_argument("--paired-csv", type=Path, required=True)
    parser.add_argument("--ik-backend", type=Path, required=True,
                        help="web_dashboard/backend snapshot containing drivers/box_grip_ik.py")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.ik_backend.resolve()))
    ik = importlib.import_module("drivers.box_grip_ik")

    topics, all_poses, topic_counts = read_fp_poses(args.bag)
    if not all_poses:
        raise RuntimeError("no valid FoundationPose source-stamped pose in bag")
    with args.paired_csv.open(newline="", encoding="utf-8") as stream:
        paired = {int(row["fp_source_timestamp_ns"]): row for row in csv.DictReader(stream)}
    unpaired_pose_sources = [source for source, _, _ in all_poses if source not in paired]
    poses = [item for item in all_poses if item[0] in paired]
    if not poses:
        raise RuntimeError("no FoundationPose source frames have a paired reference row")

    args.output.mkdir(parents=True, exist_ok=True)
    columns = ["fp_source_timestamp_ns", "fp_record_timestamp_ns", "translation_error_mm", "rotation_error_raw_deg"] + [f"T{r}{c}" for r in range(4) for c in range(4)]
    with (args.output / "fp_ik_inputs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for source, record, matrix in poses:
            row = {
                "fp_source_timestamp_ns": source,
                "fp_record_timestamp_ns": record,
                "translation_error_mm": paired[source]["translation_error_mm"],
                "rotation_error_raw_deg": paired[source]["rotation_error_raw_deg"],
            }
            row.update({f"T{r}{c}": float(matrix[r, c]) for r in range(4) for c in range(4)})
            writer.writerow(row)

    indices = sorted({0, len(poses) // 2, len(poses) - 1})
    samples = []
    for index in indices:
        selected_source, selected_record, camera_T_box = poses[index]
        world_position, world_rpy = operational_box_pose(ik, camera_T_box)
        result = ik.solve_box_grip_ik(world_position.tolist(), world_rpy, [0.355, 0.235, 0.145])
        samples.append({
            "fp_source_timestamp_ns": selected_source,
            "fp_record_timestamp_ns": selected_record,
            "source_index": index,
            "box_position_in_operational_body_frame_m": world_position.tolist(),
            "box_rpy_in_operational_body_frame_rad": world_rpy,
            "left_target_position_m": result["gripTargets"]["left"]["position"],
            "right_target_position_m": result["gripTargets"]["right"]["position"],
            "left_solver_success": bool(result["solutions"]["left"]["success"]),
            "right_solver_success": bool(result["solutions"]["right"]["success"]),
            "left_position_residual_mm": result["solutions"]["left"]["positionErrorM"] * 1000,
            "right_position_residual_mm": result["solutions"]["right"]["positionErrorM"] * 1000,
            "left_axis_residual_deg": float(np.degrees(result["solutions"]["left"]["orientationErrorRad"])),
            "right_axis_residual_deg": float(np.degrees(result["solutions"]["right"]["orientationErrorRad"])),
        })

    report = {
        "status": "diagnostic_only_not_paper_outcome",
        "mode": "offline_no_robot_command_existing_bimanual_open_mode_ik",
        "bag": str(args.bag.resolve()),
        "ik_backend": str((args.ik_backend / "drivers" / "box_grip_ik.py").resolve()),
        "fp_valid_pose_rows_in_bag": len(all_poses),
        "fp_pose_rows_exported": len(poses),
        "fp_pose_rows_excluded_no_reference_pair": len(unpaired_pose_sources),
        "unpaired_fp_source_timestamps_ns": unpaired_pose_sources,
        "ik_frames_sampled": len(samples),
        "nominal_box_size_m": [0.355, 0.235, 0.145],
        "operational_open_grip_clearance_m": ik.OPEN_GRIP_CLEARANCE_M,
        "operational_position_tolerance_m": ik.IK_POSITION_TOLERANCE_M,
        "operational_axis_tolerance_deg": float(np.degrees(ik.IK_ORIENTATION_TOLERANCE_RAD)),
        "assumed_body_roll_pitch_rad": [0.0, 0.0],
        "samples": samples,
        "recorded_topics": sorted(topics),
        "topic_message_counts": {topic: count for topic, count in sorted(topic_counts.items()) if count},
        "gates": {
            "camera_to_body_calibrated": False,
            "camera_to_body_tf_recorded": False,
            "joint_feedback_recorded": topic_counts.get("/joint_states", 0) > 0 or topic_counts.get("/lowstate", 0) > 0,
            "body_roll_pitch_recorded": topic_counts.get("/lowstate", 0) > 0 or topic_counts.get("/secondary_imu", 0) > 0 or topic_counts.get("/imu", 0) > 0,
            "physical_inspire_palm_frame_validated": False,
            "box_to_palm_targets_validated": False,
            "orientation_ik_checked_by_existing_solver": True,
            "collision_and_approach_path_checked": False,
            "safe_to_command_robot": False,
            "usable_as_physical_approach_result": False,
        },
        "limitations": [
            "The deployed open-mode IK, 90 mm clearance, object-axis correction and box dimensions are used, but camera mounting is not calibrated.",
            "This bag did not record body roll/pitch or joint feedback; zero roll/pitch is assumed and the actual start configuration is unknown.",
            "The solver targets rubber-hand palm frames, not validated physical Inspire palm/contact frames.",
            "No scene/self collision, trajectory or physical two-arm approach outcome is checked.",
            "Three sampled frames from one static trial are correlated; frame count is not the number of independent trials.",
        ],
    }
    (args.output / "ik_sanity_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "fp_pose_rows_exported": len(poses),
        "ik_frames_sampled": len(samples),
        "samples": [{"source_index": item["source_index"],
                     "left_residual_mm": item["left_position_residual_mm"],
                     "right_residual_mm": item["right_position_residual_mm"],
                     "both_solver_success": item["left_solver_success"] and item["right_solver_success"]}
                    for item in samples],
        "paper_outcome": False,
    }, indent=2))


if __name__ == "__main__":
    main()
