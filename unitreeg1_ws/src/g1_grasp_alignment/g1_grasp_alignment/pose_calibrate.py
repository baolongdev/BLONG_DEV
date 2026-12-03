#!/usr/bin/env python3
import argparse
import csv
import math
import statistics
import sys
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.utilities import remove_ros_args
from std_msgs.msg import String

from .core import base_object, box_planar_pose, parse_pose_json


class Sampler(Node):
    def __init__(self, xyz, rpy, correction):
        super().__init__("g1_grasp_pose_calibrate")
        self.xyz, self.rpy, self.correction = xyz, rpy, correction
        self.samples = []
        self.create_subscription(String, "/foundationpose/pose", self.on_pose, 1)

    def on_pose(self, message):
        try:
            source_stamp_s, camera_object = parse_pose_json(message.data)
            planar = box_planar_pose(
                base_object(camera_object, self.xyz, self.rpy, self.correction))
            self.samples.append((int(round(source_stamp_s * 1e9)), time.time_ns(), *planar))
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description="Record box pose at a known-good barehand grasp stance")
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--base-camera-xyz", nargs=3, type=float,
                        default=[0.0536635, 0.01753, 1.26073])
    parser.add_argument("--base-camera-rpy", nargs=3, type=float,
                        default=[0.0, 0.8307767239493009, 0.0])
    parser.add_argument("--object-correction", type=float, default=math.pi / 2)
    parser.add_argument("--output", type=Path, required=True,
                        help="CSV path for raw pose samples; existing files are not overwritten")
    args = parser.parse_args(remove_ros_args(sys.argv)[1:])
    if args.samples < 3:
        parser.error("--samples must be at least 3")
    rclpy.init()
    node = Sampler(args.base_camera_xyz, args.base_camera_rpy, args.object_correction)
    deadline = time.monotonic() + args.timeout
    while rclpy.ok() and len(node.samples) < args.samples and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    if len(node.samples) < 3:
        print("not enough valid FoundationPose samples", file=sys.stderr); return 2
    if args.output.exists():
        parser.error(f"refusing to overwrite existing capture: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["pose_source_timestamp_ns", "host_receive_timestamp_ns",
                         "box_x_m", "box_y_m", "box_yaw_rad"])
        writer.writerows(node.samples)
    xs = [v[2] for v in node.samples]
    ys = [v[3] for v in node.samples]
    yaws = [v[4] for v in node.samples]
    x = statistics.median(xs)
    y = statistics.median(ys)
    yaw = math.atan2(statistics.median(math.sin(v) for v in yaws),
                     statistics.median(math.cos(v) for v in yaws))
    def describe(values):
        ordered = sorted(values)
        p95 = ordered[max(0, math.ceil(.95 * len(ordered)) - 1)]
        return (statistics.median(values), p95,
                statistics.pstdev(values) if len(values) > 1 else 0.0,
                ordered[0], ordered[-1])
    x_stats, y_stats, yaw_stats = describe(xs), describe(ys), describe(yaws)
    print("# Paste preferred values into grasp_profiles.yaml after physical validation")
    print(f"preferred_box_x_m: {x:.6f}")
    print(f"preferred_box_y_m: {y:.6f}")
    print(f"preferred_box_yaw_rad: {yaw:.6f}")
    print(f"sample_count: {len(node.samples)}")
    print(f"raw_samples_csv: {args.output.resolve()}")
    print("# median, p95_nearest_rank, population_std, min, max")
    print("box_x_m_stats: " + ", ".join(f"{v:.6f}" for v in x_stats))
    print("box_y_m_stats: " + ", ".join(f"{v:.6f}" for v in y_stats))
    print("box_yaw_rad_stats: " + ", ".join(f"{v:.6f}" for v in yaw_stats))
    node.destroy_node(); rclpy.shutdown(); return 0


if __name__ == "__main__":
    raise SystemExit(main())
