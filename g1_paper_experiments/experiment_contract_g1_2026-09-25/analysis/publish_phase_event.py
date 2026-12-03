#!/usr/bin/env python3
"""Publish one operator-confirmed phase marker; does not command the robot."""

import argparse
import json
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial-id", required=True)
    parser.add_argument("--phase", choices=(
        "baseline_clear", "strong_occlusion", "recovery_unoccluded"
    ), required=True)
    parser.add_argument("--note", default="operator-confirmed via chat")
    args = parser.parse_args()
    rclpy.init()
    node = Node("g1_paper_phase_marker")
    publisher = node.create_publisher(String, "/experiment/phase_event", 10)
    time.sleep(0.5)
    payload = {
        "trial_id": args.trial_id,
        "phase": args.phase,
        "event_timestamp_ns": time.time_ns(),
        "note": args.note,
    }
    message = String(data=json.dumps(payload, separators=(",", ":")))
    for _ in range(5):
        publisher.publish(message)
        time.sleep(0.1)
    print(json.dumps(payload, indent=2))
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
