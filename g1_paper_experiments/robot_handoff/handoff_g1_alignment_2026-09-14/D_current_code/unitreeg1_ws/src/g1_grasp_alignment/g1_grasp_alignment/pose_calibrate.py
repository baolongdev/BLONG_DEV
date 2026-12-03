#!/usr/bin/env python3
import argparse
import math
import statistics
import sys
import time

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
            _, camera_object = parse_pose_json(message.data)
            self.samples.append(box_planar_pose(
                base_object(camera_object, self.xyz, self.rpy, self.correction)))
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
    x = statistics.median(v[0] for v in node.samples)
    y = statistics.median(v[1] for v in node.samples)
    yaw = math.atan2(statistics.median(math.sin(v[2]) for v in node.samples),
                     statistics.median(math.cos(v[2]) for v in node.samples))
    print("# Paste preferred values into grasp_profiles.yaml after physical validation")
    print(f"preferred_box_x_m: {x:.6f}")
    print(f"preferred_box_y_m: {y:.6f}")
    print(f"preferred_box_yaw_rad: {yaw:.6f}")
    print(f"sample_count: {len(node.samples)}")
    node.destroy_node(); rclpy.shutdown(); return 0


if __name__ == "__main__":
    raise SystemExit(main())
