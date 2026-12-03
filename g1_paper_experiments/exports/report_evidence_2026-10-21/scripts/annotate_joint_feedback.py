#!/usr/bin/env python3
"""Name G1 motor indices 0–28 using the supplied 29-DOF URDF and SDK layout."""

import argparse
import csv
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path


EXPECTED_ANCHORS = {
    12: "waist_yaw_joint",
    13: "waist_roll_joint",
    14: "waist_pitch_joint",
    15: "left_shoulder_pitch_joint",
    21: "left_wrist_yaw_joint",
    22: "right_shoulder_pitch_joint",
    28: "right_wrist_yaw_joint",
}


def joint_names(urdf_path):
    root = ET.parse(urdf_path).getroot()
    names = [joint.attrib["name"] for joint in root.findall("joint")
             if joint.attrib.get("type") == "revolute"]
    if len(names) != 29:
        raise ValueError(f"expected 29 revolute joints, found {len(names)}")
    for index, expected in EXPECTED_ANCHORS.items():
        if names[index] != expected:
            raise ValueError(f"motor index {index} expected {expected}, found {names[index]}")
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--urdf", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    summary_path = args.output.with_suffix(".summary.json")
    if summary_path.exists():
        parser.error("summary output already exists")
    names = joint_names(args.urdf)
    expected_columns = {
        "host_receive_time_ns", "tick", "joint_index", "q_rad", "dq_rad_s",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    counts = {name: 0 for name in names}
    ignored = {}
    with args.input.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not expected_columns.issubset(reader.fieldnames or []):
            raise ValueError(f"input is missing {sorted(expected_columns - set(reader.fieldnames or []))}")
        with args.output.open("x", newline="", encoding="utf-8") as destination:
            fields = ["host_receive_time_ns", "tick", "joint_index", "joint_name",
                      "q_rad", "dq_rad_s", "ddq_rad_s2", "tau_est", "mode"]
            writer = csv.DictWriter(destination, fieldnames=fields)
            writer.writeheader()
            for row in reader:
                index = int(row["joint_index"])
                if index < 0 or index >= 29:
                    ignored[index] = ignored.get(index, 0) + 1
                    continue
                name = names[index]
                output_row = {key: row.get(key, "") for key in fields if key != "joint_name"}
                output_row["joint_name"] = name
                writer.writerow(output_row)
                counts[name] += 1
    summary = {
        "source": str(args.input),
        "urdf": str(args.urdf),
        "urdf_sha256": hashlib.sha256(args.urdf.read_bytes()).hexdigest(),
        "motor_index_contract": "G1 29-DOF ordering checked against SDK arm/waist anchors",
        "named_joint_counts": counts,
        "ignored_non_model_indices": ignored,
        "timestamp_note": "LowState tick and host receive time retained; no absolute source timestamp inferred.",
    }
    with summary_path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
