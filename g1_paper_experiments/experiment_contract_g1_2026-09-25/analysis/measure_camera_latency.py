#!/usr/bin/env python3
"""Read-only camera source-to-callback timing check for a stationary G1."""

import argparse
import csv
import json
import statistics
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, Image


class Monitor(Node):
    def __init__(self):
        super().__init__("g1_paper_camera_latency_monitor")
        self.rows = []
        self.camera_info = None
        image_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        info_qos = QoSProfile(
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
        )
        self.create_subscription(
            Image, "/camera/aligned/color/image_raw", self.on_image, image_qos
        )
        self.create_subscription(
            CameraInfo, "/camera/aligned/camera_info", self.on_info, info_qos
        )

    def on_image(self, msg):
        received_ns = time.time_ns()
        source_ns = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        self.rows.append({
            "source_timestamp_ns": source_ns,
            "callback_wall_timestamp_ns": received_ns,
            "source_to_callback_ms": (received_ns - source_ns) / 1e6,
            "frame_id": msg.header.frame_id,
            "width": msg.width,
            "height": msg.height,
            "encoding": msg.encoding,
        })

    def on_info(self, msg):
        self.camera_info = {
            "source_timestamp_ns": (
                msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
            ),
            "frame_id": msg.header.frame_id,
            "width": msg.width,
            "height": msg.height,
            "distortion_model": msg.distortion_model,
            "d": list(msg.d),
            "k": list(msg.k),
            "r": list(msg.r),
            "p": list(msg.p),
        }


def describe(values):
    if not values:
        return None
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "mean": statistics.mean(ordered),
        "median": statistics.median(ordered),
        "p95_nearest_rank": ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)],
        "minimum": ordered[0],
        "maximum": ordered[-1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--duration-s", type=float, default=10.0)
    args = parser.parse_args()
    if not 1.0 <= args.duration_s <= 60.0:
        parser.error("duration must be between 1 and 60 seconds")

    rclpy.init()
    node = Monitor()
    start = time.monotonic()
    try:
        while time.monotonic() - start < args.duration_s:
            rclpy.spin_once(node, timeout_sec=0.2)
    finally:
        elapsed_s = time.monotonic() - start
        node.destroy_node()
        rclpy.shutdown()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "camera_latency_samples.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "source_timestamp_ns", "callback_wall_timestamp_ns",
            "source_to_callback_ms", "frame_id", "width", "height", "encoding",
        ])
        writer.writeheader()
        writer.writerows(node.rows)
    ages = [row["source_to_callback_ms"] for row in node.rows]
    summary = {
        "test_type": "read_only_camera_latency_preflight",
        "duration_s": elapsed_s,
        "rgb_frames": len(node.rows),
        "observed_fps": len(node.rows) / elapsed_s,
        "source_to_callback_ms": describe(ages),
        "camera_info": node.camera_info,
        "limitations": [
            "Callback wall time is a receive-side proxy, not the controller decision time.",
            "No object pose or arm action is measured by this camera-only check.",
        ],
    }
    (args.output_dir / "camera_latency_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({key: summary[key] for key in (
        "duration_s", "rgb_frames", "observed_fps", "source_to_callback_ms"
    )}, indent=2))
    if not node.rows or node.camera_info is None:
        raise SystemExit("missing RGB frames or CameraInfo; preflight incomplete")


if __name__ == "__main__":
    main()
