#!/usr/bin/env python3
"""Record short AprilTag-reference quality timeline without robot commands."""

import argparse
import csv
import json
import statistics
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class Probe(Node):
    def __init__(self):
        super().__init__("g1_reference_quality_probe")
        self.rows = []
        self.create_subscription(String, "/experiment/reference/status", self.on_status, 10)

    def on_status(self, message):
        payload = json.loads(message.data)
        self.rows.append({
            "source_timestamp_ns": payload.get("source_timestamp_ns"),
            "host_receive_time_ns": time.time_ns(),
            "valid": bool(payload.get("valid", False)),
            "reason": payload.get("reason", ""),
            "reprojection_error_px": payload.get("reprojection_error_px"),
            "minimum_tag_edge_px": payload.get("minimum_tag_edge_px"),
            "detector_preprocessing": payload.get("detector_preprocessing", ""),
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-s", type=float, default=5.0)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.duration_s <= 0 or (args.output_dir.exists() and any(args.output_dir.iterdir())):
        parser.error("positive duration and empty output directory required")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    node = Probe()
    try:
        deadline = time.monotonic() + args.duration_s
        while rclpy.ok() and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=min(0.1, deadline - time.monotonic()))
    finally:
        node.destroy_node()
        rclpy.shutdown()
    fields = ["source_timestamp_ns", "host_receive_time_ns", "valid", "reason",
              "reprojection_error_px", "minimum_tag_edge_px", "detector_preprocessing"]
    with (args.output_dir / "status_timeline.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(node.rows)
    valid = [row for row in node.rows if row["valid"]]
    summary = {
        "status_samples": len(node.rows), "valid_samples": len(valid),
        "reasons": sorted({row["reason"] for row in node.rows}),
        "reprojection_error_px_median": statistics.median(
            float(row["reprojection_error_px"]) for row in valid) if valid else None,
        "minimum_tag_edge_px_median": statistics.median(
            float(row["minimum_tag_edge_px"]) for row in valid) if valid else None,
        "robot_commands": 0,
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
