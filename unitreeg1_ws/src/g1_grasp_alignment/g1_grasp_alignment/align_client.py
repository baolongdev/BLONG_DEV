#!/usr/bin/env python3
import argparse
import signal
import sys
import time

import rclpy
from g1_nav_interfaces.action import AlignToGrasp
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.utilities import remove_ros_args


class Client(Node):
    def __init__(self):
        super().__init__("g1_grasp_alignment_client")
        self.client = ActionClient(self, AlignToGrasp, "/g1/grasp_alignment/align")
        self.interrupted = False

    def feedback(self, message):
        f = message.feedback
        print(
            f"state={f.state} primitive={f.primitive or '-'} "
            f"box=({f.box_x_m:.3f},{f.box_y_m:.3f},{f.box_yaw_rad:.3f}) "
            f"margin=({f.x_margin_m:.3f},{f.y_margin_m:.3f},{f.yaw_margin_rad:.3f}) "
            f"stable={f.stable_time_s:.2f}s count={f.primitives_executed}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Run standalone grasp-stance alignment")
    parser.add_argument("--profile", default="large_box_v1")
    parser.add_argument("--max-duration", type=float, default=30.0)
    parser.add_argument("--max-primitives", type=int, default=12)
    parser.add_argument("--allowed-primitive", default="auto")
    parser.add_argument("--allow-backward", action="store_true")
    args = parser.parse_args(remove_ros_args(sys.argv)[1:])
    rclpy.init()
    node = Client()
    signal.signal(signal.SIGINT, lambda *_: setattr(node, "interrupted", True))
    if not node.client.wait_for_server(timeout_sec=5.0):
        print("action server unavailable", file=sys.stderr); return 1
    goal = AlignToGrasp.Goal()
    goal.profile, goal.max_duration_s = args.profile, args.max_duration
    goal.max_primitives, goal.allowed_primitive = args.max_primitives, args.allowed_primitive
    goal.allow_backward = args.allow_backward
    sent = node.client.send_goal_async(goal, feedback_callback=node.feedback)
    while rclpy.ok() and not sent.done():
        rclpy.spin_once(node, timeout_sec=0.05)
    handle = sent.result()
    if not handle or not handle.accepted:
        print("goal rejected", file=sys.stderr); return 1
    print("goal accepted; Ctrl+C cancels and commands zero", flush=True)
    result_future = handle.get_result_async()
    cancel_sent = False
    while rclpy.ok() and not result_future.done():
        rclpy.spin_once(node, timeout_sec=0.05)
        if node.interrupted and not cancel_sent:
            handle.cancel_goal_async(); cancel_sent = True
    wrapped = result_future.result()
    result = wrapped.result
    print(f"result={result.final_state}: {result.message}; "
          f"box=({result.final_box_x_m:.3f},{result.final_box_y_m:.3f},"
          f"{result.final_box_yaw_rad:.3f}) primitives={result.primitives_executed}")
    node.destroy_node(); rclpy.shutdown()
    return 0 if result.success else 2


if __name__ == "__main__":
    raise SystemExit(main())
