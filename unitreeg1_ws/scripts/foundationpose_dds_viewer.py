#!/usr/bin/env python3
"""Standalone OpenCV viewer/controller for FoundationPose service DDS topics."""

import argparse
from dataclasses import dataclass
import fcntl
import json
from pathlib import Path
import re
import socket
import struct
import threading
import time

import cv2
import numpy as np


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dds-domain", type=int, default=0)
    parser.add_argument("--dds-interface")
    parser.add_argument("--control-topic", default="rt/foundationpose/control")
    parser.add_argument("--status-topic", default="rt/foundationpose/status")
    parser.add_argument("--pose-topic", default="rt/foundationpose/pose")
    parser.add_argument(
        "--overlay-topic", default="rt/foundationpose/overlay/compressed"
    )
    parser.add_argument("--status-timeout", type=float, default=2.0)
    parser.add_argument("--overlay-timeout", type=float, default=2.0)
    parser.add_argument("--window-max-width", type=int, default=1200)
    parser.add_argument("--window-max-height", type=int, default=800)
    parser.add_argument(
        "--save-output", default="inspection/foundationpose_dds_view.jpg"
    )
    return parser.parse_args()


def detect_robot_interface():
    for _, name in socket.if_nameindex():
        if name == "lo":
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                packed = fcntl.ioctl(
                    sock.fileno(), 0x8915, struct.pack("256s", name[:15].encode())
                )
            address = socket.inet_ntoa(packed[20:24])
            state = Path("/sys/class/net") / name / "operstate"
            if state.read_text(encoding="ascii").strip() == "up" and address.startswith(
                "192.168.123."
            ):
                return name
        except OSError:
            continue
    raise RuntimeError("no UP interface with a 192.168.123.x robot-LAN address")


def configure_dds(domain, interface):
    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types
    import unitree_sdk2py.core.channel as unitree_channel
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize

    for name in ("ChannelConfigHasInterface", "ChannelConfigAutoDetermine"):
        value = getattr(unitree_channel, name)
        setattr(
            unitree_channel,
            name,
            re.sub(r"\s*<SharedMemory>.*?</SharedMemory>", "", value, flags=re.DOTALL),
        )
    ChannelFactoryInitialize(domain, interface)

    @dataclass
    class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
        sec: types.int32
        nanosec: types.uint32

    @dataclass
    class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
        stamp: RosTime
        frame_id: str

    @dataclass
    class StringMessage(IdlStruct, typename="std_msgs::msg::dds_::String_"):
        data: str

    @dataclass
    class CompressedImage(
        IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"
    ):
        header: Header
        format: str
        data: types.sequence[types.uint8]

    return StringMessage, CompressedImage


class FoundationPoseDdsViewer:
    def __init__(self, args):
        self.args = args
        self._lock = threading.Lock()
        self._status = None
        self._status_received = 0.0
        self._pose = None
        self._pose_received = 0.0
        self._overlay = None
        self._overlay_received = 0.0
        self._error = ""
        self._last_command_id = ""
        self._last_command = ""

        interface = args.dds_interface or detect_robot_interface()
        StringMessage, CompressedImage = configure_dds(args.dds_domain, interface)
        self.StringMessage = StringMessage
        from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber

        self.control_publisher = ChannelPublisher(args.control_topic, StringMessage)
        self.status_subscriber = ChannelSubscriber(args.status_topic, StringMessage)
        self.pose_subscriber = ChannelSubscriber(args.pose_topic, StringMessage)
        self.overlay_subscriber = ChannelSubscriber(args.overlay_topic, CompressedImage)
        self.control_publisher.Init()
        self.status_subscriber.Init(self._on_status, 1)
        self.pose_subscriber.Init(self._on_pose, 1)
        self.overlay_subscriber.Init(self._on_overlay, 1)
        self.description = "domain {}, {}".format(args.dds_domain, interface)

    def _on_status(self, message):
        try:
            value = json.loads(message.data)
            with self._lock:
                self._status = value
                self._status_received = time.monotonic()
                self._error = ""
        except Exception as exc:
            with self._lock:
                self._error = "invalid status: {}".format(exc)

    def _on_pose(self, message):
        try:
            value = json.loads(message.data)
            with self._lock:
                self._pose = value
                self._pose_received = time.monotonic()
                self._error = ""
        except Exception as exc:
            with self._lock:
                self._error = "invalid pose: {}".format(exc)

    def _on_overlay(self, message):
        try:
            encoded = np.frombuffer(bytes(message.data), dtype=np.uint8)
            image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("OpenCV could not decode {} bytes".format(encoded.size))
            with self._lock:
                self._overlay = image
                self._overlay_received = time.monotonic()
                self._error = ""
        except Exception as exc:
            with self._lock:
                self._error = "invalid overlay: {}".format(exc)

    def snapshot(self):
        with self._lock:
            return (
                dict(self._status) if self._status is not None else None,
                self._status_received,
                dict(self._pose) if self._pose is not None else None,
                self._pose_received,
                self._overlay.copy() if self._overlay is not None else None,
                self._overlay_received,
                self._error,
                self._last_command,
                self._last_command_id,
            )

    def command(self, command):
        command_id = "viewer-{}".format(time.time_ns())
        payload = json.dumps({"command": command, "command_id": command_id})
        self.control_publisher.Write(self.StringMessage(data=payload))
        with self._lock:
            self._last_command = command
            self._last_command_id = command_id

    def close(self):
        self.status_subscriber.Close()
        self.pose_subscriber.Close()
        self.overlay_subscriber.Close()
        self.control_publisher.Close()


def fit_preview(image, max_width, max_height):
    height, width = image.shape[:2]
    scales = [1.0]
    if max_width > 0:
        scales.append(max_width / width)
    if max_height > 0:
        scales.append(max_height / height)
    scale = min(scales)
    if scale >= 1.0:
        return image
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA)


def text(image, value, origin, color=(235, 235, 235), scale=0.54):
    cv2.putText(image, value, origin, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0),
                3, cv2.LINE_AA)
    cv2.putText(image, value, origin, cv2.FONT_HERSHEY_SIMPLEX, scale, color,
                1, cv2.LINE_AA)


def render(viewer, args):
    (status, status_received, pose, _pose_received, overlay, overlay_received,
     decode_error, last_command, last_command_id) = viewer.snapshot()
    now = time.monotonic()
    status_fresh = status is not None and now - status_received <= args.status_timeout
    overlay_fresh = overlay is not None and now - overlay_received <= args.overlay_timeout

    if overlay_fresh:
        canvas = overlay
    else:
        canvas = np.full((520, 960, 3), (24, 24, 24), dtype=np.uint8)
        message = "Waiting for FoundationPose DDS overlay"
        if status_fresh and status.get("session_state") in ("idle", "warm_idle"):
            message = "Models are idle — press T to start tracking"
        text(canvas, message, (35, 245), (100, 220, 255), 0.8)

    footer_height = 92
    output = np.full((canvas.shape[0] + footer_height, canvas.shape[1], 3),
                     (18, 18, 18), dtype=np.uint8)
    output[:canvas.shape[0]] = canvas
    y0 = canvas.shape[0]

    if status_fresh:
        model_state = status.get("model_state", "unknown")
        session_state = status.get("session_state", "unknown")
        pose_valid = bool(status.get("pose_valid", False))
        warning = session_state == "tracking_reset_recommended"
        color = (70, 70, 255) if warning else ((80, 240, 80) if pose_valid else (80, 210, 255))
        line = "MODEL {}   SESSION {}   POSE {}".format(
            str(model_state).upper(), str(session_state).upper(),
            "VALID" if pose_valid else "INVALID",
        )
        text(output, line, (12, y0 + 24), color, 0.58)
        confidence = status.get("yolo_confidence")
        iou = status.get("yolo_cad_iou")
        values = "YOLO {}   IoU {}".format(
            "--" if confidence is None else "{:.3f}".format(float(confidence)),
            "--" if iou is None else "{:.3f}".format(float(iou)),
        )
        if pose and pose.get("valid") and pose.get("matrix"):
            matrix = pose["matrix"]
            if len(matrix) >= 3 and all(len(row) >= 4 for row in matrix[:3]):
                values += "   XYZ [{:+.3f}, {:+.3f}, {:.3f}] m".format(
                    float(matrix[0][3]), float(matrix[1][3]), float(matrix[2][3])
                )
        text(output, values, (12, y0 + 50), (225, 225, 225), 0.52)
        error = status.get("last_error", "")
        if error:
            text(output, str(error)[:110], (12, y0 + 75), (80, 130, 255), 0.48)
    else:
        text(output, "SERVICE STATUS STALE / UNAVAILABLE", (12, y0 + 26),
             (60, 60, 255), 0.6)

    ack = status.get("last_command_id", "") if status_fresh else ""
    command_state = ""
    if last_command_id:
        command_state = " ACK" if ack == last_command_id else " WAITING"
    controls = "[T] start  [R] reset  [X] stop  [S] save  [Q] quit"
    if last_command:
        controls += "   last={}{}".format(last_command, command_state)
    text(output, controls, (max(12, output.shape[1] - 610), y0 + 75),
         (190, 190, 190), 0.46)
    if decode_error:
        text(output, decode_error[:100], (12, 28), (60, 60, 255), 0.5)
    return output


def main():
    args = arguments()
    if args.status_timeout <= 0 or args.overlay_timeout <= 0:
        raise ValueError("timeouts must be positive")
    viewer = FoundationPoseDdsViewer(args)
    window = "FoundationPose DDS viewer — T start, R reset, X stop, S save, Q quit"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    print("FoundationPose DDS viewer: {}".format(viewer.description))
    try:
        while True:
            image = render(viewer, args)
            cv2.imshow(
                window,
                fit_preview(image, args.window_max_width, args.window_max_height),
            )
            key = cv2.waitKey(20) & 0xFF
            if key in (27, ord("q")):
                break
            if key == ord("t"):
                viewer.command("start")
            elif key == ord("r"):
                viewer.command("reset")
            elif key == ord("x"):
                viewer.command("stop")
            elif key == ord("s"):
                output = Path(args.save_output).expanduser().resolve()
                output.parent.mkdir(parents=True, exist_ok=True)
                if not cv2.imwrite(str(output), image):
                    raise RuntimeError("failed to save {}".format(output))
                print("saved {}".format(output))
    finally:
        viewer.close()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print("fatal: {}".format(exc), file=__import__("sys").stderr)
        raise SystemExit(2)
