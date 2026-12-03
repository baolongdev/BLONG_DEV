#!/usr/bin/env python3
"""Read-only, typed ROS capture for a stationary G1; publishes no commands."""

import argparse
import csv
import json
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from unitree_hg.msg import HandState, IMUState, LowState
from nav_msgs.msg import Odometry
from geometry_msgs.msg import Twist
from g1_nav_interfaces.msg import SafetyStatus
from std_msgs.msg import String


class CsvSink:
    def __init__(self, path, columns):
        self.stream = path.open("x", newline="", encoding="utf-8")
        self.writer = csv.DictWriter(self.stream, fieldnames=columns)
        self.writer.writeheader()
        self.rows = 0

    def write(self, row):
        self.writer.writerow(row)
        self.rows += 1

    def close(self):
        self.stream.flush()
        self.stream.close()


def imu_row(stamp_ns, source, tick, imu):
    return {
        "host_receive_time_ns": stamp_ns,
        "source": source,
        "tick": tick,
        "roll_rad": imu.rpy[0], "pitch_rad": imu.rpy[1], "yaw_rad": imu.rpy[2],
        "quat_x": imu.quaternion[0], "quat_y": imu.quaternion[1],
        "quat_z": imu.quaternion[2], "quat_w": imu.quaternion[3],
        "gyro_x": imu.gyroscope[0], "gyro_y": imu.gyroscope[1], "gyro_z": imu.gyroscope[2],
        "accel_x": imu.accelerometer[0], "accel_y": imu.accelerometer[1], "accel_z": imu.accelerometer[2],
        "temperature": imu.temperature,
    }


class StaticFeedbackRecorder(Node):
    def __init__(self, outdir, sample_period_s):
        super().__init__("read_only_static_feedback_capture")
        self.sample_period_ns = int(sample_period_s * 1e9)
        self.last_sample = {}
        self.sinks = {
            "lowstate_imu": CsvSink(outdir / "lowstate_imu.csv", [
                "host_receive_time_ns", "source", "tick", "roll_rad", "pitch_rad", "yaw_rad",
                "quat_x", "quat_y", "quat_z", "quat_w", "gyro_x", "gyro_y", "gyro_z",
                "accel_x", "accel_y", "accel_z", "temperature"]),
            "lowstate_motors": CsvSink(outdir / "lowstate_motors.csv", [
                "host_receive_time_ns", "tick", "joint_index", "mode", "q_rad", "dq_rad_s",
                "ddq_rad_s2", "tau_est", "temperature_0", "temperature_1", "voltage"]),
            "secondary_imu": CsvSink(outdir / "secondary_imu.csv", [
                "host_receive_time_ns", "source", "tick", "roll_rad", "pitch_rad", "yaw_rad",
                "quat_x", "quat_y", "quat_z", "quat_w", "gyro_x", "gyro_y", "gyro_z",
                "accel_x", "accel_y", "accel_z", "temperature"]),
            "dex3_motors": CsvSink(outdir / "dex3_motors.csv", [
                "host_receive_time_ns", "side", "motor_index", "q_rad", "dq_rad_s",
                "ddq_rad_s2", "tau_est", "mode", "motorstate"]),
            "dog_odom": CsvSink(outdir / "dog_odom.csv", [
                "host_receive_time_ns", "source_stamp_ns", "x_m", "y_m", "z_m",
                "qx", "qy", "qz", "qw", "vx_m_s", "vy_m_s", "wz_rad_s"]),
            "cmd_vel": CsvSink(outdir / "cmd_vel_safe.csv", [
                "host_receive_time_ns", "vx_m_s", "vy_m_s", "wz_rad_s"]),
            "safety": CsvSink(outdir / "safety_status.csv", [
                "host_receive_time_ns", "source_stamp_ns", "component_name", "ready",
                "reason_code", "reason", "geometry_contract_version"]),
            "fp_status": CsvSink(outdir / "foundationpose_status.csv", [
                "host_receive_time_ns", "payload_json"]),
            "fp_pose": CsvSink(outdir / "foundationpose_pose.csv", [
                "host_receive_time_ns", "source_frame_time_ns", "valid", "payload_json"]),
        }
        qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST, depth=100,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE,
        )
        self.create_subscription(LowState, "/lf/lowstate", self.on_lowstate, qos)
        self.create_subscription(IMUState, "/lf/secondary_imu", self.on_secondary_imu, qos)
        self.create_subscription(HandState, "/lf/dex3/left/state", lambda m: self.on_hand("left", m), qos)
        self.create_subscription(HandState, "/lf/dex3/right/state", lambda m: self.on_hand("right", m), qos)
        self.create_subscription(Odometry, "/dog_odom", self.on_odom, qos)
        self.create_subscription(Twist, "/cmd_vel_safe", self.on_cmd, qos)
        self.create_subscription(SafetyStatus, "/g1/safety/status", self.on_safety, qos)
        self.create_subscription(String, "/foundationpose/status", self.on_fp_status, qos)
        self.create_subscription(String, "/foundationpose/pose", self.on_fp_pose, qos)

    def allowed(self, topic):
        now = time.time_ns()
        previous = self.last_sample.get(topic, 0)
        if now - previous < self.sample_period_ns:
            return None
        self.last_sample[topic] = now
        return now

    def on_lowstate(self, msg):
        now = self.allowed("lowstate")
        if now is None:
            return
        self.sinks["lowstate_imu"].write(imu_row(now, "/lf/lowstate", msg.tick, msg.imu_state))
        for index, motor in enumerate(msg.motor_state):
            temp = list(motor.temperature)
            self.sinks["lowstate_motors"].write({
                "host_receive_time_ns": now, "tick": msg.tick, "joint_index": index,
                "mode": motor.mode, "q_rad": motor.q, "dq_rad_s": motor.dq,
                "ddq_rad_s2": motor.ddq, "tau_est": motor.tau_est,
                "temperature_0": temp[0] if len(temp) > 0 else "",
                "temperature_1": temp[1] if len(temp) > 1 else "", "voltage": motor.vol,
            })

    def on_secondary_imu(self, msg):
        now = self.allowed("secondary_imu")
        if now is not None:
            self.sinks["secondary_imu"].write(imu_row(now, "/lf/secondary_imu", "", msg))

    def on_hand(self, side, msg):
        now = self.allowed("dex3_" + side)
        if now is None:
            return
        for index, motor in enumerate(msg.motor_state):
            self.sinks["dex3_motors"].write({
                "host_receive_time_ns": now, "side": side, "motor_index": index,
                "q_rad": motor.q, "dq_rad_s": motor.dq, "ddq_rad_s2": motor.ddq,
                "tau_est": motor.tau_est, "mode": motor.mode, "motorstate": motor.motorstate,
            })

    def on_odom(self, msg):
        now = self.allowed("dog_odom")
        if now is None:
            return
        p, q, v, w = msg.pose.pose.position, msg.pose.pose.orientation, msg.twist.twist.linear, msg.twist.twist.angular
        stamp = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        self.sinks["dog_odom"].write({
            "host_receive_time_ns": now, "source_stamp_ns": stamp,
            "x_m": p.x, "y_m": p.y, "z_m": p.z, "qx": q.x, "qy": q.y,
            "qz": q.z, "qw": q.w, "vx_m_s": v.x, "vy_m_s": v.y, "wz_rad_s": w.z,
        })

    def on_cmd(self, msg):
        now = self.allowed("cmd_vel")
        if now is not None:
            self.sinks["cmd_vel"].write({
                "host_receive_time_ns": now, "vx_m_s": msg.linear.x,
                "vy_m_s": msg.linear.y, "wz_rad_s": msg.angular.z,
            })

    def on_safety(self, msg):
        now = self.allowed("safety")
        if now is None:
            return
        stamp = msg.stamp.sec * 1_000_000_000 + msg.stamp.nanosec
        self.sinks["safety"].write({
            "host_receive_time_ns": now, "source_stamp_ns": stamp,
            "component_name": msg.component_name, "ready": msg.ready,
            "reason_code": msg.reason_code, "reason": msg.reason,
            "geometry_contract_version": msg.geometry_contract_version,
        })

    def on_fp_status(self, msg):
        now = self.allowed("fp_status")
        if now is not None:
            self.sinks["fp_status"].write({"host_receive_time_ns": now, "payload_json": msg.data})

    def on_fp_pose(self, msg):
        now = self.allowed("fp_pose")
        if now is None:
            return
        try:
            payload = json.loads(msg.data)
            source = payload.get("diagnostic", {}).get("rgb_source_frame_id", "")
            valid = payload.get("valid", "")
        except (TypeError, ValueError):
            payload, source, valid = {}, "", ""
        self.sinks["fp_pose"].write({
            "host_receive_time_ns": now, "source_frame_time_ns": source,
            "valid": valid, "payload_json": json.dumps(payload, separators=(",", ":")),
        })

    def close(self):
        for sink in self.sinks.values():
            sink.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=15.0)
    parser.add_argument("--sample-period-ms", type=float, default=50.0)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    if args.duration <= 0 or args.sample_period_ms <= 0:
        parser.error("duration and sample period must be positive")
    args.outdir.mkdir(parents=True, exist_ok=True)
    if any(args.outdir.iterdir()):
        parser.error(f"output directory is not empty: {args.outdir}")

    started_wall_ns = time.time_ns()
    started_mono = time.monotonic()
    rclpy.init()
    node = StaticFeedbackRecorder(args.outdir, args.sample_period_ms / 1000.0)
    try:
        end_time = started_mono + args.duration
        while rclpy.ok() and time.monotonic() < end_time:
            rclpy.spin_once(node, timeout_sec=min(0.05, end_time - time.monotonic()))
    finally:
        node.close()
        rclpy.shutdown()
    ended_wall_ns = time.time_ns()
    summary = {
        "capture_type": "read_only_stationary_robot_feedback",
        "no_robot_or_arm_commands_published": True,
        "requested_duration_s": args.duration,
        "actual_duration_s": (ended_wall_ns - started_wall_ns) / 1e9,
        "sample_period_ms": args.sample_period_ms,
        "host_start_time_ns": started_wall_ns,
        "host_end_time_ns": ended_wall_ns,
        "sampled_rows_by_file": {name + ".csv": sink.rows for name, sink in node.sinks.items()},
        "topics": [
            "/lf/lowstate", "/lf/secondary_imu", "/lf/dex3/left/state", "/lf/dex3/right/state",
            "/dog_odom", "/cmd_vel_safe", "/g1/safety/status",
            "/foundationpose/status", "/foundationpose/pose",
        ],
        "timestamp_note": "host receive timestamps are UNIX wall time; LowState tick is preserved. Confirm host/source clock alignment before precise cross-device latency claims.",
        "limitations": [
            "This is a short static feedback capture, not an approach or grasp trial.",
            "Motor array indices are preserved as reported; no joint-name map is inferred here.",
            "Samples are thinned to the requested receive-time period and are not independent trials.",
        ],
    }
    (args.outdir / "capture_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
