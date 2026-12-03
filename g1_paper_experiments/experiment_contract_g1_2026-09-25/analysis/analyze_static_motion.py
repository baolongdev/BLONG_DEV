#!/usr/bin/env python3
"""Audit commanded zero motion and odometry in a completed stationary bag."""

import argparse
import json
import math
from pathlib import Path

import rosbag2_py
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.serialization import deserialize_message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(args.bag), storage_id="sqlite3"),
        rosbag2_py.ConverterOptions("", ""),
    )
    command_count = 0
    nonzero_command_count = 0
    max_linear_component_m_s = 0.0
    max_angular_component_rad_s = 0.0
    odom = {"/odom": [], "/dog_odom": []}
    while reader.has_next():
        topic, payload, _ = reader.read_next()
        if topic == "/cmd_vel_safe":
            msg = deserialize_message(payload, Twist)
            linear = max(abs(msg.linear.x), abs(msg.linear.y), abs(msg.linear.z))
            angular = max(abs(msg.angular.x), abs(msg.angular.y), abs(msg.angular.z))
            command_count += 1
            nonzero_command_count += linear > 1e-6 or angular > 1e-6
            max_linear_component_m_s = max(max_linear_component_m_s, linear)
            max_angular_component_rad_s = max(max_angular_component_rad_s, angular)
        elif topic in odom:
            msg = deserialize_message(payload, Odometry)
            p = msg.pose.pose.position
            odom[topic].append((p.x, p.y, p.z))

    odom_summary = {}
    for topic, points in odom.items():
        if not points:
            odom_summary[topic] = {"samples": 0}
            continue
        first = points[0]
        displacement = [math.dist(first, point) for point in points]
        odom_summary[topic] = {
            "samples": len(points),
            "maximum_displacement_from_first_m": max(displacement),
            "final_displacement_from_first_m": displacement[-1],
        }
    summary = {
        "bag": str(args.bag.resolve()),
        "safe_velocity_command_samples": command_count,
        "nonzero_safe_velocity_command_samples": nonzero_command_count,
        "maximum_linear_component_m_s": max_linear_component_m_s,
        "maximum_angular_component_rad_s": max_angular_component_rad_s,
        "odometry": odom_summary,
        "limitation": "Odometry is not independent proof of physical immobility.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
