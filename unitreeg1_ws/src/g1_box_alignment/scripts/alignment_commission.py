#!/usr/bin/env python3
"""Managed alignment client that restores Nav2 ownership on every exit."""

import argparse
import json
import signal
import sys
import time

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.utilities import remove_ros_args

from g1_nav_interfaces.action import AlignToBox
from g1_nav_interfaces.msg import BoxAlignmentState, SafetyStatus, VelocityMuxState
from g1_nav_interfaces.srv import (
    GetControlState,
    PrepareLocomotion,
    SetVelocitySource,
    StopMotion,
)


NAV_SAFETY_COMPONENTS = {
    "cloud_filter", "body_tf", "localization_adapter", "robot_interface",
    "velocity_guard",
}


class CommissionClient(Node):
    def __init__(self):
        super().__init__("g1_box_alignment_commission")
        self.action = ActionClient(self, AlignToBox, "/g1/box_alignment/align")
        self.stop = self.create_client(StopMotion, "/g1/robot/stop_motion")
        self.prepare = self.create_client(
            PrepareLocomotion, "/g1/robot/prepare_locomotion"
        )
        self.control = self.create_client(
            GetControlState, "/g1/robot/get_control_state"
        )
        self.mux = self.create_client(SetVelocitySource, "/g1/velocity_mux/set_source")
        self.state_subscription = self.create_subscription(
            BoxAlignmentState,
            "/g1/box_alignment/state",
            self.alignment_state,
            1,
        )
        self.mux_state_subscription = self.create_subscription(
            VelocityMuxState,
            "/g1/velocity_mux/state",
            self.on_mux_state,
            rclpy.qos.QoSProfile(
                depth=1,
                reliability=rclpy.qos.ReliabilityPolicy.RELIABLE,
                durability=rclpy.qos.DurabilityPolicy.TRANSIENT_LOCAL,
            ),
        )
        self.safety_subscription = self.create_subscription(
            SafetyStatus, "/g1/safety/status", self.on_safety, 20
        )
        self.interrupted = False
        self.last_feedback_state = None
        self.last_feedback_print = 0.0
        self.last_detail = None
        self.monitor_details = False
        self.mux_state = None
        self.safety = {}

    def on_mux_state(self, message):
        self.mux_state = message

    def on_safety(self, message):
        self.safety[message.component_name] = (
            bool(message.ready), message.reason, time.monotonic()
        )

    def alignment_state(self, message):
        if not self.monitor_details or not message.message:
            return
        detail = (message.state, message.message)
        if detail != self.last_detail:
            print(f"detail[{message.state}]={message.message}", flush=True)
            self.last_detail = detail

    def feedback(self, message):
        feedback = message.feedback
        now = time.monotonic()
        if (
            feedback.state != self.last_feedback_state
            or now - self.last_feedback_print >= 1.0
        ):
            print(
                f"state={feedback.state} face={feedback.selected_face or '-'} "
                f"distance_error={feedback.distance_error_m:.3f} "
                f"lateral_error={feedback.lateral_error_m:.3f} "
                f"yaw_error={feedback.yaw_error_rad:.3f} "
                f"cmd=({feedback.command_vx:.3f},"
                f"{feedback.command_vy:.3f},{feedback.command_wz:.3f})",
                flush=True,
            )
            # Dòng JSON riêng, KHÔNG có key "message" — để dashboard
            # (managed_motion.py's event_callback) đọc được sai số sống mà
            # không lẫn với dòng "result=..." cuối cùng (đó mới là lý do
            # thất bại/thành công thật, xem managed_motion._fallback_detail).
            print(json.dumps({
                "event": "feedback",
                "state": feedback.state,
                "face": feedback.selected_face or None,
                "distance_error_m": round(float(feedback.distance_error_m), 4),
                "lateral_error_m": round(float(feedback.lateral_error_m), 4),
                "yaw_error_rad": round(float(feedback.yaw_error_rad), 4),
            }), flush=True)
            self.last_feedback_state = feedback.state
            self.last_feedback_print = now

    def wait_future(self, future, timeout):
        deadline = time.monotonic() + timeout
        while rclpy.ok() and not future.done() and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
        return future.done()

    def latch_stop(self):
        if self.mux.wait_for_service(timeout_sec=0.5):
            request = SetVelocitySource.Request()
            request.source = "stopped"
            self.wait_future(self.mux.call_async(request), 1.0)
        if self.stop.wait_for_service(timeout_sec=0.5):
            self.wait_future(self.stop.call_async(StopMotion.Request()), 2.0)

    def request_source(self, source, timeout=1.5):
        if not self.mux.wait_for_service(timeout_sec=0.8):
            return False, "velocity mux service unavailable"
        request = SetVelocitySource.Request()
        request.source = source
        future = self.mux.call_async(request)
        if not self.wait_future(future, timeout):
            return False, f"timed out requesting mux source {source}"
        response = future.result()
        return bool(response.success), response.message

    def wait_mux(self, source, timeout=2.5):
        deadline = time.monotonic() + timeout
        while rclpy.ok() and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
            if self.mux_state and self.mux_state.active_source == source:
                if source == "stopped" and not self.mux_state.output_zero:
                    continue
                return True
        return False

    def navigation_safety_ready(self, allow_stop_latch=False):
        now = time.monotonic()
        problems = []
        for name in sorted(NAV_SAFETY_COMPONENTS):
            item = self.safety.get(name)
            if not item:
                problems.append(f"{name}=missing")
            elif now - item[2] > 0.75:
                problems.append(f"{name}=stale")
            elif not item[0] and allow_stop_latch and (
                (name == "robot_interface" and "stop_latched" in item[1]) or
                (name == "velocity_guard" and "stop_latched" in item[1])
            ):
                continue
            elif not item[0]:
                problems.append(f"{name}={item[1]}")
        return not problems, "; ".join(problems)

    def get_control_state(self):
        if not self.control.wait_for_service(timeout_sec=0.8):
            return None
        future = self.control.call_async(GetControlState.Request())
        return future.result() if self.wait_future(future, 3.5) else None

    def restore_navigation(self):
        """Bounded, zero-first cleanup used on every terminal action path.

        Always restores mux ownership. It clears a stop latch only while the
        complete navigation safety set is healthy; safety faults remain
        fail-closed and are reported to the operator.
        """
        print("cleanup: commanding zero and restoring navigation ownership", flush=True)
        ok, message = self.request_source("stopped")
        if not ok or not self.wait_mux("stopped"):
            return False, f"could not confirm stopped mux output: {message}"

        # Allow asynchronous stop_motion requested by the action server to
        # land before deciding whether the latch needs clearing.
        settle_deadline = time.monotonic() + 0.6
        while time.monotonic() < settle_deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
        state = self.get_control_state()
        safety_ok, safety_reason = self.navigation_safety_ready()
        preparable, preparable_reason = self.navigation_safety_ready(
            allow_stop_latch=True
        )
        locomotion_ready = bool(
            state and state.ready and state.owner == "ai" and
            state.fsm_id == 500 and not state.fault
        )
        if not locomotion_ready and preparable:
            if not self.prepare.wait_for_service(timeout_sec=0.8):
                return False, "prepare_locomotion unavailable while clearing stop latch"
            future = self.prepare.call_async(PrepareLocomotion.Request())
            if not self.wait_future(future, 8.0):
                return False, "prepare_locomotion timed out during cleanup"
            response = future.result()
            if not response.success:
                return False, f"prepare_locomotion failed during cleanup: {response.message}"
            locomotion_ready = True
            deadline = time.monotonic() + 3.0
            while rclpy.ok() and time.monotonic() < deadline:
                rclpy.spin_once(self, timeout_sec=0.05)
                safety_ok, safety_reason = self.navigation_safety_ready()
                if safety_ok:
                    break

        if not locomotion_ready and not preparable:
            safety_reason = preparable_reason

        ok, message = self.request_source("navigation")
        if not ok or not self.wait_mux("navigation"):
            return False, f"could not restore navigation mux source: {message}"
        if not safety_ok:
            return False, (
                "navigation source restored but locomotion remains fail-closed: "
                + safety_reason
            )
        if not locomotion_ready:
            return False, "navigation source restored but robot locomotion is not ready"
        return True, "navigation source and locomotion readiness restored"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--distance", type=float, required=True)
    parser.add_argument("--max-duration", type=float, default=8.0)
    args = parser.parse_args(remove_ros_args(args=sys.argv)[1:])

    rclpy.init()
    node = CommissionClient()

    def interrupt(_signum, _frame):
        node.interrupted = True

    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    goal_handle = None
    goal_may_be_active = False
    cleanup_required = False
    exit_code = 1
    try:
        if not node.action.wait_for_server(timeout_sec=5.0):
            raise RuntimeError("alignment action server is unavailable")
        goal = AlignToBox.Goal()
        goal.object_center_distance_m = args.distance
        goal.max_duration_s = args.max_duration
        goal_may_be_active = True
        sent = node.action.send_goal_async(goal, feedback_callback=node.feedback)
        if not node.wait_future(sent, 5.0):
            raise RuntimeError("timed out sending alignment goal")
        goal_handle = sent.result()
        if not goal_handle.accepted:
            raise RuntimeError("alignment goal was rejected")
        cleanup_required = True
        node.monitor_details = True
        print("goal accepted; Ctrl+C will cancel, stop, and restore Nav2", flush=True)
        result_future = goal_handle.get_result_async()
        while rclpy.ok() and not result_future.done() and not node.interrupted:
            rclpy.spin_once(node, timeout_sec=0.05)
        if node.interrupted:
            print("interrupt received: canceling goal", flush=True)
            node.wait_future(goal_handle.cancel_goal_async(), 1.5)
            exit_code = 130
        elif result_future.done():
            wrapped = result_future.result()
            result = wrapped.result
            print(f"result={result.final_state}: {result.message}", flush=True)
            exit_code = 0 if result.success else 2
    except Exception as error:
        print(f"commissioning client error: {error}", file=sys.stderr, flush=True)
        if goal_may_be_active:
            node.latch_stop()
    finally:
        if cleanup_required or goal_may_be_active:
            restored, detail = node.restore_navigation()
            print(f"cleanup={'OK' if restored else 'BLOCKED'}: {detail}", flush=True)
            if exit_code == 0 and not restored:
                exit_code = 3
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
