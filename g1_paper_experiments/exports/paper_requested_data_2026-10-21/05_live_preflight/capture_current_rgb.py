#!/usr/bin/env python3
"""Save one timestamped frame from the live aligned D435i color stream."""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage


class Capture(Node):
    def __init__(self, output: Path) -> None:
        super().__init__("g1_preflight_rgb_capture")
        self.output = output
        self.done = False
        self.sub = self.create_subscription(
            CompressedImage,
            "/camera/aligned/color/compressed",
            self.on_image,
            1,
        )

    def on_image(self, msg: CompressedImage) -> None:
        encoded = np.frombuffer(msg.data, dtype=np.uint8)
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if image is None:
            self.get_logger().warning("Could not decode compressed color frame")
            return
        if not cv2.imwrite(str(self.output), image):
            raise RuntimeError(f"could not write {self.output}")
        stamp_ns = int(msg.header.stamp.sec) * 1_000_000_000 + int(msg.header.stamp.nanosec)
        metadata = {
            "topic": "/camera/aligned/color/compressed",
            "source_timestamp_ns": stamp_ns,
            "frame_id": msg.header.frame_id,
            "width": int(image.shape[1]),
            "height": int(image.shape[0]),
            "capture_host_epoch_ns": time.time_ns(),
        }
        self.output.with_suffix(".json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
        self.done = True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    node = Capture(args.output)
    deadline = time.monotonic() + 10.0
    try:
        while rclpy.ok() and not node.done and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.25)
        if not node.done:
            raise TimeoutError("no compressed color frame received within 10 s")
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
