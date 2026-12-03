#!/usr/bin/env python3
"""Save one raw aligned RGB frame for the AprilTag input-path diagnostic."""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image


class Capture(Node):
    def __init__(self, path):
        super().__init__("g1_raw_rgb_diagnostic_capture")
        self.path = path
        self.done = False
        qos = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=1,
                         reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, "/camera/aligned/color/image_raw", self.on_image, qos)

    def on_image(self, message):
        if message.encoding not in ("bgr8", "rgb8"):
            raise ValueError(f"unsupported encoding: {message.encoding}")
        array = np.frombuffer(message.data, dtype=np.uint8)
        image = array.reshape(message.height, message.step)[:, :message.width * 3]
        image = image.reshape(message.height, message.width, 3)
        if message.encoding == "rgb8":
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
        if not cv2.imwrite(str(self.path), image):
            raise RuntimeError("could not write raw RGB frame")
        stamp = message.header.stamp.sec * 1_000_000_000 + message.header.stamp.nanosec
        self.path.with_suffix(".json").write_text(json.dumps({
            "topic": "/camera/aligned/color/image_raw",
            "source_timestamp_ns": stamp,
            "host_receive_time_ns": time.time_ns(),
            "frame_id": message.header.frame_id,
            "encoding": message.encoding,
            "width": message.width, "height": message.height,
        }, indent=2) + "\n", encoding="utf-8")
        self.done = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".json").exists():
        parser.error("output already exists")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    node = Capture(args.output)
    try:
        deadline = time.monotonic() + 10.0
        while rclpy.ok() and not node.done and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.2)
        if not node.done:
            raise TimeoutError("raw color frame did not arrive")
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
