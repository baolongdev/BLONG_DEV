#!/usr/bin/env python3
"""Attended one-primitive trial with measured odometry delta."""
import argparse
import math
import signal
import sys
import time

import rclpy
from g1_nav_interfaces.action import AlignToGrasp
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.utilities import remove_ros_args

from .core import wrap_angle


class Trial(Node):
    def __init__(self):
        super().__init__("g1_grasp_primitive_trial")
        self.action = ActionClient(self, AlignToGrasp, "/g1/grasp_alignment/align")
        self.odom = None
        self.interrupted = False
        self.create_subscription(Odometry, "/odom", self.on_odom, 10)

    def on_odom(self, message):
        p, q = message.pose.pose.position, message.pose.pose.orientation
        self.odom = (p.x, p.y, math.atan2(
            2.0 * (q.w * q.z + q.x * q.y),
            1.0 - 2.0 * (q.y * q.y + q.z * q.z)))


def body_delta(start, finish):
    dx, dy = finish[0] - start[0], finish[1] - start[1]
    c, s = math.cos(start[2]), math.sin(start[2])
    return c * dx + s * dy, -s * dx + c * dy, wrap_angle(finish[2] - start[2])


def main():
    parser = argparse.ArgumentParser(description="Execute and measure exactly one allowed primitive")
    parser.add_argument("primitive", choices=[
        "forward", "backward", "left", "right", "yaw_left", "yaw_right"])
    parser.add_argument("--profile", default="large_box_v1")
    parser.add_argument("--max-duration", type=float, default=12.0)
    parser.add_argument("--allow-backward", action="store_true")
    args = parser.parse_args(remove_ros_args(sys.argv)[1:])
    if args.primitive == "backward" and not args.allow_backward:
        parser.error("backward trial requires explicit --allow-backward")
    rclpy.init()
    node = Trial()
    signal.signal(signal.SIGINT, lambda *_: setattr(node, "interrupted", True))
    deadline = time.monotonic() + 3.0
    while node.odom is None and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    if node.odom is None:
        print("fresh /odom unavailable", file=sys.stderr); return 2
    if not node.action.wait_for_server(timeout_sec=5.0):
        print("action server unavailable", file=sys.stderr); return 2
    start = node.odom
    goal = AlignToGrasp.Goal()
    goal.profile, goal.max_duration_s = args.profile, args.max_duration
    goal.max_primitives, goal.allowed_primitive = 1, args.primitive
    goal.allow_backward = args.allow_backward
    future = node.action.send_goal_async(goal)
    while not future.done():
        rclpy.spin_once(node, timeout_sec=0.05)
    handle = future.result()
    if not handle or not handle.accepted:
        print("trial goal rejected", file=sys.stderr); return 2
    print(f"trial accepted: {args.primitive}; Ctrl+C cancels", flush=True)
    result_future, canceled = handle.get_result_async(), False
    while not result_future.done():
        rclpy.spin_once(node, timeout_sec=0.05)
        if node.interrupted and not canceled:
            handle.cancel_goal_async(); canceled = True
    # Allow the final zero/settle and one new odometry sample to arrive.
    end_wait = time.monotonic() + 0.4
    while time.monotonic() < end_wait:
        rclpy.spin_once(node, timeout_sec=0.05)
    dx, dy, dyaw = body_delta(start, node.odom)
    result = result_future.result().result
    print(f"primitive: {args.primitive}")
    print(f"measured_dx_m: {dx:.6f}")
    print(f"measured_dy_m: {dy:.6f}")
    print(f"measured_dyaw_rad: {dyaw:.6f}")
    print(f"controller_result: {result.final_state}")
    print("# Repeat 5-10 times; compute mean and standard deviation before tuning duration.")
    node.destroy_node(); rclpy.shutdown()
    return 0 if result.primitives_executed == 1 else 2


if __name__ == "__main__":
    raise SystemExit(main())
