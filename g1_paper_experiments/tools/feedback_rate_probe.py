#!/usr/bin/env python3
"""Read-only G1 joint/body feedback rate probe, with explicit ROS QoS."""

import argparse
import json
import time
from pathlib import Path

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from unitree_hg.msg import LowState


class Probe(Node):
    def __init__(self):
        super().__init__("g1_feedback_rate_probe")
        self.records = {}
        for reliability_name, reliability in (
            ("reliable", ReliabilityPolicy.RELIABLE),
            ("best_effort", ReliabilityPolicy.BEST_EFFORT),
        ):
            qos = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=100,
                             reliability=reliability)
            for topic in ("/lowstate", "/lf/lowstate"):
                key = topic + ":" + reliability_name
                self.records[key] = []
                self.create_subscription(
                    LowState, topic,
                    lambda msg, key=key: self.records[key].append(
                        (time.time_ns(), int(msg.tick))), qos)
            key = "/dog_odom:" + reliability_name
            self.records[key] = []
            self.create_subscription(
                Odometry, "/dog_odom",
                lambda msg, key=key: self.records[key].append((
                    time.time_ns(),
                    int(msg.header.stamp.sec) * 1_000_000_000 + int(msg.header.stamp.nanosec))),
                qos)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-s", type=float, default=12.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.duration_s <= 0 or args.output.exists():
        parser.error("duration must be positive and output must not already exist")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    node = Probe()
    started = time.time_ns()
    try:
        end = time.monotonic() + args.duration_s
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=min(0.1, end - time.monotonic()))
    finally:
        node.destroy_node()
        rclpy.shutdown()
    result = {
        "capture_type": "read_only_feedback_rate_probe",
        "robot_commands": 0,
        "start_time_ns": started,
        "end_time_ns": time.time_ns(),
        "duration_s": args.duration_s,
        "streams": {},
    }
    for key, samples in node.records.items():
        result["streams"][key] = {
            "received_count": len(samples),
            "unique_source_tick_or_stamp_count": len({sample[1] for sample in samples}),
            "first_source_tick_or_stamp": samples[0][1] if samples else None,
            "last_source_tick_or_stamp": samples[-1][1] if samples else None,
            "observed_receive_rate_hz": len(samples) / args.duration_s,
        }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
