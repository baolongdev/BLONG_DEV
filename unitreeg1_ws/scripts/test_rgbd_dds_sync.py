#!/usr/bin/env python3
"""Measure temporal delivery and visualize spatial alignment of RGB-D topics."""

import argparse
from collections import OrderedDict
import json
from pathlib import Path
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage, Image


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rgb-transport", choices=("raw", "compressed"), default="raw")
    parser.add_argument("--rgb-topic")
    parser.add_argument("--depth-topic", default="/camera/aligned/depth/image_raw")
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument(
        "--output",
        default="/home/unitree/unitreeg1_ws/inspection/rgbd_dds_alignment.jpg",
    )
    args = parser.parse_args()
    args.rgb_topic = args.rgb_topic or (
        "/camera/aligned/color/image_raw" if args.rgb_transport == "raw" else
        "/camera/aligned/color/compressed"
    )
    return args


def stamp_ns(message) -> int:
    return int(message.header.stamp.sec) * 1_000_000_000 + int(message.header.stamp.nanosec)


class SyncProbe(Node):
    def __init__(self, args):
        super().__init__("rgbd_dds_sync_probe")
        qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE,
        )
        self.rgb = OrderedDict()
        self.depth = OrderedDict()
        self.records = []
        self.last_pair = None
        rgb_type = Image if args.rgb_transport == "raw" else CompressedImage
        self.create_subscription(rgb_type, args.rgb_topic, self.on_rgb, qos)
        self.create_subscription(Image, args.depth_topic, self.on_depth, qos)

    @staticmethod
    def trim(items):
        while len(items) > 60:
            items.popitem(last=False)

    def on_rgb(self, message):
        key = stamp_ns(message)
        self.rgb[key] = (time.monotonic_ns(), message)
        self.trim(self.rgb)
        self.match(key)

    def on_depth(self, message):
        key = stamp_ns(message)
        self.depth[key] = (time.monotonic_ns(), message)
        self.trim(self.depth)
        self.match(key)

    def match(self, key):
        if key not in self.rgb or key not in self.depth:
            return
        rgb_arrival, rgb = self.rgb.pop(key)
        depth_arrival, depth = self.depth.pop(key)
        self.records.append((key, (depth_arrival - rgb_arrival) / 1e6))
        self.last_pair = (rgb, depth)


def decode_pair(pair, rgb_transport):
    rgb_message, depth_message = pair
    if rgb_transport == "raw":
        encoding = rgb_message.encoding.lower()
        if encoding not in ("bgr8", "rgb8", "8uc3"):
            raise RuntimeError(f"unsupported raw RGB encoding {rgb_message.encoding!r}")
        raw_rgb = bytes(rgb_message.data)
        rows, cols, step = rgb_message.height, rgb_message.width, rgb_message.step
        if step < cols * 3 or len(raw_rgb) < rows * step:
            raise RuntimeError("invalid raw RGB dimensions or row step")
        pixels = np.ndarray(
            (rows, cols, 3), dtype=np.uint8, buffer=raw_rgb,
            strides=(step, 3, 1),
        ).copy()
        bgr = (cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
               if encoding == "rgb8" else pixels)
    else:
        encoded = np.frombuffer(bytes(rgb_message.data), dtype=np.uint8)
        bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if bgr is None:
            raise RuntimeError("could not decode RGB JPEG")
    if depth_message.encoding.lower() not in ("16uc1", "mono16"):
        raise RuntimeError(f"unsupported depth encoding {depth_message.encoding!r}")
    raw = bytes(depth_message.data)
    dtype = ">u2" if depth_message.is_bigendian else "<u2"
    depth = np.ndarray(
        (depth_message.height, depth_message.width),
        dtype=dtype,
        buffer=raw,
        strides=(depth_message.step, 2),
    ).copy()
    if bgr.shape[:2] != depth.shape:
        raise RuntimeError(f"RGB {bgr.shape[:2]} and depth {depth.shape} dimensions differ")
    return bgr, depth


def depth_edges(depth):
    valid = depth > 0
    horizontal = np.zeros(depth.shape, dtype=bool)
    vertical = np.zeros(depth.shape, dtype=bool)
    pair = valid[:, 1:] & valid[:, :-1]
    horizontal[:, 1:] = pair & (np.abs(
        depth[:, 1:].astype(np.int32) - depth[:, :-1].astype(np.int32)
    ) >= 50)
    pair = valid[1:, :] & valid[:-1, :]
    vertical[1:, :] = pair & (np.abs(
        depth[1:, :].astype(np.int32) - depth[:-1, :].astype(np.int32)
    ) >= 50)
    edges = (horizontal | vertical).astype(np.uint8) * 255
    return cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)


def best_edge_shift(bgr, depth_edge):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    rgb_edge = cv2.Canny(gray, 60, 140)
    distance = cv2.distanceTransform(255 - rgb_edge, cv2.DIST_L2, 3)
    ys, xs = np.where(depth_edge > 0)
    if len(xs) < 20:
        return None
    scores = []
    height, width = depth_edge.shape
    for dy in range(-8, 9):
        for dx in range(-8, 9):
            shifted_x = xs + dx
            shifted_y = ys + dy
            inside = (
                (shifted_x >= 0) & (shifted_x < width) &
                (shifted_y >= 0) & (shifted_y < height)
            )
            if np.count_nonzero(inside) < 20:
                continue
            score = float(np.median(distance[shifted_y[inside], shifted_x[inside]]))
            scores.append((score, dx, dy))
    return min(scores) if scores else None


def make_visualization(bgr, depth, summary):
    edges = depth_edges(depth)
    overlay = bgr.copy()
    selected = edges > 0
    overlay[selected] = (
        0.25 * overlay[selected].astype(np.float32) +
        0.75 * np.array([255, 0, 255], dtype=np.float32)
    ).astype(np.uint8)

    valid = depth > 0
    normalized = np.zeros(depth.shape, dtype=np.uint8)
    if np.any(valid):
        values = depth[valid].astype(np.float32)
        low, high = np.percentile(values, [2, 98])
        high = max(high, low + 1.0)
        normalized[valid] = np.clip(
            255.0 * (high - values) / (high - low), 0, 255
        ).astype(np.uint8)
    depth_color = cv2.applyColorMap(normalized, cv2.COLORMAP_TURBO)
    depth_color[~valid] = 0
    image = np.concatenate([overlay, depth_color], axis=1)
    cv2.rectangle(image, (0, 0), (image.shape[1], 32), (15, 15, 15), -1)
    text = (
        f"magenta: aligned-depth discontinuities | exact pairs {summary['exact_pairs']} | "
        f"depth arrival - RGB p50 {summary['arrival_skew_ms']['p50']:.1f} ms"
    )
    cv2.putText(image, text, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (245, 245, 245), 1, cv2.LINE_AA)
    return image, edges


def main():
    args = arguments()
    if args.duration <= 0:
        raise ValueError("--duration must be positive")
    rclpy.init()
    node = SyncProbe(args)
    deadline = time.monotonic() + args.duration
    try:
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        node.destroy_node()
        rclpy.shutdown()
    if not node.records or node.last_pair is None:
        raise RuntimeError("no exact-stamp RGB-D pairs arrived")

    stamps = np.asarray([record[0] for record in node.records], dtype=np.int64)
    skews = np.asarray([record[1] for record in node.records], dtype=np.float64)
    periods = np.diff(stamps).astype(np.float64) / 1e9
    bgr, depth = decode_pair(node.last_pair, args.rgb_transport)
    summary = {
        "exact_pairs": int(len(node.records)),
        "duration_s": args.duration,
        "header_stamp_delta_ms": 0.0,
        "arrival_skew_definition": "depth_callback_minus_rgb_callback",
        "arrival_skew_ms": {
            "min": float(np.min(skews)),
            "p50": float(np.percentile(skews, 50)),
            "p95": float(np.percentile(skews, 95)),
            "max": float(np.max(skews)),
        },
        "matched_rate_hz": float(1.0 / np.median(periods)) if len(periods) else 0.0,
        "shape": [int(depth.shape[1]), int(depth.shape[0])],
        "rgb_transport": args.rgb_transport,
        "valid_depth_percent": float(100.0 * np.count_nonzero(depth) / depth.size),
    }
    visualization, edges = make_visualization(bgr, depth, summary)
    shift = best_edge_shift(bgr, edges)
    if shift is not None:
        summary["edge_shift_diagnostic"] = {
            "best_depth_shift_x_px": shift[1],
            "best_depth_shift_y_px": shift[2],
            "median_rgb_edge_distance_px": shift[0],
            "warning": "scene-dependent heuristic; inspect the saved overlay",
        }
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output), visualization, [cv2.IMWRITE_JPEG_QUALITY, 94]):
        raise RuntimeError(f"could not write {output}")
    summary["output"] = str(output)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as error:
        print(f"fatal: {error}")
        raise SystemExit(2)
