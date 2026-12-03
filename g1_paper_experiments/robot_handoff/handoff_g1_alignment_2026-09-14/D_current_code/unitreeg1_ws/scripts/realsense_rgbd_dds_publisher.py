#!/usr/bin/env python3
"""Publish aligned RealSense RGB-D frames for the G1 perception scripts.

This is a camera-only bridge.  It publishes JPEG RGB and metric float32 depth
on Unitree DDS and never sends robot commands.  Run it with the system Python
that has ``pyrealsense2`` installed.
"""

import argparse
from dataclasses import dataclass
import re
import struct
import time

import cv2
import numpy as np
import pyrealsense2 as rs


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dds-interface", default="eth1")
    parser.add_argument("--dds-domain", type=int, default=0)
    parser.add_argument("--rgb-topic", default="rt/dashboard/camera_rgb")
    parser.add_argument("--depth-topic", default="rt/dashboard/camera_depth_raw")
    parser.add_argument("--width", type=int, default=424)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--fps", type=int, default=15)
    parser.add_argument("--jpeg-quality", type=int, default=85)
    parser.add_argument("--serial", help="RealSense serial number; default: first device")
    parser.add_argument("--max-frames", type=int, help="stop after this many published frames")
    return parser.parse_args()


def remove_unsupported_shared_memory_config(unitree_channel):
    """Make current unitree_sdk2py work with CycloneDDS 0.10."""
    for name in ("ChannelConfigHasInterface", "ChannelConfigAutoDetermine"):
        config = getattr(unitree_channel, name)
        config = re.sub(r"\s*<SharedMemory>.*?</SharedMemory>", "", config,
                        flags=re.DOTALL)
        setattr(unitree_channel, name, config)


def main():
    args = arguments()
    if args.width <= 0 or args.height <= 0 or args.fps <= 0:
        raise ValueError("width, height, and FPS must be positive")
    if not 1 <= args.jpeg_quality <= 100:
        raise ValueError("--jpeg-quality must be in [1, 100]")

    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types
    import unitree_sdk2py.core.channel as unitree_channel
    from unitree_sdk2py.core.channel import (
        ChannelFactoryInitialize, ChannelPublisher,
    )

    remove_unsupported_shared_memory_config(unitree_channel)

    @dataclass
    class CameraFrame(IdlStruct, typename="g1_dashboard.msg.dds_.CameraFrame_"):
        stream: str
        ts: types.float64
        frame_id: types.uint32
        jpeg: types.sequence[types.uint8]

    @dataclass
    class DepthRaw(IdlStruct, typename="g1_dashboard.msg.dds_.DepthRaw_"):
        ts: types.float64
        frame_id: types.uint32
        data: types.sequence[types.uint8]

    pipeline = rs.pipeline()
    config = rs.config()
    if args.serial:
        config.enable_device(args.serial)
    config.enable_stream(rs.stream.depth, args.width, args.height, rs.format.z16, args.fps)
    config.enable_stream(rs.stream.color, args.width, args.height, rs.format.rgb8, args.fps)
    profile = pipeline.start(config)
    align = rs.align(rs.stream.depth)
    depth_sensor = profile.get_device().first_depth_sensor()
    depth_scale = float(depth_sensor.get_depth_scale())

    ChannelFactoryInitialize(args.dds_domain, args.dds_interface)
    rgb_writer = ChannelPublisher(args.rgb_topic, CameraFrame)
    depth_writer = ChannelPublisher(args.depth_topic, DepthRaw)
    rgb_writer.Init()
    depth_writer.Init()

    frame_count = 0
    try:
        # Discard auto-exposure startup frames, then report aligned color intrinsics.
        for _ in range(15):
            aligned = align.process(pipeline.wait_for_frames(5000))
        intr = aligned.get_color_frame().profile.as_video_stream_profile().intrinsics
        print(
            f"Publishing {args.width}x{args.height}@{args.fps} on {args.dds_interface}; "
            f"aligned intrinsics: --fx {intr.fx:.6f} --fy {intr.fy:.6f} "
            f"--cx {intr.ppx:.6f} --cy {intr.ppy:.6f}",
            flush=True,
        )
        print(f"RGB: {args.rgb_topic} | depth: {args.depth_topic}", flush=True)

        while args.max_frames is None or frame_count < args.max_frames:
            aligned = align.process(pipeline.wait_for_frames(5000))
            depth_frame = aligned.get_depth_frame()
            color_frame = aligned.get_color_frame()
            if not depth_frame or not color_frame:
                continue
            rgb = np.asanyarray(color_frame.get_data())
            depth_m = np.asanyarray(depth_frame.get_data()).astype(np.float32) * depth_scale
            ok, encoded = cv2.imencode(
                ".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality],
            )
            if not ok:
                raise RuntimeError("OpenCV JPEG encoding failed")
            timestamp = time.time()
            frame_id = frame_count & 0xFFFFFFFF
            depth_payload = struct.pack("<HH", depth_m.shape[0], depth_m.shape[1])
            depth_payload += depth_m.astype("<f4", copy=False).tobytes()
            rgb_writer.Write(CameraFrame("rgb", timestamp, frame_id, encoded.tolist()))
            depth_writer.Write(DepthRaw(timestamp, frame_id, list(depth_payload)))
            frame_count += 1
    except KeyboardInterrupt:
        pass
    finally:
        pipeline.stop()
    print(f"Stopped after {frame_count} frames", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
