from __future__ import annotations

import math
import threading
import time

import numpy as np
import rclpy
from geometry_msgs.msg import Twist
from g1_nav_interfaces.action import AlignToGrasp
from g1_nav_interfaces.msg import SafetyStatus, VelocityMuxState
from g1_nav_interfaces.srv import GetControlState, PrepareLocomotion, SetVelocitySource
from nav_msgs.msg import Odometry
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

from .core import (
    GraspRegion, Primitive, base_object, box_planar_pose, choose_primitive,
    median_pose, parse_pose_json, parse_status_json, wrap_angle,
)


class GraspAlignmentNode(Node):
    def __init__(self):
        super().__init__("g1_grasp_alignment")
        self.group = ReentrantCallbackGroup()
        self.lock = threading.RLock()
        self.active = False
        self.pose = None
        self.pose_stamp = None
        self.pose_received = 0.0
        self.pose_sequence = 0
        self.status_valid = False
        self.status_received = 0.0
        self.odom = None
        self.odom_received = 0.0
        self.mux_state = None
        self.mux_received = 0.0
        self.guard_ready = False
        self.guard_reason = "missing"
        self.guard_received = 0.0

        p = self.declare_parameter
        self.dry_run = bool(p("dry_run", True).value)
        self.motion_enabled = bool(p("enable_motion_output", False).value)
        if self.dry_run and self.motion_enabled:
            raise ValueError("enable_motion_output cannot be true in dry-run mode")
        if not self.dry_run and not self.motion_enabled:
            raise ValueError("active mode requires enable_motion_output=true")
        self.rate_hz = self._positive("control_rate_hz", 20.0)
        self.pose_timeout = self._positive("pose_timeout_s", 0.5)
        self.status_timeout = self._positive("status_timeout_s", 0.75)
        self.odom_timeout = self._positive("odom_timeout_s", 0.35)
        self.required_observations = int(p("required_observations", 3).value)
        self.translation_jump = self._positive("max_translation_jump_m", 0.15)
        self.rotation_jump = self._positive("max_rotation_jump_rad", 0.50)
        self.xyz = tuple(p("base_to_camera_xyz", [0.0536635, 0.01753, 1.26073]).value)
        self.rpy = tuple(p("base_to_camera_rpy", [0.0, 0.8307767239493009, 0.0]).value)
        self.object_correction = float(p("object_z_correction_rad", math.pi / 2).value)
        if len(self.xyz) != 3 or len(self.rpy) != 3:
            raise ValueError("base_to_camera xyz/rpy must each contain 3 values")
        self.profile_name = str(p("profile_name", "large_box_v1").value)
        self.region = GraspRegion(
            self._positive("grasp_x_min_m", 0.42),
            self._positive("grasp_x_max_m", 0.50),
            self._positive("grasp_y_abs_max_m", 0.05),
            self._positive("grasp_yaw_abs_max_rad", math.radians(5.0)),
        )
        self.stable_time = self._positive("stable_time_s", 0.75)
        forward = self._positive("forward_command_mps", 0.12)
        backward = float(p("backward_command_mps", -0.12).value)
        lateral = self._positive("lateral_command_mps", 0.12)
        yaw = self._positive("yaw_command_radps", 0.30)
        lateral_duration = self._positive("lateral_duration_s", 0.25)
        yaw_duration = self._positive("yaw_duration_s", 0.20)
        if backward >= 0.0:
            raise ValueError("backward_command_mps must be negative")
        self.primitives = {
            "forward": Primitive("forward", vx=forward,
                                 duration=self._positive("forward_duration_s", 0.30)),
            "backward": Primitive("backward", vx=backward,
                                  duration=self._positive("backward_duration_s", 0.25)),
            "left": Primitive("left", vy=lateral,
                              duration=lateral_duration),
            "right": Primitive("right", vy=-lateral,
                               duration=lateral_duration),
            "yaw_left": Primitive("yaw_left", wz=yaw,
                                  duration=yaw_duration),
            "yaw_right": Primitive("yaw_right", wz=-yaw,
                                   duration=yaw_duration),
        }
        self.settle_time = self._positive("post_primitive_settle_s", 0.70)
        self.default_duration = self._positive("default_max_duration_s", 30.0)
        self.default_max_primitives = int(p("default_max_primitives", 12).value)
        self.max_total_translation = self._positive("max_total_translation_m", 0.60)
        self.max_total_rotation = self._positive("max_total_rotation_rad", 0.80)
        self.guard_timeout = self._positive("guard_status_timeout_s", 0.40)
        self.mux_timeout = self._positive("mux_state_timeout_s", 0.50)
        self.control_timeout = self._positive("control_state_timeout_s", 0.60)

        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, str(p("pose_topic", "/foundationpose/pose").value),
                                 self._on_pose, qos, callback_group=self.group)
        self.create_subscription(String, str(p("status_topic", "/foundationpose/status").value),
                                 self._on_status, qos, callback_group=self.group)
        self.create_subscription(Odometry, str(p("odom_topic", "/odom").value),
                                 self._on_odom, 10, callback_group=self.group)
        self.create_subscription(VelocityMuxState, "/g1/velocity_mux/state",
                                 self._on_mux, latched, callback_group=self.group)
        self.create_subscription(SafetyStatus, "/g1/safety/status",
                                 self._on_safety, 10, callback_group=self.group)
        self.command_pub = None if self.dry_run else self.create_publisher(
            Twist, "/cmd_vel_alignment", qos)
        self.mux = self.create_client(SetVelocitySource, "/g1/velocity_mux/set_source",
                                      callback_group=self.group)
        self.prepare = self.create_client(PrepareLocomotion, "/g1/robot/prepare_locomotion",
                                          callback_group=self.group)
        self.control = self.create_client(GetControlState, "/g1/robot/get_control_state",
                                          callback_group=self.group)
        self.server = ActionServer(
            self, AlignToGrasp, "/g1/grasp_alignment/align", self._execute,
            goal_callback=self._goal, cancel_callback=self._cancel,
            callback_group=self.group)
        mode = "DRY RUN (no Twist publisher)" if self.dry_run else "ACTIVE ATTENDED MOTION"
        self.get_logger().warning(f"grasp-stance controller ready: {mode}; profile={self.profile_name}")

    def _positive(self, name, default):
        value = float(self.declare_parameter(name, default).value)
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError(f"{name} must be positive and finite")
        return value

    def _on_pose(self, message):
        try:
            stamp, matrix = parse_pose_json(message.data)
            with self.lock:
                self.pose, self.pose_stamp = matrix, stamp
                self.pose_received = time.monotonic()
                self.pose_sequence += 1
        except Exception as error:
            with self.lock:
                self.pose = None
            self.get_logger().debug(f"invalid FoundationPose sample: {error}")

    def _on_status(self, message):
        try:
            _, valid = parse_status_json(message.data)
            with self.lock:
                self.status_valid = valid
                self.status_received = time.monotonic()
        except Exception:
            with self.lock:
                self.status_valid = False

    def _on_odom(self, message):
        p, q = message.pose.pose.position, message.pose.pose.orientation
        if message.header.frame_id != "odom" or message.child_frame_id != "base_footprint":
            return
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                         1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        if all(math.isfinite(v) for v in (p.x, p.y, yaw)):
            with self.lock:
                self.odom = (float(p.x), float(p.y), yaw)
                self.odom_received = time.monotonic()

    def _on_mux(self, message):
        with self.lock:
            self.mux_state = message
            self.mux_received = time.monotonic()

    def _on_safety(self, message):
        if message.component_name == "velocity_guard":
            with self.lock:
                self.guard_ready, self.guard_reason = bool(message.ready), message.reason
                self.guard_received = time.monotonic()

    def _goal(self, request):
        allowed = request.allowed_primitive or "auto"
        valid_primitives = {"auto", *self.primitives.keys()}
        with self.lock:
            invalid = self.active
        if request.profile not in ("", self.profile_name) or allowed not in valid_primitives:
            invalid = True
        if request.max_duration_s < 0.0 or request.max_duration_s > 180.0:
            invalid = True
        return GoalResponse.REJECT if invalid else GoalResponse.ACCEPT

    def _cancel(self, _goal_handle):
        return CancelResponse.ACCEPT

    def _call(self, client, request, timeout):
        if not client.wait_for_service(timeout_sec=min(timeout, 1.0)):
            return None
        future = client.call_async(request)
        deadline = time.monotonic() + timeout
        while rclpy.ok() and not future.done() and time.monotonic() < deadline:
            time.sleep(0.02)
        return future.result() if future.done() else None

    def _set_mux(self, source):
        request = SetVelocitySource.Request()
        request.source = source
        response = self._call(self.mux, request, 2.0)
        return bool(response and response.success)

    def _publish(self, primitive=None):
        if self.command_pub is None:
            return
        message = Twist()
        if primitive is not None:
            message.linear.x, message.linear.y = primitive.vx, primitive.vy
            message.angular.z = primitive.wz
        self.command_pub.publish(message)

    def _zero(self):
        if self.command_pub is None:
            return
        for _ in range(5):
            self._publish()
            try:
                time.sleep(0.02)
            except KeyboardInterrupt:
                # Continue publishing the remaining zero samples during SIGINT
                # cleanup; the executor has already stopped dispatching work.
                pass

    def _fresh_pose(self):
        now = time.monotonic()
        with self.lock:
            if self.pose is None or not self.status_valid:
                return None
            if now - self.pose_received > self.pose_timeout or now - self.status_received > self.status_timeout:
                return None
            return self.pose_sequence, self.pose.copy()

    def _observe(self, goal_handle, deadline):
        samples, last_seq, last_transform = [], None, None
        while rclpy.ok() and time.monotonic() < deadline:
            if goal_handle.is_cancel_requested:
                return None
            sample = self._fresh_pose()
            if sample and sample[0] != last_seq:
                last_seq = sample[0]
                transform = base_object(sample[1], self.xyz, self.rpy, self.object_correction)
                if last_transform is not None:
                    jump = np.linalg.norm(transform[:3, 3] - last_transform[:3, 3])
                    delta = last_transform[:3, :3].T @ transform[:3, :3]
                    angle = math.acos(float(np.clip((np.trace(delta) - 1.0) / 2.0, -1.0, 1.0)))
                    if jump > self.translation_jump or angle > self.rotation_jump:
                        samples = []
                last_transform = transform
                try:
                    samples.append(box_planar_pose(transform))
                except ValueError:
                    samples = []
                if len(samples) >= self.required_observations:
                    return median_pose(samples[-self.required_observations:])
            time.sleep(1.0 / self.rate_hz)
        return None

    def _motion_ready(self):
        now = time.monotonic()
        response = self._call(self.control, GetControlState.Request(), self.control_timeout)
        if not response or not response.ready or response.owner != "ai" or response.fsm_id != 500 or response.fault:
            return False, "robot control state is not ready/AI/FSM500/fault-free"
        with self.lock:
            if not self.odom or now - self.odom_received > self.odom_timeout:
                return False, "odometry unavailable or stale"
            if not self.guard_ready or now - self.guard_received > self.guard_timeout:
                return False, f"velocity guard unavailable/not ready: {self.guard_reason}"
            if not self.mux_state or now - self.mux_received > self.mux_timeout \
                    or self.mux_state.active_source != "alignment":
                return False, "alignment mux source is not active"
        return True, "ready"

    def _feedback(self, handle, state, pose, primitive, count, stable=0.0):
        feedback = AlignToGrasp.Feedback()
        feedback.state = state
        feedback.primitive = primitive.name if primitive else ""
        if pose:
            feedback.box_x_m, feedback.box_y_m, feedback.box_yaw_rad = pose
            feedback.x_margin_m, feedback.y_margin_m, feedback.yaw_margin_rad = self.region.margins(pose)
        feedback.stable_time_s = stable
        if primitive:
            feedback.command_vx, feedback.command_vy, feedback.command_wz = \
                primitive.vx, primitive.vy, primitive.wz
        feedback.primitives_executed = count
        handle.publish_feedback(feedback)

    def _result(self, success, state, message, pose, count):
        result = AlignToGrasp.Result()
        result.success, result.final_state, result.message = success, state, message
        result.profile, result.primitives_executed = self.profile_name, count
        if pose:
            result.final_box_x_m, result.final_box_y_m, result.final_box_yaw_rad = pose
        return result

    def _execute(self, handle):
        with self.lock:
            self.active = True
        request = handle.request
        deadline = time.monotonic() + (request.max_duration_s or self.default_duration)
        maximum = request.max_primitives if request.max_primitives > 0 else self.default_max_primitives
        allowed = request.allowed_primitive or "auto"
        count, pose = 0, None
        start_odom = None
        try:
            if not self.dry_run:
                if not self._set_mux("alignment"):
                    result = self._result(False, "FAULT", "could not acquire alignment mux", pose, count)
                    handle.abort(); return result
                self._zero()  # makes the selected mux input fresh without moving
                prepared = self._call(self.prepare, PrepareLocomotion.Request(), 8.0)
                if not prepared or not prepared.success:
                    result = self._result(False, "FAULT", "prepare_locomotion failed", pose, count)
                    handle.abort(); return result
                with self.lock:
                    start_odom = self.odom

            stable_since = None
            while rclpy.ok() and time.monotonic() < deadline:
                if handle.is_cancel_requested:
                    result = self._result(False, "CANCELED", "alignment canceled", pose, count)
                    handle.canceled(); return result
                self._feedback(handle, "OBSERVE", pose, None, count)
                pose = self._observe(handle, min(deadline, time.monotonic() + 3.0))
                if pose is None:
                    continue
                if self.region.contains(pose):
                    if stable_since is None:
                        stable_since = time.monotonic()
                    stable = time.monotonic() - stable_since
                    self._feedback(handle, "HOLD_STABLE", pose, None, count, stable)
                    self._zero()
                    if stable >= self.stable_time:
                        result = self._result(True, "ALIGNED", "box remained inside grasp region", pose, count)
                        handle.succeed(); return result
                    time.sleep(min(0.1, self.stable_time))
                    continue
                stable_since = None
                primitive = choose_primitive(pose, self.region, self.primitives, request.allow_backward)
                if primitive is None:
                    state = "TOO_CLOSE" if pose[0] < self.region.x_min else "NO_ACTION"
                    result = self._result(False, state,
                                          "no permitted primitive can enter grasp region", pose, count)
                    handle.abort(); return result
                if allowed != "auto" and primitive.name != allowed:
                    result = self._result(False, "RESTRICTED",
                                          f"next required primitive is {primitive.name}; allowed={allowed}", pose, count)
                    handle.abort(); return result
                self._feedback(handle, "DRY_RUN" if self.dry_run else "EXECUTE", pose, primitive, count)
                if self.dry_run:
                    result = self._result(False, "DRY_RUN",
                                          f"would execute primitive {primitive.name}", pose, count)
                    handle.abort(); return result
                ready, reason = self._motion_ready()
                if not ready:
                    result = self._result(False, "FAULT", reason, pose, count)
                    handle.abort(); return result
                if count >= maximum:
                    result = self._result(False, "LIMIT", "maximum primitive count reached", pose, count)
                    handle.abort(); return result
                end = time.monotonic() + primitive.duration
                while time.monotonic() < end:
                    if handle.is_cancel_requested:
                        break
                    self._publish(primitive)
                    time.sleep(1.0 / self.rate_hz)
                self._zero()
                count += 1
                self._feedback(handle, "SETTLE", pose, None, count)
                settle_end = time.monotonic() + self.settle_time
                while time.monotonic() < settle_end and not handle.is_cancel_requested:
                    self._zero()
                    time.sleep(0.05)
                with self.lock:
                    current_odom = self.odom
                if start_odom and current_odom:
                    dx, dy = current_odom[0] - start_odom[0], current_odom[1] - start_odom[1]
                    dyaw = abs(wrap_angle(current_odom[2] - start_odom[2]))
                    if math.hypot(dx, dy) > self.max_total_translation or dyaw > self.max_total_rotation:
                        result = self._result(False, "LIMIT", "total motion safety envelope reached", pose, count)
                        handle.abort(); return result
            result = self._result(False, "TIMEOUT", "alignment timed out", pose, count)
            handle.abort(); return result
        except Exception as error:
            self.get_logger().error(f"grasp alignment fault: {error}")
            result = self._result(False, "FAULT", str(error), pose, count)
            handle.abort(); return result
        finally:
            self._zero()
            if not self.dry_run:
                self._set_mux("stopped")
                self._zero()
                self._set_mux("navigation")
            with self.lock:
                self.active = False

    def destroy_node(self):
        self._zero()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = GraspAlignmentNode()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            node.destroy_node()
        except KeyboardInterrupt:
            # A second SIGINT from ros2 launch/timeout may arrive while rclpy
            # is destroying entities. The process is already fail-safe zero.
            pass
        finally:
            if rclpy.ok():
                try:
                    rclpy.shutdown()
                except KeyboardInterrupt:
                    pass
