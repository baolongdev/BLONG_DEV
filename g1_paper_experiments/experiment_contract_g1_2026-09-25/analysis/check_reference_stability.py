#!/usr/bin/env python3
"""Read-only short stability check of the same-camera AprilTag box reference."""

import argparse
import json
import statistics
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class Monitor(Node):
    def __init__(self):
        super().__init__("g1_paper_reference_stability_monitor")
        self.rows = []
        self.create_subscription(
            String, "/experiment/reference/status", self.on_status, 10
        )

    def on_status(self, msg):
        try:
            payload = json.loads(msg.data)
        except json.JSONDecodeError:
            return
        self.rows.append(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duration-s", type=float, default=5.0)
    args = parser.parse_args()
    if not 1.0 <= args.duration_s <= 30.0:
        parser.error("duration must be between 1 and 30 seconds")

    rclpy.init()
    node = Monitor()
    start = time.monotonic()
    try:
        while time.monotonic() - start < args.duration_s:
            rclpy.spin_once(node, timeout_sec=0.2)
    finally:
        node.destroy_node()
        rclpy.shutdown()

    valid = [row for row in node.rows if row.get("valid") is True]
    axes = [
        [float(row["camera_T_box"][axis][3]) for row in valid]
        for axis in range(3)
    ]
    summary = {
        "test_type": "same_camera_reference_stability_preflight",
        "duration_s": time.monotonic() - start,
        "status_samples": len(node.rows),
        "valid_samples": len(valid),
        "valid_fraction": len(valid) / len(node.rows) if node.rows else None,
        "reason_counts": {
            reason: sum(row.get("reason") == reason for row in node.rows)
            for reason in sorted({str(row.get("reason")) for row in node.rows})
        },
        "box_translation_mean_m": [statistics.mean(axis) for axis in axes] if valid else None,
        "box_translation_std_mm": [
            statistics.pstdev(axis) * 1000 for axis in axes
        ] if valid else None,
        "minimum_tag_edge_px": min(
            (row.get("minimum_tag_edge_px", float("inf")) for row in valid),
            default=None,
        ),
        "maximum_reprojection_error_px": max(
            (row.get("reprojection_error_px", 0.0) for row in valid),
            default=None,
        ),
        "source_timestamp_first_ns": valid[0].get("source_timestamp_ns") if valid else None,
        "source_timestamp_last_ns": valid[-1].get("source_timestamp_ns") if valid else None,
        "limitation": "Same onboard D435i reference; no independent ground truth.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if not valid:
        raise SystemExit("No valid tag samples; do not start a pose trial")


if __name__ == "__main__":
    main()
