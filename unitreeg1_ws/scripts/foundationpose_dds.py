#!/usr/bin/env python3
"""Estimate and track one CAD object's 6D pose from aligned RealSense DDS RGB-D.

The first frame needs an object mask.  Supply ``--mask``/``--roi``, select an
interactive rectangle, or use ``--init-source yoloe`` for automatic carton
segmentation.  FoundationPose then tracks the object in later frames.
The reported 4x4 transform is ``camera_T_object`` (object mesh coordinates to
the camera optical frame: +X right, +Y down, +Z forward).

By default this consumes the standard ROS 2 wire topics published by the
subscriber-aware ``realsense_rgbd_service`` and obtains calibrated intrinsics
from CameraInfo.  ``--dds-schema legacy-dashboard`` remains available during
migration.  This program only estimates pose and never commands the robot.
"""

import argparse
from collections import OrderedDict
import contextlib
import json
import logging
import math
import os
from pathlib import Path
import re
import signal
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

from foundationpose_tracking import (
    HealthConfig, HealthObservation, TrackingState, TrackingStateMachine,
    pose_delta, pose_geometry_valid,
)


# Replace this placeholder or pass --mesh on the command line.
DEFAULT_MESH = "/path/to/your/object_model.obj"
FOUNDATIONPOSE_DIR = Path(__file__).resolve().parents[1] / "third_party" / "FoundationPose"
MANUAL_RESET_REQUESTED = threading.Event()
SERVICE_START_REQUESTED = threading.Event()
SERVICE_STOP_REQUESTED = threading.Event()
_QUIET_STDOUT = None


@contextlib.contextmanager
def quiet_foundationpose_logs(enabled: bool):
    """Suppress extremely verbose per-iteration library prints in production.

    FoundationPose prints render/warp/forward progress even with ``debug=0``;
    under systemd that becomes dozens of journal writes per tracked frame.
    Exceptions still propagate normally. Debug/interactive runs retain logs.
    """
    global _QUIET_STDOUT
    if not enabled:
        yield
        return
    if _QUIET_STDOUT is None:
        _QUIET_STDOUT = open(os.devnull, "w", encoding="utf-8")
    # FoundationPose mixes plain print() and logging (stderr), so redirect both
    # only for the synchronous inference call. Exceptions remain visible after
    # they leave this context and are handled by the worker lifecycle code.
    previous_logging_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with contextlib.redirect_stdout(_QUIET_STDOUT), contextlib.redirect_stderr(_QUIET_STDOUT):
            yield
    finally:
        logging.disable(previous_logging_disable)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mesh", default=DEFAULT_MESH,
                        help="CAD mesh (.obj/.ply/.stl); vertices must be in metres")
    parser.add_argument("--mesh-scale", type=float, default=1.0,
                        help="multiply mesh vertices by this (millimetres -> metres: 0.001)")
    parser.add_argument("--dds-schema", choices=("ros2", "legacy-dashboard"),
                        default="ros2", help="DDS wire schema to consume")
    parser.add_argument(
        "--rgb-transport", choices=("raw", "compressed"), default="compressed",
        help="ROS 2 RGB transport; raw bgr8 bypasses JPEG encoding and decoding",
    )
    parser.add_argument("--rgb-topic", help="DDS wire topic (default follows --dds-schema)")
    parser.add_argument("--depth-topic", help="DDS wire topic (default follows --dds-schema)")
    parser.add_argument("--camera-info-topic", default="rt/camera/aligned/camera_info")
    parser.add_argument("--dds-interface", help="robot LAN interface; auto-detected")
    parser.add_argument("--dds-domain", type=int, default=0)
    parser.add_argument("--startup-timeout-ms", type=int, default=5000)
    parser.add_argument("--sync-tolerance", type=float, default=0.15,
                        help="maximum RGB/depth timestamp separation [s]")
    parser.add_argument("--horizontal-fov-deg", type=float, default=87.0)
    parser.add_argument("--vertical-fov-deg", type=float, default=58.0)
    parser.add_argument("--fx", type=float, help="focal X in depth-grid pixels")
    parser.add_argument("--fy", type=float, help="focal Y in depth-grid pixels")
    parser.add_argument("--cx", type=float, help="principal X in depth-grid pixels")
    parser.add_argument("--cy", type=float, help="principal Y in depth-grid pixels")
    parser.add_argument("--rgb-crop",
                        help="RGB crop x,y,width,height before resizing to depth; default: centre crop")
    parser.add_argument("--mask", help="initial object mask image; nonzero means object")
    parser.add_argument("--roi", help="initial object rectangle x,y,width,height in depth pixels")
    parser.add_argument("--init-source", choices=("manual", "yoloe"), default="manual",
                        help="initial mask source; manual preserves --mask/--roi behavior")
    parser.add_argument("--detector-backend", choices=("yoloe", "finetuned-yolo"),
                        default="yoloe")
    parser.add_argument("--detector-model", help="fine-tuned YOLO segmentation .pt")
    parser.add_argument("--detector-class-id", type=int,
                        help="target class ID; default selects strongest detection")
    parser.add_argument("--detector-image-size", type=int, default=640)
    parser.add_argument("--detector-confidence", type=float, default=0.25)
    parser.add_argument("--yoloe-profile", choices=("fast", "balanced", "accurate"),
                        default="fast")
    parser.add_argument("--yoloe-prompt-mode", choices=("prompt-free", "text"),
                        default="prompt-free")
    parser.add_argument(
        "--yoloe-prompt-free-labels",
        default=("box,carton,cardboard,package,parcel,crate,shipping container,"
                 "gift wrap,gift card,product"),
        help="comma-separated prompt-free label substrings accepted as carton",
    )
    parser.add_argument("--yoloe-model", help="override YOLOE .pt path or official filename")
    parser.add_argument(
        "--yoloe-model-dir",
        default=str(Path(__file__).resolve().parents[1] /
                    "third_party/carton-scene-segmentation/models"),
    )
    parser.add_argument("--yoloe-device", default="0")
    parser.add_argument("--yoloe-acquire-timeout", type=float, default=20.0,
                        help="seconds to wait for a fresh valid carton mask")
    parser.add_argument("--yoloe-validation-iou", type=float, default=0.25,
                        help="minimum YOLO/CAD-mask IoU; 0 disables validation")
    parser.add_argument("--yoloe-reacquire-count", type=int, default=3,
                        help="consecutive poor fresh YOLO checks before reset is recommended")
    parser.add_argument(
        "--yoloe-reacquire-distance", type=float, default=0.20,
        help=("recommend manual reset when the YOLO+depth centroid moves this far "
              "from its last observed centroid while detection was absent [m]"),
    )
    parser.add_argument(
        "--pipeline-rate-hz", type=float, default=3.0,
        help="YOLOE, pose inference, and annotation worker rate [Hz]",
    )
    parser.add_argument("--tracking-policy", choices=("yolo-gated", "resilient"),
                        default="yolo-gated")
    parser.add_argument("--yolo-watchdog-rate-hz", type=float, default=1.0)
    parser.add_argument("--yolo-degraded-rate-hz", type=float, default=2.0)
    parser.add_argument("--yolo-reacquire-rate-hz", type=float, default=3.0)
    parser.add_argument("--yolo-mask-display-max-age", type=float, default=1.0,
                        help="retain latest fresh detector mask in overlays for this many seconds")
    parser.add_argument("--health-fail-count", type=int, default=3)
    parser.add_argument("--health-recover-count", type=int, default=2)
    parser.add_argument("--reacquire-confirm-count", type=int, default=3)
    parser.add_argument("--out-of-view-visible-fraction", type=float, default=0.10)
    parser.add_argument("--min-projected-depth-coverage", type=float, default=0.20)
    parser.add_argument("--max-translation-speed", type=float, default=1.5)
    parser.add_argument("--max-rotation-speed-deg", type=float, default=360.0)
    parser.add_argument("--degraded-pose-valid", action="store_true")
    parser.add_argument("--min-depth", type=float, default=0.15)
    parser.add_argument("--max-depth", type=float, default=2.0)
    parser.add_argument("--register-iters", type=int, default=3)
    parser.add_argument("--track-iters", type=int, default=4)
    parser.add_argument("--display-scale", type=int, default=10)
    parser.add_argument(
        "--window-max-width", type=int, default=900,
        help="fit the live OpenCV preview to this width; 0 keeps its native width",
    )
    parser.add_argument(
        "--window-max-height", type=int, default=700,
        help="fit the live OpenCV preview to this height; 0 keeps its native height",
    )
    parser.add_argument("--no-depth-panel", action="store_true",
                        help="show only the RGB pose overlay, without the depth panel")
    parser.add_argument("--no-pose-mask", action="store_true",
                        help="disable the live projected-CAD silhouette overlay")
    parser.add_argument("--pose-mask-alpha", type=float, default=0.28,
                        help="opacity of the projected-CAD mask, from 0 to 1")
    parser.add_argument("--headless", action="store_true",
                        help="requires --mask/--roi or YOLOE init; do not open an OpenCV window")
    parser.add_argument("--inspect-only", action="store_true",
                        help="print one decoded RGB-D sample without loading FoundationPose")
    parser.add_argument(
        "--inspect-output",
        default=str(FOUNDATIONPOSE_DIR / "debug_dds/camera_preview.jpg"),
        help="RGB/depth preview written by --inspect-only",
    )
    parser.add_argument("--debug", type=int, default=1)
    parser.add_argument("--debug-dir", default=str(FOUNDATIONPOSE_DIR / "debug_dds"))
    parser.add_argument("--pose-output", default=str(FOUNDATIONPOSE_DIR / "debug_dds/latest_pose.txt"),
                        help="file overwritten with the latest 4x4 camera_T_object")
    parser.add_argument(
        "--visualization-output",
        default=str(FOUNDATIONPOSE_DIR / "debug_dds/latest_overlay.jpg"),
        help="JPEG overwritten with the latest annotated RGB/depth dashboard",
    )
    parser.add_argument(
        "--no-visualization", action="store_true",
        help=("skip building/encoding the diagnostic JPEG; pose, bbox, contour "
              "and health diagnostics are still produced"),
    )
    parser.add_argument(
        "--diagnostic-output",
        default=str(FOUNDATIONPOSE_DIR / "debug_dds/latest_status.json"),
        help="atomic JSON pipeline validity/reset diagnostic",
    )
    parser.add_argument("--max-frames", type=int,
                        help="stop after this many estimated frames (useful for tests)")
    parser.add_argument("--print-period", type=float, default=0.25)
    parser.add_argument(
        "--service-worker", action="store_true",
        help="preload models and wait for supervisor signals between tracking sessions",
    )
    parser.add_argument(
        "--lifecycle-output", default="/tmp/foundationpose-worker-lifecycle.json",
        help="atomic worker lifecycle JSON used by the service supervisor",
    )
    args = parser.parse_args()
    if args.dds_schema == "ros2":
        default_rgb_topic = (
            "rt/camera/aligned/color/image_raw" if args.rgb_transport == "raw" else
            "rt/camera/aligned/color/compressed"
        )
        args.rgb_topic = args.rgb_topic or default_rgb_topic
        args.depth_topic = args.depth_topic or "rt/camera/aligned/depth/image_raw"
    else:
        args.rgb_topic = args.rgb_topic or "rt/dashboard/camera_rgb"
        args.depth_topic = args.depth_topic or "rt/dashboard/camera_depth_raw"
    return args


def detect_robot_interface() -> str:
    """Find the UP interface carrying Unitree's 192.168.123.x LAN."""
    import fcntl

    for _, name in socket.if_nameindex():
        if name == "lo":
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                packed = fcntl.ioctl(
                    sock.fileno(), 0x8915, struct.pack("256s", name[:15].encode())
                )
            address = socket.inet_ntoa(packed[20:24])
            with open(f"/sys/class/net/{name}/operstate", encoding="ascii") as state:
                if state.read().strip() == "up" and address.startswith("192.168.123."):
                    return name
        except OSError:
            continue
    raise RuntimeError("no UP interface with a 192.168.123.x robot-LAN address")


class DdsRgbdSource:
    """Decode either standard ROS 2 aligned RGB-D or legacy dashboard DDS."""

    def __init__(self, args: argparse.Namespace):
        try:
            from cyclonedds.idl import IdlStruct
            import cyclonedds.idl.types as types
            import unitree_sdk2py.core.channel as unitree_channel
            from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        except ImportError as exc:
            raise RuntimeError(f"DDS input needs cyclonedds and unitree_sdk2py: {exc}") from exc

        # unitree_sdk2py releases aimed at newer CycloneDDS add a SharedMemory
        # XML element.  CycloneDDS 0.10 (the Python-3.8-compatible JetPack 5
        # build) rejects that optional element, so remove it locally before the
        # SDK creates its domain.  Network DDS behavior is unchanged.
        for config_name in ("ChannelConfigHasInterface", "ChannelConfigAutoDetermine"):
            config = getattr(unitree_channel, config_name)
            config = re.sub(r"\s*<SharedMemory>.*?</SharedMemory>", "", config,
                            flags=re.DOTALL)
            setattr(unitree_channel, config_name, config)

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

        @dataclass
        class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
            sec: types.int32
            nanosec: types.uint32

        @dataclass
        class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
            stamp: RosTime
            frame_id: str

        @dataclass
        class CompressedImage(
            IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"
        ):
            header: Header
            format: str
            data: types.sequence[types.uint8]

        @dataclass
        class Image(IdlStruct, typename="sensor_msgs::msg::dds_::Image_"):
            header: Header
            height: types.uint32
            width: types.uint32
            encoding: str
            is_bigendian: types.uint8
            step: types.uint32
            data: types.sequence[types.uint8]

        @dataclass
        class RegionOfInterest(
            IdlStruct, typename="sensor_msgs::msg::dds_::RegionOfInterest_"
        ):
            x_offset: types.uint32
            y_offset: types.uint32
            height: types.uint32
            width: types.uint32
            do_rectify: bool

        @dataclass
        class CameraInfo(IdlStruct, typename="sensor_msgs::msg::dds_::CameraInfo_"):
            header: Header
            height: types.uint32
            width: types.uint32
            distortion_model: str
            d: types.sequence[types.float64]
            k: types.array[types.float64, 9]
            r: types.array[types.float64, 9]
            p: types.array[types.float64, 12]
            binning_x: types.uint32
            binning_y: types.uint32
            roi: RegionOfInterest

        self._lock = threading.Lock()
        self._event = threading.Event()
        self._rgb = None
        self._depth = None
        self._rgb_buffer = OrderedDict()
        self._depth_buffer = OrderedDict()
        self._camera_info = None
        self._error = None
        self._last_depth_id = None
        self._schema = args.dds_schema
        self._rgb_transport = args.rgb_transport
        interface = args.dds_interface or detect_robot_interface()
        ChannelFactoryInitialize(args.dds_domain, interface)
        if args.dds_schema == "ros2":
            rgb_type = Image if args.rgb_transport == "raw" else CompressedImage
            self._rgb_sub = ChannelSubscriber(args.rgb_topic, rgb_type)
            self._depth_sub = ChannelSubscriber(args.depth_topic, Image)
            self._info_sub = ChannelSubscriber(args.camera_info_topic, CameraInfo)
        else:
            self._rgb_sub = ChannelSubscriber(args.rgb_topic, CameraFrame)
            self._depth_sub = ChannelSubscriber(args.depth_topic, DepthRaw)
            self._info_sub = None
        self._rgb_sub.Init(self._on_rgb, 1)
        self._depth_sub.Init(self._on_depth, 1)
        if self._info_sub is not None:
            self._info_sub.Init(self._on_camera_info, 1)
        self.description = (
            f"{args.rgb_topic} + {args.depth_topic} ({args.dds_schema}), "
            f"domain {args.dds_domain}, {interface}"
        )

    def _set_error(self, text: str) -> None:
        with self._lock:
            self._error = text
        self._event.set()

    def _on_rgb(self, message) -> None:
        try:
            if self._schema == "ros2":
                stamp = message.header.stamp
                timestamp = float(stamp.sec) + float(stamp.nanosec) * 1e-9
                frame_id = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
                if self._rgb_transport == "raw":
                    rows = int(message.height)
                    cols = int(message.width)
                    step = int(message.step)
                    encoding = message.encoding.lower()
                    raw = bytes(message.data)
                    if encoding not in ("bgr8", "rgb8", "8uc3"):
                        raise ValueError(f"unsupported raw RGB encoding {message.encoding!r}")
                    if rows <= 0 or cols <= 0 or step < cols * 3 or len(raw) < rows * step:
                        raise ValueError(
                            f"raw RGB payload is {len(raw)} bytes; expected at least "
                            f"{rows * step} for {cols}x{rows}"
                        )
                    pixels = np.ndarray(
                        (rows, cols, 3), dtype=np.uint8, buffer=raw,
                        strides=(step, 3, 1),
                    ).copy()
                    rgb = (cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB)
                           if encoding in ("bgr8", "8uc3") else pixels)
                else:
                    if ("jpeg" not in message.format.lower() and
                            "jpg" not in message.format.lower()):
                        raise ValueError(f"unsupported compressed format {message.format!r}")
                    encoded = np.frombuffer(bytes(message.data), dtype=np.uint8)
                    bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
                    if bgr is None:
                        raise ValueError(f"OpenCV could not decode {len(encoded)} RGB bytes")
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            else:
                payload = message.jpeg
                timestamp = float(message.ts)
                frame_id = int(message.frame_id)
                encoded = np.frombuffer(bytes(payload), dtype=np.uint8)
                bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
                if bgr is None:
                    raise ValueError(f"OpenCV could not decode {len(encoded)} RGB bytes")
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            with self._lock:
                self._rgb = (frame_id, timestamp, rgb)
                if self._schema == "ros2":
                    self._rgb_buffer[frame_id] = self._rgb
                    while len(self._rgb_buffer) > 30:
                        self._rgb_buffer.popitem(last=False)
                self._error = None
            self._event.set()
        except Exception as exc:
            self._set_error(f"invalid CameraFrame: {exc}")

    def _on_depth(self, message) -> None:
        try:
            raw = bytes(message.data)
            if self._schema == "ros2":
                rows, cols, step = int(message.height), int(message.width), int(message.step)
                if message.encoding.lower() not in ("16uc1", "mono16"):
                    raise ValueError(f"unsupported depth encoding {message.encoding!r}")
                if rows <= 0 or cols <= 0 or step < cols * 2 or len(raw) < rows * step:
                    raise ValueError(
                        f"payload is {len(raw)} bytes; expected at least {rows * step} "
                        f"for {cols}x{rows}, step {step}"
                    )
                dtype = ">u2" if message.is_bigendian else "<u2"
                depth_mm = np.ndarray(
                    (rows, cols), dtype=dtype, buffer=raw, strides=(step, 2)
                )
                depth = depth_mm.astype(np.float32) * 0.001
                stamp = message.header.stamp
                timestamp = float(stamp.sec) + float(stamp.nanosec) * 1e-9
                frame_id = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
            else:
                if len(raw) < 4:
                    raise ValueError(f"payload is only {len(raw)} bytes")
                rows, cols = (int(v) for v in np.frombuffer(raw, dtype="<u2", count=2))
                expected = 4 + rows * cols * 4
                if rows <= 0 or cols <= 0 or len(raw) != expected:
                    raise ValueError(
                        f"payload is {len(raw)} bytes; expected {expected} for {rows}x{cols}"
                    )
                depth = np.frombuffer(raw, dtype="<f4", count=rows * cols, offset=4)
                depth = depth.reshape(rows, cols).copy()
                timestamp = float(message.ts)
                frame_id = int(message.frame_id)
            with self._lock:
                self._depth = (frame_id, timestamp, depth)
                if self._schema == "ros2":
                    self._depth_buffer[frame_id] = self._depth
                    while len(self._depth_buffer) > 30:
                        self._depth_buffer.popitem(last=False)
                self._error = None
            self._event.set()
        except Exception as exc:
            self._set_error(f"invalid depth image: {exc}")

    def _on_camera_info(self, message) -> None:
        try:
            K = np.asarray(message.k, dtype=np.float64).reshape(3, 3)
            shape = (int(message.height), int(message.width))
            if shape[0] <= 0 or shape[1] <= 0 or K[0, 0] <= 0 or K[1, 1] <= 0:
                raise ValueError("CameraInfo contains invalid dimensions or focal lengths")
            with self._lock:
                self._camera_info = (K, shape)
                self._error = None
            self._event.set()
        except Exception as exc:
            self._set_error(f"invalid CameraInfo: {exc}")

    def read_camera_matrix(self, shape: Tuple[int, int], timeout_ms: int) -> Optional[np.ndarray]:
        if self._info_sub is None:
            return None
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            with self._lock:
                item, error = self._camera_info, self._error
            if error:
                raise RuntimeError(error)
            if item is not None:
                K, calibrated_shape = item
                if calibrated_shape != shape:
                    raise RuntimeError(
                        f"CameraInfo is {calibrated_shape[1]}x{calibrated_shape[0]}, "
                        f"but aligned depth is {shape[1]}x{shape[0]}"
                    )
                return K.copy()
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._event.wait(remaining):
                raise RuntimeError("CameraInfo topic did not arrive")
            self._event.clear()

    def read(self, timeout_ms: int, sync_tolerance: float):
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            with self._lock:
                error, rgb_item, depth_item = self._error, self._rgb, self._depth
                if self._schema == "ros2" and error is None:
                    common = self._rgb_buffer.keys() & self._depth_buffer.keys()
                    candidates = [
                        key for key in common if key != self._last_depth_id
                    ]
                    if candidates:
                        key = max(candidates)
                        rgb_item = self._rgb_buffer[key]
                        depth_item = self._depth_buffer[key]
                        self._last_depth_id = key
                        for old_key in list(self._rgb_buffer):
                            if old_key <= key:
                                self._rgb_buffer.pop(old_key, None)
                        for old_key in list(self._depth_buffer):
                            if old_key <= key:
                                self._depth_buffer.pop(old_key, None)
                        return rgb_item, depth_item, 0.0
            if error:
                raise RuntimeError(error)
            if self._schema != "ros2" and rgb_item is not None and depth_item is not None:
                depth_id = depth_item[0]
                delta = abs(rgb_item[1] - depth_item[1])
                if depth_id != self._last_depth_id and delta <= sync_tolerance:
                    self._last_depth_id = depth_id
                    return rgb_item, depth_item, delta
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._event.wait(remaining):
                with self._lock:
                    rgb_item, depth_item = self._rgb, self._depth
                detail = "both topics did not arrive"
                if rgb_item is None and depth_item is not None:
                    detail = "RGB topic did not arrive"
                elif rgb_item is not None and depth_item is None:
                    detail = "depth topic did not arrive"
                elif rgb_item is not None and depth_item is not None:
                    detail = f"closest timestamps were {abs(rgb_item[1] - depth_item[1]):.3f}s apart"
                raise RuntimeError(f"synchronized RGB-D frame unavailable: {detail}")
            self._event.clear()

    def close(self) -> None:
        for subscriber in (self._rgb_sub, self._depth_sub, self._info_sub):
            if subscriber is None:
                continue
            try:
                subscriber.Close()
            except Exception:
                pass


def camera_matrix(shape: Tuple[int, int], args: argparse.Namespace,
                  calibrated: Optional[np.ndarray] = None) -> Tuple[np.ndarray, str]:
    height, width = shape
    supplied = (args.fx, args.fy, args.cx, args.cy)
    if any(value is not None for value in supplied):
        if not all(value is not None for value in supplied):
            raise ValueError("provide --fx --fy --cx --cy together")
        if args.fx <= 0 or args.fy <= 0:
            raise ValueError("--fx and --fy must be positive")
        fx, fy, cx, cy = supplied
        source = "calibrated"
    elif calibrated is not None:
        return calibrated, "DDS CameraInfo"
    else:
        hfov = math.radians(args.horizontal_fov_deg)
        vfov = math.radians(args.vertical_fov_deg)
        if not (0 < hfov < math.pi and 0 < vfov < math.pi):
            raise ValueError("camera field of view must be between 0 and 180 degrees")
        fx = (width * 0.5) / math.tan(hfov * 0.5)
        fy = (height * 0.5) / math.tan(vfov * 0.5)
        cx, cy = (width - 1) * 0.5, (height - 1) * 0.5
        source = "FOV approximation"
    return np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]], dtype=np.float64), source


def align_rgb_to_depth(rgb: np.ndarray, depth: np.ndarray,
                       crop_text: Optional[str] = None) -> np.ndarray:
    """Crop the dashboard RGB view to depth aspect ratio, then resize it."""
    rh, rw = rgb.shape[:2]
    dh, dw = depth.shape
    if crop_text:
        try:
            x, y, w, h = (int(value) for value in crop_text.split(","))
        except Exception as exc:
            raise ValueError("--rgb-crop must be x,y,width,height") from exc
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > rw or y + h > rh:
            raise ValueError(f"--rgb-crop must fit within the {rw}x{rh} RGB image")
    else:
        target_aspect = dw / dh
        if rw / rh > target_aspect:
            h, w = rh, max(1, int(round(rh * target_aspect)))
            x, y = (rw - w) // 2, 0
        else:
            w, h = rw, max(1, int(round(rw / target_aspect)))
            x, y = 0, (rh - h) // 2
    cropped = rgb[y:y + h, x:x + w]
    return cv2.resize(cropped, (dw, dh), interpolation=cv2.INTER_AREA)


def initial_mask(rgb: np.ndarray, depth: np.ndarray, args: argparse.Namespace) -> np.ndarray:
    height, width = depth.shape
    if args.mask:
        mask = cv2.imread(args.mask, cv2.IMREAD_GRAYSCALE)
        if mask is None:
            raise RuntimeError(f"cannot read mask image: {args.mask}")
        mask = cv2.resize(mask, (width, height), interpolation=cv2.INTER_NEAREST) > 0
    elif args.roi:
        try:
            x, y, w, h = (int(v) for v in args.roi.split(","))
        except Exception as exc:
            raise ValueError("--roi must be x,y,width,height") from exc
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
            raise ValueError(f"--roi must fit within the {width}x{height} depth image")
        mask = np.zeros((height, width), dtype=bool)
        mask[y:y + h, x:x + w] = True
    else:
        if args.headless:
            raise ValueError("--headless requires --mask or --roi")
        scale = max(1, args.display_scale)
        shown = cv2.resize(rgb[..., ::-1], (width * scale, height * scale),
                           interpolation=cv2.INTER_NEAREST)
        x, y, w, h = cv2.selectROI(
            "Select object, ENTER to accept", shown, showCrosshair=True, fromCenter=False
        )
        cv2.destroyWindow("Select object, ENTER to accept")
        if w == 0 or h == 0:
            raise RuntimeError("object selection was cancelled")
        x0, y0 = int(x / scale), int(y / scale)
        x1 = min(width, int(math.ceil((x + w) / scale)))
        y1 = min(height, int(math.ceil((y + h) / scale)))
        mask = np.zeros((height, width), dtype=bool)
        mask[y0:y1, x0:x1] = True
    valid = np.isfinite(depth) & (depth >= args.min_depth) & (depth <= args.max_depth)
    mask &= valid
    if np.count_nonzero(mask) < 4:
        raise RuntimeError("initial mask contains fewer than four valid depth pixels")
    return mask


def valid_depth_mask(depth: np.ndarray, args: argparse.Namespace) -> np.ndarray:
    return np.isfinite(depth) & (depth >= args.min_depth) & (depth <= args.max_depth)


def prepare_yoloe_mask(mask: np.ndarray, depth: np.ndarray,
                       args: argparse.Namespace) -> np.ndarray:
    """Convert a YOLOE mask into FoundationPose's depth-valid boolean mask."""
    if mask.shape != depth.shape:
        mask = cv2.resize(mask, (depth.shape[1], depth.shape[0]),
                          interpolation=cv2.INTER_NEAREST)
    output = (mask > 0) & valid_depth_mask(depth, args)
    if np.count_nonzero(output) < 4:
        raise RuntimeError("YOLOE carton mask contains fewer than four valid depth pixels")
    return output


def binary_mask_iou(first: np.ndarray, second: np.ndarray) -> float:
    first = np.asarray(first, dtype=bool)
    second = np.asarray(second, dtype=bool)
    if first.shape != second.shape:
        raise ValueError("mask IoU requires equal image shapes")
    union = np.count_nonzero(first | second)
    if union == 0:
        return 0.0
    return float(np.count_nonzero(first & second) / union)


def mask_depth_centroid(mask: np.ndarray, depth: np.ndarray,
                        K: np.ndarray) -> np.ndarray:
    """Return a robust camera-frame XYZ centroid for a depth-valid mask."""
    selected = np.asarray(mask, dtype=bool) & np.isfinite(depth) & (depth > 0)
    rows, columns = np.nonzero(selected)
    if rows.size < 4:
        raise RuntimeError("mask has fewer than four valid points for a 3D centroid")
    z = depth[rows, columns].astype(np.float64)
    x = (columns.astype(np.float64) - K[0, 2]) * z / K[0, 0]
    y = (rows.astype(np.float64) - K[1, 2]) * z / K[1, 1]
    return np.median(np.column_stack((x, y, z)), axis=0)


def overlay_detector_mask_rgb(rgb: np.ndarray, mask: Optional[np.ndarray],
                              alpha: float = 0.20) -> np.ndarray:
    """Draw the YOLOE mask cyan on an RGB image."""
    output = rgb.copy()
    if mask is None:
        return output
    selected = np.asarray(mask, dtype=bool)
    if selected.shape != output.shape[:2] or not np.any(selected):
        return output
    color = np.array([0.0, 255.0, 255.0], dtype=np.float32)
    output[selected] = np.clip(
        np.rint(output[selected].astype(np.float32) * (1.0 - alpha) + color * alpha),
        0, 255,
    ).astype(np.uint8)
    contours, _ = cv2.findContours(selected.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(output, contours, -1, (0, 255, 255), 1, cv2.LINE_AA)
    return output


def mask_bbox_norm(mask: Optional[np.ndarray]) -> Optional[list]:
    """Bounding box của mask YOLO/YOLOE, CHUẨN HOÁ 0-1 theo [x0, y0, x1, y1]
    (chia theo mask.shape=(H,W), CÙNG kích thước RGB — xem
    overlay_detector_mask_rgb()'s shape check) — publish qua diagnostic
    (save_pipeline_status) để dashboard vẽ đúng khung YOLO detect được bằng
    canvas (vector), KHÔNG publish nguyên mask pixel (quá nặng ở tần suất
    publish này). None nếu không có mask/mask trống, dashboard tự ẩn khung."""
    if mask is None:
        return None
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return None
    h, w = mask.shape[:2]
    return [
        round(float(xs.min()) / w, 4),
        round(float(ys.min()) / h, 4),
        round(float(xs.max() + 1) / w, 4),
        round(float(ys.max() + 1) / h, 4),
    ]


def mask_contour_norm(mask: Optional[np.ndarray], max_points: int = 40) -> Optional[list]:
    """Đường viền THẬT của mask phân đoạn YOLO/YOLOE (không phải hộp chữ nhật
    xấp xỉ như mask_bbox_norm() — đây là hình dạng segmentation thật), CHUẨN
    HOÁ 0-1, trả về list [[x,y], ...] tối đa max_points điểm. Contour gốc
    (cv2.findContours) có thể hàng trăm điểm — đơn giản hoá bằng
    cv2.approxPolyDP (tăng dần epsilon tới khi đủ ít điểm) trước khi publish,
    tránh payload nặng ở tần suất publish liên tục. Lấy contour LỚN NHẤT theo
    diện tích (đề phòng mask rời rạc nhiều vùng nhỏ do nhiễu). None nếu không
    có mask/mask trống/không tìm được contour."""
    if mask is None:
        return None
    selected = np.asarray(mask, dtype=bool)
    if not np.any(selected):
        return None
    contours, _ = cv2.findContours(selected.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = max(contours, key=cv2.contourArea)
    if len(largest) > max_points:
        perimeter = cv2.arcLength(largest, True)
        epsilon = 0.002 * perimeter
        for _ in range(10):
            simplified = cv2.approxPolyDP(largest, epsilon, True)
            if len(simplified) <= max_points:
                largest = simplified
                break
            epsilon *= 1.5
        else:
            largest = simplified
    h, w = mask.shape[:2]
    return [[round(float(p[0][0]) / w, 4), round(float(p[0][1]) / h, 4)] for p in largest]


def load_carton_yoloe(args: argparse.Namespace):
    if args.detector_backend == "finetuned-yolo":
        if not args.detector_model:
            raise ValueError("--detector-model is required for --detector-backend finetuned-yolo")
        from carton_segmentation_runtime import FineTunedYoloRuntime
        runtime = FineTunedYoloRuntime(
            model_path=args.detector_model, device=args.yoloe_device,
            image_size=args.detector_image_size,
            confidence=args.detector_confidence, class_id=args.detector_class_id,
        )
        print(f"Carton segmentation runtime: {runtime.description}", file=sys.stderr)
        return runtime
    try:
        from test_carton_yoloe_dds import CartonYoloeRuntime
    except ImportError as exc:
        raise RuntimeError(f"cannot import standalone YOLOE runtime: {exc}") from exc
    runtime = CartonYoloeRuntime(
        profile_name=args.yoloe_profile,
        prompt_mode=args.yoloe_prompt_mode,
        prompt_free_labels=args.yoloe_prompt_free_labels,
        model_name=args.yoloe_model,
        model_dir=args.yoloe_model_dir,
        device=args.yoloe_device,
    )
    print(f"YOLOE carton runtime: {runtime.description}", file=sys.stderr)
    return runtime


def acquire_yoloe_mask(runtime, source: DdsRgbdSource, rgb_item, depth_item,
                       delta: float, rgb: np.ndarray, depth: np.ndarray,
                       args: argparse.Namespace, window: str,
                       session_stop_event: Optional[threading.Event] = None):
    """Wait for a fresh YOLOE carton and return its synchronized RGB-D frame."""
    deadline = time.monotonic() + args.yoloe_acquire_timeout
    candidate_count = 0
    required_count = (args.reacquire_confirm_count
                      if args.tracking_policy == "resilient" else 1)
    visualization_path = Path(args.visualization_output).expanduser().resolve()
    diagnostic_path = Path(args.diagnostic_output).expanduser().resolve()
    while True:
        if session_stop_event is not None and session_stop_event.is_set():
            raise InterruptedError("tracking session stopped during YOLOE acquisition")
        obj, inference_ms, _ = runtime.update(
            cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), force=True
        )
        mask = None
        confidence = 0.0
        if obj is not None and obj.stale_updates == 0:
            confidence = float(obj.confidence)
            try:
                mask = prepare_yoloe_mask(obj.mask, depth, args)
            except RuntimeError:
                mask = None

        state = (f"Detector candidate {confidence:.2f} "
                 f"({candidate_count + 1}/{required_count})"
                 if mask is not None else
                 f"Searching for Heineken carton... {inference_ms:.0f} ms")
        preview = None
        if not args.no_visualization or not args.headless:
            shown_rgb = overlay_detector_mask_rgb(rgb, mask)
            preview = make_camera_preview(
                shown_rgb, depth, args.display_scale, args.min_depth, args.max_depth, delta
            )
            cv2.putText(preview, state, (10, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (80, 255, 255), 2, cv2.LINE_AA)
            if not args.no_visualization:
                save_visualization(visualization_path, preview)
        save_pipeline_status(
            diagnostic_path, state="acquiring", tracking_state="acquiring",
            state_since=time.time(), state_reason=state, pose_valid=False,
            yolo_confidence=confidence, yolo_cad_iou=None,
            reacquire_candidate_count=candidate_count,
            last_yolo_result="detected" if mask is not None else "miss",
            detector=getattr(runtime, "description", type(runtime).__name__),
            yolo_bbox_norm=mask_bbox_norm(mask),
            yolo_contour_norm=mask_contour_norm(mask),
            yolo_inference_ms=inference_ms,
            rgb_source_frame_id=rgb_item[0], depth_source_frame_id=depth_item[0],
        )
        if not args.headless:
            key = show_live_window(window, preview, args)
            if key in (27, ord("q")):
                raise KeyboardInterrupt

        candidate_count = candidate_count + 1 if mask is not None else 0
        if mask is not None and candidate_count >= required_count:
            print(
                f"YOLOE acquired carton: confidence={confidence:.3f}, "
                f"mask_pixels={np.count_nonzero(mask)}, inference_ms={inference_ms:.1f}, "
                f"confirmed={candidate_count}/{required_count}",
                file=sys.stderr,
            )
            return mask, rgb_item, depth_item, delta, rgb, depth, confidence
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"detector did not acquire a valid carton within "
                f"{args.yoloe_acquire_timeout:.1f}s"
            )
        rgb_item, depth_item, delta = source.read(1500, args.sync_tolerance)
        rgb = align_rgb_to_depth(rgb_item[2], depth_item[2], args.rgb_crop)
        depth = depth_item[2].copy()


def rotation_quaternion_xyzw(rotation: np.ndarray) -> List[float]:
    """Convert a 3x3 rotation matrix to a normalized [x,y,z,w] quaternion."""
    r = rotation
    trace = float(np.trace(r))
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2.0
        q = np.array([(r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s,
                      (r[1, 0] - r[0, 1]) / s, 0.25 * s])
    else:
        i = int(np.argmax(np.diag(r)))
        if i == 0:
            s = math.sqrt(max(1.0 + r[0, 0] - r[1, 1] - r[2, 2], 0.0)) * 2.0
            q = np.array([0.25 * s, (r[0, 1] + r[1, 0]) / s,
                          (r[0, 2] + r[2, 0]) / s, (r[2, 1] - r[1, 2]) / s])
        elif i == 1:
            s = math.sqrt(max(1.0 + r[1, 1] - r[0, 0] - r[2, 2], 0.0)) * 2.0
            q = np.array([(r[0, 1] + r[1, 0]) / s, 0.25 * s,
                          (r[1, 2] + r[2, 1]) / s, (r[0, 2] - r[2, 0]) / s])
        else:
            s = math.sqrt(max(1.0 + r[2, 2] - r[0, 0] - r[1, 1], 0.0)) * 2.0
            q = np.array([(r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s,
                          0.25 * s, (r[1, 0] - r[0, 1]) / s])
    q /= math.sqrt(max(float(np.dot(q, q)), 1e-12))
    return [float(v) for v in q]


def project_object_origin(pose: np.ndarray, K: np.ndarray) -> Optional[Tuple[int, int]]:
    """Project the object-frame origin, returning None when it is behind camera."""
    center = np.asarray(pose[:3, 3], dtype=np.float64)
    if not np.isfinite(center).all() or center[2] <= 1e-6:
        return None
    pixel = K @ center
    pixel = pixel[:2] / pixel[2]
    return int(round(float(pixel[0]))), int(round(float(pixel[1])))


def overlay_projected_cad_mask(
    rgb: np.ndarray,
    vertices: np.ndarray,
    pose: np.ndarray,
    K: np.ndarray,
    alpha: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Overlay the convex CAD silhouette implied by the current 6D pose.

    FoundationPose tracks a pose but does not output a new segmentation mask.
    Projecting the posed mesh provides the corresponding live model mask.  A
    convex hull is exact for the box used here; concave CAD models would need
    triangle rasterization for an exact silhouette.
    """
    result = rgb.copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    points = np.asarray(vertices, dtype=np.float64)
    points_camera = (
        np.asarray(pose[:3, :3], dtype=np.float64) @ points.T
    ).T + np.asarray(pose[:3, 3], dtype=np.float64)
    valid = np.isfinite(points_camera).all(axis=1) & (points_camera[:, 2] > 1e-5)
    if np.count_nonzero(valid) < 3:
        return result, mask.astype(bool)
    projected = (np.asarray(K, dtype=np.float64) @ points_camera[valid].T).T
    pixels = projected[:, :2] / projected[:, 2:3]
    pixels = np.clip(np.rint(pixels), -1_000_000, 1_000_000).astype(np.int32)
    hull = cv2.convexHull(pixels.reshape(-1, 1, 2))
    if hull is None or len(hull) < 3:
        return result, mask.astype(bool)
    cv2.fillConvexPoly(mask, hull, 255, lineType=cv2.LINE_AA)
    selected = mask > 0
    if np.any(selected) and alpha > 0:
        color_rgb = np.array([255.0, 0.0, 255.0], dtype=np.float32)
        blended = (
            result[selected].astype(np.float32) * (1.0 - alpha) + color_rgb * alpha
        )
        result[selected] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)
    cv2.polylines(result, [hull], True, (255, 255, 255), 1, cv2.LINE_AA)
    return result, selected


def projected_pose_health(vertices: np.ndarray, pose: np.ndarray, K: np.ndarray,
                          image_shape, depth: np.ndarray):
    """Measure clipped projected visibility and valid depth under the CAD hull."""
    height, width = image_shape[:2]
    points_camera = (pose[:3, :3] @ np.asarray(vertices).T).T + pose[:3, 3]
    valid = np.isfinite(points_camera).all(axis=1) & (points_camera[:, 2] > 1e-5)
    if np.count_nonzero(valid) < 3:
        return 0.0, 0, 0.0, np.zeros((height, width), dtype=bool)
    projected = (K @ points_camera[valid].T).T
    pixels = projected[:, :2] / projected[:, 2:3]
    hull = cv2.convexHull(np.clip(np.rint(pixels), -1_000_000, 1_000_000)
                         .astype(np.int32).reshape(-1, 1, 2))
    full_area = float(abs(cv2.contourArea(hull))) if hull is not None else 0.0
    if hull is None or len(hull) < 3 or full_area <= 0:
        return 0.0, 0, 0.0, np.zeros((height, width), dtype=bool)
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(mask, hull, 255)
    selected = mask > 0
    visible_area = int(np.count_nonzero(selected))
    visible_fraction = min(1.0, visible_area / full_area)
    depth_coverage = (float(np.count_nonzero(selected & np.isfinite(depth) & (depth > 0)) /
                            visible_area) if visible_area else 0.0)
    return visible_fraction, visible_area, depth_coverage, selected


def make_depth_panel(depth: np.ndarray, min_depth: float, max_depth: float) -> np.ndarray:
    """Convert metric depth into a BGR TURBO view; invalid pixels stay black."""
    valid = np.isfinite(depth) & (depth >= min_depth) & (depth <= max_depth)
    normalized = np.zeros(depth.shape, dtype=np.uint8)
    if np.any(valid):
        clipped = np.clip(depth[valid], min_depth, max_depth)
        normalized[valid] = np.round(
            255.0 * (max_depth - clipped) / (max_depth - min_depth)
        ).astype(np.uint8)
    panel = cv2.applyColorMap(normalized, cv2.COLORMAP_TURBO)
    panel[~valid] = 0
    return panel


def make_camera_preview(
    rgb: np.ndarray,
    depth: np.ndarray,
    scale: int,
    min_depth: float,
    max_depth: float,
    sync_delta: float,
) -> np.ndarray:
    """Create the same two-panel view before a pose is available."""
    rgb_bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    depth_bgr = make_depth_panel(depth, min_depth, max_depth)
    rgb_large = cv2.resize(rgb_bgr, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_NEAREST)
    depth_large = cv2.resize(depth_bgr, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_NEAREST)
    preview = np.concatenate([rgb_large, depth_large], axis=1)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.rectangle(preview, (0, 0), (preview.shape[1], 44), (15, 15, 15), -1)
    cv2.putText(preview, f"Live RGB   |   metric depth   |   sync {sync_delta * 1000:.1f} ms",
                (10, 30), font, 0.7, (240, 240, 240), 1, cv2.LINE_AA)
    return preview


def make_pose_dashboard(
    pose_rgb: np.ndarray,
    depth: np.ndarray,
    pose: np.ndarray,
    K: np.ndarray,
    scale: int,
    min_depth: float,
    max_depth: float,
    sync_delta: float,
    intrinsics_source: str,
    mode: str,
    fps: float,
    include_depth: bool = True,
) -> np.ndarray:
    """Build the user-facing BGR OpenCV dashboard and metric pose readout."""
    rgb_bgr = cv2.cvtColor(pose_rgb, cv2.COLOR_RGB2BGR)
    interpolation = cv2.INTER_NEAREST
    rgb_large = cv2.resize(rgb_bgr, None, fx=scale, fy=scale, interpolation=interpolation)
    panels = [rgb_large]
    if include_depth:
        depth_bgr = make_depth_panel(depth, min_depth, max_depth)
        depth_large = cv2.resize(depth_bgr, None, fx=scale, fy=scale,
                                 interpolation=interpolation)
        panels.append(depth_large)
    dashboard = np.concatenate(panels, axis=1)

    origin = project_object_origin(pose, K)
    if origin is not None:
        u, v = origin[0] * scale, origin[1] * scale
        for panel_index in range(len(panels)):
            offset = panel_index * rgb_large.shape[1]
            cv2.drawMarker(dashboard, (u + offset, v), (0, 255, 255),
                           cv2.MARKER_CROSS, max(12, scale * 2), 2, cv2.LINE_AA)

    xyz = np.asarray(pose[:3, 3], dtype=np.float64)
    distance = float(np.linalg.norm(xyz))
    lines = [
        f"FoundationPose  {mode.upper()}  {fps:4.1f} FPS",
        f"X {xyz[0]:+.3f} m   Y {xyz[1]:+.3f} m   Z {xyz[2]:.3f} m   range {distance:.3f} m",
        f"RGB-D sync {sync_delta * 1000:.1f} ms   intrinsics: {intrinsics_source}",
        "cyan: YOLO mask   magenta: projected CAD mask   axes: red/green/blue   [R] reset  [Q] quit",
    ]
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = max(0.45, min(0.72, dashboard.shape[1] / 1500.0))
    line_height = int(round(23 * font_scale / 0.55))
    header_height = 10 + line_height * len(lines)
    overlay = dashboard.copy()
    cv2.rectangle(overlay, (0, 0), (dashboard.shape[1], header_height), (15, 15, 15), -1)
    cv2.addWeighted(overlay, 0.72, dashboard, 0.28, 0, dashboard)
    for index, line in enumerate(lines):
        y = 7 + line_height * (index + 1)
        color = (90, 255, 90) if index == 0 else (240, 240, 240)
        cv2.putText(dashboard, line, (10, y), font, font_scale, (0, 0, 0), 3,
                    cv2.LINE_AA)
        cv2.putText(dashboard, line, (10, y), font, font_scale, color, 1,
                    cv2.LINE_AA)
    if include_depth:
        cv2.putText(dashboard, "RGB + pose", (10, dashboard.shape[0] - 12), font,
                    font_scale, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(dashboard, f"Depth {min_depth:.2f}-{max_depth:.2f} m",
                    (rgb_large.shape[1] + 10, dashboard.shape[0] - 12), font,
                    font_scale, (255, 255, 255), 1, cv2.LINE_AA)
    return dashboard


def save_visualization(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.stem + ".tmp" + path.suffix)
    if not cv2.imwrite(str(temporary), image, [cv2.IMWRITE_JPEG_QUALITY, 92]):
        raise RuntimeError(f"failed to write visualization: {temporary}")
    os.replace(temporary, path)


def fit_window_preview(image: np.ndarray, max_width: int, max_height: int) -> np.ndarray:
    """Return a contiguous screen-sized copy for reliable HighGUI presentation.

    Qt's autosize window is unreliable on the Jetson desktop when the source
    image is wider than the display.  Resize the pixels ourselves instead of
    asking the window backend to scale an oversized CUDA-era visualization.
    The full-resolution image is still used by ``save_visualization``.
    """
    height, width = image.shape[:2]
    limits = [1.0]
    if max_width > 0:
        limits.append(max_width / width)
    if max_height > 0:
        limits.append(max_height / height)
    factor = min(limits)
    if factor >= 1.0:
        return np.ascontiguousarray(image)
    target = (max(1, int(round(width * factor))), max(1, int(round(height * factor))))
    return cv2.resize(image, target, interpolation=cv2.INTER_AREA)


def show_live_window(window: str, image: np.ndarray, args: argparse.Namespace) -> int:
    """Present one frame and service pending Qt/X11 events."""
    preview = fit_window_preview(image, args.window_max_width, args.window_max_height)
    cv2.imshow(window, preview)
    return cv2.waitKey(1) & 0xFF


def load_foundationpose(mesh_path: Path, args: argparse.Namespace):
    if not FOUNDATIONPOSE_DIR.is_dir():
        raise RuntimeError(f"FoundationPose clone not found: {FOUNDATIONPOSE_DIR}")
    required_weights = [
        FOUNDATIONPOSE_DIR / "weights/2023-10-28-18-33-37/model_best.pth",
        FOUNDATIONPOSE_DIR / "weights/2024-01-11-20-02-45/model_best.pth",
    ]
    missing = [str(path) for path in required_weights if not path.is_file()]
    if missing:
        raise RuntimeError("FoundationPose network weights are missing: " + ", ".join(missing))
    sys.path.insert(0, str(FOUNDATIONPOSE_DIR))
    try:
        import nvdiffrast.torch as dr
        import torch
        import trimesh
        from estimater import FoundationPose, PoseRefinePredictor, ScorePredictor
        from Utils import draw_posed_3d_box, draw_xyz_axis, set_logging_format, set_seed
    except ImportError as exc:
        raise RuntimeError(
            f"FoundationPose environment is incomplete ({exc}). Activate the FoundationPose "
            "venv and build its CUDA extensions first."
        ) from exc
    if not torch.cuda.is_available():
        raise RuntimeError("FoundationPose requires an NVIDIA CUDA GPU")
    set_logging_format()
    set_seed(0)
    mesh = trimesh.load(str(mesh_path), force="mesh", process=True)
    if not hasattr(mesh, "vertices") or len(mesh.vertices) < 4 or len(mesh.faces) < 4:
        raise RuntimeError("CAD file did not load as a non-empty triangular surface mesh")
    mesh.apply_scale(args.mesh_scale)
    if not np.isfinite(mesh.vertices).all():
        raise RuntimeError("CAD mesh contains non-finite vertices")
    mesh.fix_normals()
    extents = np.asarray(mesh.extents)
    if np.any(extents <= 0) or np.max(extents) > 5.0 or np.min(extents) < 1e-4:
        raise RuntimeError(
            f"implausible mesh extents in metres: {extents.tolist()}; fix units or --mesh-scale"
        )
    scorer = ScorePredictor()
    refiner = PoseRefinePredictor()
    glctx = dr.RasterizeCudaContext()
    estimator = FoundationPose(
        model_pts=mesh.vertices, model_normals=mesh.vertex_normals, mesh=mesh,
        scorer=scorer, refiner=refiner, debug_dir=args.debug_dir,
        debug=args.debug, glctx=glctx,
    )
    to_origin, box_extents = trimesh.bounds.oriented_bounds(mesh)
    bbox = np.stack([-box_extents / 2, box_extents / 2], axis=0).reshape(2, 3)
    mesh_vertices = np.asarray(mesh.vertices, dtype=np.float64).copy()
    return estimator, to_origin, bbox, mesh_vertices, draw_posed_3d_box, draw_xyz_axis


def save_and_report(pose: np.ndarray, rgb_id: int, depth_id: int, delta: float,
                    intrinsics_source: str, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    np.savetxt(temporary, pose, fmt="%.9g")
    os.replace(temporary, output_path)
    print(json.dumps({
        "frame_id": "camera_color_optical_frame",
        "transform": "camera_T_object",
        "rgb_source_frame_id": rgb_id,
        "depth_source_frame_id": depth_id,
        "sync_delta_s": round(delta, 4),
        "intrinsics": intrinsics_source,
        "position_m": [round(float(v), 6) for v in pose[:3, 3]],
        "quaternion_xyzw": [round(v, 7) for v in rotation_quaternion_xyzw(pose[:3, :3])],
    }), flush=True)


def save_pipeline_status(path: Path, **values) -> None:
    """Atomically publish machine-readable tracking validity diagnostics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    payload = {"timestamp": time.time(), **values}
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def make_pose_paused_dashboard(rgb: np.ndarray, depth: np.ndarray,
                               args: argparse.Namespace, sync_delta: float,
                               intrinsics_source: str, detail: str) -> np.ndarray:
    """Show live RGB-D without any stale FoundationPose annotation."""
    dashboard = make_camera_preview(
        rgb, depth, args.display_scale, args.min_depth, args.max_depth, sync_delta,
    )
    if args.no_depth_panel:
        dashboard = dashboard[:, :dashboard.shape[1] // 2].copy()
    font = cv2.FONT_HERSHEY_SIMPLEX
    lines = [
        "FoundationPose pose invalid — acquiring a fresh registration",
        detail,
        f"RGB-D sync {sync_delta * 1000:.1f} ms   intrinsics: {intrinsics_source}",
        "stale pose disabled   [R] force reacquisition   [Q] quit",
    ]
    font_scale = max(0.45, min(0.72, dashboard.shape[1] / 1500.0))
    line_height = int(round(23 * font_scale / 0.55))
    header_height = 10 + line_height * len(lines)
    overlay = dashboard.copy()
    cv2.rectangle(overlay, (0, 0), (dashboard.shape[1], header_height), (15, 15, 15), -1)
    cv2.addWeighted(overlay, 0.78, dashboard, 0.22, 0, dashboard)
    for index, line in enumerate(lines):
        y = 7 + line_height * (index + 1)
        color = (80, 200, 255) if index == 0 else (240, 240, 240)
        cv2.putText(dashboard, line, (10, y), font, font_scale, (0, 0, 0), 3,
                    cv2.LINE_AA)
        cv2.putText(dashboard, line, (10, y), font, font_scale, color, 1,
                    cv2.LINE_AA)
    return dashboard


def run_resilient_pose_worker(
    args, source, runtime, estimator, initial_pose, K, intrinsics_source,
    to_origin, bbox, mesh_vertices, draw_box, draw_axis, window,
    session_stop_event=None,
) -> int:
    """Track continuously, using segmentation only for verification/reacquisition."""
    output_path = Path(args.pose_output).expanduser().resolve()
    visualization_path = Path(args.visualization_output).expanduser().resolve()
    diagnostic_path = Path(args.diagnostic_output).expanduser().resolve()
    config = HealthConfig(
        fail_count=args.health_fail_count, recover_count=args.health_recover_count,
        min_visible_fraction=args.out_of_view_visible_fraction,
        min_depth_coverage=args.min_projected_depth_coverage,
        max_translation_speed_mps=args.max_translation_speed,
        max_rotation_speed_degps=args.max_rotation_speed_deg,
        degraded_pose_valid=args.degraded_pose_valid,
    )
    machine = TrackingStateMachine(config)
    pose = np.asarray(initial_pose).copy()
    last_pose = pose.copy()
    last_pose_time = None
    last_valid_pose_time = None
    last_yolo_time = None
    last_yolo_result = "registration"
    last_yolo_confidence = 0.0
    last_yolo_iou = None
    latest_yolo_mask = None
    latest_yolo_mask_time = None
    yolo_miss_count = 0
    candidate_count = 0
    registration_attempts = 1
    registration_rejection_reason = ""
    frame_count = 0
    last_print = 0.0
    last_cycle_time = None
    smoothed_fps = 0.0
    last_yolo_inference_ms = None
    last_track_inference_ms = None
    next_deadline = time.monotonic()

    while not (session_stop_event is not None and session_stop_event.is_set()):
        cycle_started = time.perf_counter()
        rgb_item, depth_item, delta = source.read(1500, args.sync_tolerance)
        rgb = align_rgb_to_depth(rgb_item[2], depth_item[2], args.rgb_crop)
        depth = depth_item[2].copy()
        depth[~valid_depth_mask(depth, args)] = 0
        now_mono = time.monotonic()
        now_wall = time.time()
        visible = area = coverage = None
        translation_speed = rotation_speed = None
        if last_cycle_time is not None:
            instantaneous = 1.0 / max(now_mono - last_cycle_time, 1e-6)
            smoothed_fps = (instantaneous if smoothed_fps == 0 else
                            0.85 * smoothed_fps + 0.15 * instantaneous)
        last_cycle_time = now_mono

        if MANUAL_RESET_REQUESTED.is_set():
            machine.transition(TrackingState.LOST, "operator requested reset", now_wall)
            candidate_count = 0
            MANUAL_RESET_REQUESTED.clear()

        active_tracking = machine.state in (TrackingState.TRACKING, TrackingState.DEGRADED)
        watchdog_rate = (args.yolo_degraded_rate_hz if machine.state == TrackingState.DEGRADED
                         else args.yolo_watchdog_rate_hz)
        if not active_tracking:
            watchdog_rate = args.yolo_reacquire_rate_hz
        yolo_due = (last_yolo_time is None or
                    now_mono - last_yolo_time >= 1.0 / watchdog_rate)
        fresh_mask = None
        if yolo_due:
            detected, last_yolo_inference_ms, _ = runtime.update(
                cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), force=True,
            )
            last_yolo_time = now_mono
            if detected is not None and detected.stale_updates == 0:
                try:
                    fresh_mask = prepare_yoloe_mask(detected.mask, depth, args)
                except RuntimeError:
                    fresh_mask = None
            if fresh_mask is None:
                last_yolo_result = "miss"
                last_yolo_confidence = 0.0
                yolo_miss_count += 1
                latest_yolo_mask = None
                latest_yolo_mask_time = None
            else:
                last_yolo_result = "detected"
                last_yolo_confidence = float(detected.confidence)
                yolo_miss_count = 0
                latest_yolo_mask = fresh_mask.copy()
                latest_yolo_mask_time = now_mono

        displayed_yolo_mask = (
            latest_yolo_mask
            if (latest_yolo_mask is not None and latest_yolo_mask_time is not None and
                now_mono - latest_yolo_mask_time <= args.yolo_mask_display_max_age)
            else None
        )

        if active_tracking:
            previous_pose = pose.copy()
            track_started = time.perf_counter()
            with quiet_foundationpose_logs(args.headless and args.debug <= 0):
                pose = estimator.track_one(rgb=rgb, depth=depth, K=K,
                                           iteration=args.track_iters)
            last_track_inference_ms = (time.perf_counter() - track_started) * 1000.0
            finite, depth_ok = pose_geometry_valid(pose, args.min_depth, args.max_depth)
            visible, area, coverage, projected_mask = projected_pose_health(
                mesh_vertices, pose, K, rgb.shape, depth,
            ) if finite else (0.0, 0, 0.0, np.zeros(depth.shape, bool))
            translation_speed, rotation_speed = pose_delta(
                last_pose, pose, now_mono - last_pose_time,
            ) if last_pose_time is not None and finite else (None, None)
            yolo_agrees = None
            if fresh_mask is not None:
                last_yolo_iou = binary_mask_iou(fresh_mask, projected_mask)
                yolo_agrees = (args.yoloe_validation_iou <= 0 or
                               last_yolo_iou >= args.yoloe_validation_iou)
            reasons = []
            if not finite or not depth_ok:
                reasons.append("invalid pose geometry")
            if visible < config.min_visible_fraction:
                reasons.append("projected visibility low")
            if coverage < config.min_depth_coverage:
                reasons.append("projected depth coverage low")
            if translation_speed is not None and translation_speed > config.max_translation_speed_mps:
                reasons.append("translation speed implausible")
            if rotation_speed is not None and rotation_speed > config.max_rotation_speed_degps:
                reasons.append("rotation speed implausible")
            if yolo_agrees is False:
                reasons.append("detector and CAD masks disagree")
            observation = HealthObservation(
                timestamp=now_wall, pose_finite=finite, depth_in_range=depth_ok,
                visible_fraction=visible, projected_area_px=area,
                depth_coverage=coverage, translation_speed_mps=translation_speed,
                rotation_speed_degps=rotation_speed, yolo_agrees=yolo_agrees,
                reason=", ".join(reasons),
            )
            machine.observe(observation)
            if machine.state in (TrackingState.LOST, TrackingState.OUT_OF_VIEW):
                candidate_count = 0
                if not finite:
                    pose = previous_pose
            elif finite:
                last_pose = pose.copy()
                last_pose_time = now_mono
                if machine.pose_valid:
                    last_valid_pose_time = now_mono
            dashboard = None
            if not args.no_visualization:
                if machine.state in (TrackingState.LOST, TrackingState.OUT_OF_VIEW):
                    dashboard = make_pose_paused_dashboard(
                        overlay_detector_mask_rgb(rgb, displayed_yolo_mask), depth,
                        args, delta, intrinsics_source,
                        f"{machine.state.value}: {machine.state_reason}",
                    )
                else:
                    base_rgb = overlay_detector_mask_rgb(rgb, displayed_yolo_mask)
                    vis_rgb, _ = overlay_projected_cad_mask(
                        base_rgb, mesh_vertices, pose, K,
                        0.0 if args.no_pose_mask else args.pose_mask_alpha,
                    )
                    if finite:
                        center_pose = pose @ np.linalg.inv(to_origin)
                        vis_rgb = draw_box(K, img=vis_rgb, ob_in_cam=center_pose, bbox=bbox)
                        vis_rgb = draw_axis(
                            vis_rgb, ob_in_cam=center_pose,
                            scale=max(0.03, np.max(bbox) * 0.6), K=K, thickness=1,
                            transparency=0, is_input_rgb=True,
                        )
                    dashboard = make_pose_dashboard(
                        vis_rgb, depth, pose, K, args.display_scale, args.min_depth,
                        args.max_depth, delta, intrinsics_source, machine.state.value,
                        smoothed_fps, include_depth=not args.no_depth_panel,
                    )
        else:
            if fresh_mask is not None:
                if machine.state != TrackingState.REACQUIRING:
                    machine.begin_reacquisition("detector candidate appeared", now_wall)
                candidate_count += 1
                if candidate_count >= args.reacquire_confirm_count:
                    machine.begin_registration(now_wall)
                    registration_attempts += 1
                    candidate_count = 0
                    try:
                        with quiet_foundationpose_logs(args.headless and args.debug <= 0):
                            registered = estimator.register(
                                K=K, rgb=rgb, depth=depth, ob_mask=fresh_mask,
                                iteration=args.register_iters,
                            )
                        finite, depth_ok = pose_geometry_valid(
                            registered, args.min_depth, args.max_depth,
                        )
                        visible, area, coverage, projected_mask = projected_pose_health(
                            mesh_vertices, registered, K, rgb.shape, depth,
                        ) if finite else (0.0, 0, 0.0, np.zeros(depth.shape, bool))
                        overlap = binary_mask_iou(fresh_mask, projected_mask)
                        accepted = (finite and depth_ok and
                                    visible >= config.min_visible_fraction and
                                    coverage >= config.min_depth_coverage and
                                    (args.yoloe_validation_iou <= 0 or
                                     overlap >= args.yoloe_validation_iou))
                        if not accepted:
                            raise RuntimeError("registered pose failed geometry/depth/IoU validation")
                        pose = registered
                        last_pose = pose.copy()
                        last_pose_time = now_mono
                        last_valid_pose_time = now_mono
                        last_yolo_iou = overlap
                        registration_rejection_reason = ""
                        machine.registration_succeeded(now_wall)
                    except Exception as exc:
                        registration_rejection_reason = str(exc)
                        machine.registration_failed(registration_rejection_reason, now_wall)
            elif yolo_due:
                candidate_count = 0
                if machine.state == TrackingState.REACQUIRING:
                    machine.transition(TrackingState.LOST, "reacquisition candidate disappeared",
                                       now_wall)
            dashboard = None
            if not args.no_visualization:
                dashboard = make_pose_paused_dashboard(
                    overlay_detector_mask_rgb(rgb, displayed_yolo_mask), depth,
                    args, delta, intrinsics_source,
                    f"{machine.state.value}: {machine.state_reason}",
                )

        pose_age_ms = (None if last_valid_pose_time is None else
                       (now_mono - last_valid_pose_time) * 1000.0)
        save_pipeline_status(
            diagnostic_path, state=machine.state.value,
            tracking_state=machine.state.value, state_since=machine.state_since,
            state_reason=machine.state_reason, pose_valid=machine.pose_valid,
            pose_age_ms=pose_age_ms, health_fail_count=machine.health_fail_count,
            health_recover_count=machine.health_recover_count,
            projected_visible_fraction=visible, projected_area_px=area,
            projected_depth_coverage=coverage,
            translation_speed_mps=translation_speed,
            rotation_speed_degps=rotation_speed,
            last_yolo_timestamp=(None if last_yolo_time is None else now_wall -
                                 (now_mono - last_yolo_time)),
            last_yolo_result=last_yolo_result, yolo_miss_count=yolo_miss_count,
            yolo_mask_age_ms=(None if latest_yolo_mask_time is None else
                              (now_mono - latest_yolo_mask_time) * 1000.0),
            yolo_confidence=last_yolo_confidence, yolo_cad_iou=last_yolo_iou,
            reacquire_candidate_count=candidate_count,
            registration_attempts=registration_attempts,
            registration_rejection_reason=registration_rejection_reason,
            detector=getattr(runtime, "description", type(runtime).__name__),
            yolo_bbox_norm=mask_bbox_norm(displayed_yolo_mask),
            yolo_contour_norm=mask_contour_norm(displayed_yolo_mask),
            pipeline_fps=smoothed_fps,
            cycle_compute_ms=(time.perf_counter() - cycle_started) * 1000.0,
            yolo_inference_ms=last_yolo_inference_ms,
            track_inference_ms=last_track_inference_ms,
            position_m=[float(value) for value in pose[:3, 3]],
            rgb_source_frame_id=rgb_item[0], depth_source_frame_id=depth_item[0],
        )
        if dashboard is not None:
            save_visualization(visualization_path, dashboard)
        if machine.pose_valid and now_mono - last_print >= args.print_period:
            save_and_report(pose, rgb_item[0], depth_item[0], delta,
                            intrinsics_source, output_path)
            last_print = now_mono
        if not args.headless:
            key = show_live_window(window, dashboard, args)
            if key in (27, ord("q")):
                return 0
            if key == ord("r"):
                MANUAL_RESET_REQUESTED.set()
        frame_count += 1
        if args.max_frames is not None and frame_count >= args.max_frames:
            return 0
        next_deadline = max(next_deadline + 1.0 / args.pipeline_rate_hz,
                            time.monotonic())
        if session_stop_event is not None:
            session_stop_event.wait(max(0.0, next_deadline - time.monotonic()))
        else:
            time.sleep(max(0.0, next_deadline - time.monotonic()))
    return 0


def run_yoloe_pose_worker(
    args: argparse.Namespace,
    source: DdsRgbdSource,
    runtime,
    estimator,
    initial_pose: np.ndarray,
    K: np.ndarray,
    intrinsics_source: str,
    to_origin: np.ndarray,
    bbox: np.ndarray,
    mesh_vertices: np.ndarray,
    draw_box,
    draw_axis,
    window: str,
    session_stop_event: Optional[threading.Event] = None,
) -> int:
    """Run the YOLO-gated pose state machine in one rate-limited worker.

    All YOLOE and FoundationPose CUDA calls stay on this one worker.  The main
    thread only presents its latest completed dashboard and handles keys.
    """
    output_path = Path(args.pose_output).expanduser().resolve()
    visualization_path = Path(args.visualization_output).expanduser().resolve()
    diagnostic_path = Path(args.diagnostic_output).expanduser().resolve()
    stop_event = threading.Event()
    condition = threading.Condition()
    shared = {"dashboard": None, "version": 0, "done": False, "error": None}

    def publish_dashboard(image: np.ndarray) -> None:
        save_visualization(visualization_path, image)
        with condition:
            shared["dashboard"] = image
            shared["version"] += 1
            condition.notify_all()

    def worker() -> None:
        pose = initial_pose.copy()
        detector_was_present = True
        poor_checks = 0
        reset_recommended = False
        reset_reason = ""
        last_yolo_centroid = None
        iou_reference = None
        iou_failure_threshold = None
        alignment_warning = ""
        last_cycle_time = None
        smoothed_fps = 0.0
        last_print = 0.0
        frame_count = 0
        period = 1.0 / args.pipeline_rate_hz
        next_deadline = time.monotonic()
        try:
            while not stop_event.is_set() and not (
                session_stop_event is not None and session_stop_event.is_set()
            ):
                rgb_item, depth_item, delta = source.read(1500, args.sync_tolerance)
                rgb = align_rgb_to_depth(rgb_item[2], depth_item[2], args.rgb_crop)
                depth = depth_item[2].copy()
                depth[~valid_depth_mask(depth, args)] = 0

                detected, inference_ms, _ = runtime.update(
                    cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), force=True,
                )
                fresh_mask = None
                confidence = 0.0
                if detected is not None and detected.stale_updates == 0:
                    confidence = float(detected.confidence)
                    try:
                        fresh_mask = prepare_yoloe_mask(detected.mask, depth, args)
                    except RuntimeError:
                        fresh_mask = None

                now = time.monotonic()
                if last_cycle_time is not None:
                    instantaneous = 1.0 / max(now - last_cycle_time, 1e-6)
                    smoothed_fps = (instantaneous if smoothed_fps == 0 else
                                    0.85 * smoothed_fps + 0.15 * instantaneous)
                last_cycle_time = now

                if fresh_mask is None:
                    if detector_was_present:
                        print(
                            "YOLOE mask lost; pausing FoundationPose inference and hiding "
                            "all pose annotations",
                            file=sys.stderr,
                        )
                    detector_was_present = False
                    poor_checks = 0
                    save_pipeline_status(
                        diagnostic_path,
                        state="paused_no_yolo",
                        pose_valid=False,
                        reset_pending=MANUAL_RESET_REQUESTED.is_set(),
                        reset_recommended=reset_recommended,
                        reset_reason=reset_reason,
                        yolo_confidence=0.0,
                        yolo_cad_iou=None,
                        centroid_delta_m=None,
                        poor_iou_checks=poor_checks,
                        yolo_cad_iou_reference=iou_reference,
                        yolo_cad_iou_failure_threshold=iou_failure_threshold,
                        alignment_warning=alignment_warning,
                        yolo_bbox_norm=None,
                        yolo_contour_norm=None,
                        position_m=[float(value) for value in pose[:3, 3]],
                        rgb_source_frame_id=rgb_item[0],
                        depth_source_frame_id=depth_item[0],
                    )
                    dashboard = make_pose_paused_dashboard(
                        rgb, depth, args, delta, intrinsics_source,
                        (f"YOLOE inference {inference_ms:.1f} ms; waiting for carton; "
                         f"manual reset {'pending' if MANUAL_RESET_REQUESTED.is_set() else 'not requested'}"),
                    )
                    publish_dashboard(dashboard)
                else:
                    requested_register = MANUAL_RESET_REQUESTED.is_set()
                    centroid_distance = None
                    yolo_centroid = mask_depth_centroid(fresh_mask, depth, K)

                    if not detector_was_present and last_yolo_centroid is not None:
                        centroid_distance = float(np.linalg.norm(
                            yolo_centroid - last_yolo_centroid
                        ))
                        if centroid_distance > args.yoloe_reacquire_distance:
                            reset_recommended = True
                            reset_reason = (
                                f"YOLO centroid moved {centroid_distance:.3f} m while absent"
                            )

                    if requested_register:
                        print("operator reset: re-registering from the fresh YOLOE mask",
                              file=sys.stderr)
                        if args.service_worker:
                            save_worker_lifecycle(
                                Path(args.lifecycle_output).expanduser().resolve(),
                                model_state="warm", session_state="resetting",
                                error="", pid=os.getpid(),
                            )
                        pose = estimator.register(
                            K=K, rgb=rgb, depth=depth, ob_mask=fresh_mask,
                            iteration=args.register_iters,
                        )
                        if args.service_worker:
                            save_worker_lifecycle(
                                Path(args.lifecycle_output).expanduser().resolve(),
                                model_state="warm", session_state="starting",
                                error="", pid=os.getpid(),
                            )
                        mode = "manually reset"
                        poor_checks = 0
                        reset_recommended = False
                        reset_reason = ""
                        iou_reference = None
                        iou_failure_threshold = None
                        alignment_warning = ""
                        MANUAL_RESET_REQUESTED.clear()
                    else:
                        pose = estimator.track_one(
                            rgb=rgb, depth=depth, K=K, iteration=args.track_iters,
                        )
                        mode = "tracking"
                        if not detector_was_present:
                            distance_text = ("unknown" if centroid_distance is None else
                                             f"{centroid_distance:.3f} m")
                            print(
                                f"YOLOE mask returned; centroid delta {distance_text}; "
                                "resuming from the last tracked pose (no automatic registration)",
                                file=sys.stderr,
                            )
                    detector_was_present = True

                    base_rgb = overlay_detector_mask_rgb(rgb, fresh_mask)
                    if args.no_pose_mask:
                        vis_rgb = base_rgb
                        _, projected_mask = overlay_projected_cad_mask(
                            rgb, mesh_vertices, pose, K, 0.0,
                        )
                    else:
                        vis_rgb, projected_mask = overlay_projected_cad_mask(
                            base_rgb, mesh_vertices, pose, K, args.pose_mask_alpha,
                        )
                    current_iou = binary_mask_iou(fresh_mask, projected_mask)
                    if iou_reference is None:
                        # Calibrate against the first post-registration result.
                        # Absolute IoU is scene/mesh dependent, especially for
                        # partial masks; later failures are relative to this
                        # baseline and capped by the configured absolute limit.
                        iou_reference = current_iou
                        alignment_warning = (
                            f"initial YOLO/CAD overlap is only {current_iou:.3f}; "
                            "verify that the cyan mask is the target carton"
                            if (args.yoloe_validation_iou > 0 and
                                current_iou < args.yoloe_validation_iou) else ""
                        )
                        poor_checks = 0
                    else:
                        iou_reference = max(iou_reference, current_iou)
                    iou_failure_threshold = (
                        min(args.yoloe_validation_iou, iou_reference * 0.5)
                        if args.yoloe_validation_iou > 0 else None
                    )
                    if (detector_was_present and iou_failure_threshold is not None and
                            current_iou < iou_failure_threshold):
                        poor_checks += 1
                    else:
                        poor_checks = 0
                    if poor_checks >= args.yoloe_reacquire_count:
                        reset_recommended = True
                        reset_reason = (
                            f"YOLO/CAD IoU {current_iou:.3f} stayed below calibrated "
                            f"threshold {iou_failure_threshold:.3f}"
                        )
                    last_yolo_centroid = yolo_centroid.copy()
                    center_pose = pose @ np.linalg.inv(to_origin)
                    vis_rgb = draw_box(K, img=vis_rgb, ob_in_cam=center_pose, bbox=bbox)
                    vis_rgb = draw_axis(
                        vis_rgb, ob_in_cam=center_pose,
                        scale=max(0.03, np.max(bbox) * 0.6), K=K, thickness=1,
                        transparency=0, is_input_rgb=True,
                    )
                    display_mode = (
                        f"{mode} | YOLO {confidence:.2f} IoU {current_iou:.2f} | "
                        f"worker {args.pipeline_rate_hz:g} Hz"
                    )
                    if reset_recommended:
                        display_mode += " | RESET RECOMMENDED"
                    elif alignment_warning:
                        display_mode += " | VERIFY YOLO MASK"
                    dashboard = make_pose_dashboard(
                        vis_rgb, depth, pose, K, args.display_scale,
                        args.min_depth, args.max_depth, delta, intrinsics_source,
                        display_mode, smoothed_fps,
                        include_depth=not args.no_depth_panel,
                    )
                    publish_dashboard(dashboard)
                    save_pipeline_status(
                        diagnostic_path,
                        state=("tracking_reset_recommended" if reset_recommended else
                               "tracking"),
                        pose_valid=not reset_recommended,
                        reset_pending=False,
                        reset_recommended=reset_recommended,
                        reset_reason=reset_reason,
                        yolo_confidence=confidence,
                        yolo_cad_iou=current_iou,
                        centroid_delta_m=centroid_distance,
                        poor_iou_checks=poor_checks,
                        yolo_cad_iou_reference=iou_reference,
                        yolo_cad_iou_failure_threshold=iou_failure_threshold,
                        alignment_warning=alignment_warning,
                        yolo_bbox_norm=mask_bbox_norm(fresh_mask),
                        yolo_contour_norm=mask_contour_norm(fresh_mask),
                        position_m=[float(value) for value in pose[:3, 3]],
                        rgb_source_frame_id=rgb_item[0],
                        depth_source_frame_id=depth_item[0],
                    )
                    if now - last_print >= args.print_period:
                        save_and_report(
                            pose, rgb_item[0], depth_item[0], delta,
                            intrinsics_source, output_path,
                        )
                        last_print = now

                frame_count += 1
                if args.max_frames is not None and frame_count >= args.max_frames:
                    break
                next_deadline = max(next_deadline + period, time.monotonic())
                stop_event.wait(max(0.0, next_deadline - time.monotonic()))
        except BaseException as exc:
            with condition:
                shared["error"] = exc
        finally:
            with condition:
                shared["done"] = True
                condition.notify_all()

    worker_thread = threading.Thread(
        target=worker, name="yoloe-foundationpose-worker", daemon=True,
    )
    worker_thread.start()
    shown_version = -1
    try:
        while True:
            with condition:
                condition.wait_for(
                    lambda: (shared["version"] != shown_version or shared["done"]),
                    timeout=0.10,
                )
                dashboard = shared["dashboard"]
                version = shared["version"]
                done = shared["done"]
            if dashboard is not None and version != shown_version:
                shown_version = version
                if not args.headless:
                    key = show_live_window(window, dashboard, args)
                    if key in (27, ord("q")):
                        stop_event.set()
                    elif key == ord("r"):
                        MANUAL_RESET_REQUESTED.set()
                        print("manual reset requested; waiting for a fresh YOLOE mask",
                              file=sys.stderr)
            elif not args.headless:
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q")):
                    stop_event.set()
                elif key == ord("r"):
                    MANUAL_RESET_REQUESTED.set()
            if done:
                break
    finally:
        stop_event.set()
        worker_thread.join(timeout=3.0)
    if shared["error"] is not None:
        raise shared["error"]
    return 0


def run_tracking_session(
    args: argparse.Namespace,
    preloaded_yoloe=None,
    preloaded_foundationpose=None,
    session_stop_event: Optional[threading.Event] = None,
) -> int:
    MANUAL_RESET_REQUESTED.clear()
    if args.mesh_scale <= 0 or not (0 < args.min_depth < args.max_depth):
        raise ValueError("require positive --mesh-scale and 0 < --min-depth < --max-depth")
    if args.sync_tolerance <= 0 or args.display_scale <= 0:
        raise ValueError("--sync-tolerance and --display-scale must be positive")
    if args.window_max_width < 0 or args.window_max_height < 0:
        raise ValueError("--window-max-width and --window-max-height cannot be negative")
    if not 0.0 <= args.pose_mask_alpha <= 1.0:
        raise ValueError("--pose-mask-alpha must be between 0 and 1")
    if args.max_frames is not None and args.max_frames <= 0:
        raise ValueError("--max-frames must be positive")
    if args.init_source == "yoloe" and (args.mask or args.roi):
        raise ValueError("--init-source yoloe cannot be combined with --mask or --roi")
    if args.yoloe_acquire_timeout <= 0:
        raise ValueError("--yoloe-acquire-timeout must be positive")
    if not 0.0 <= args.yoloe_validation_iou <= 1.0:
        raise ValueError("--yoloe-validation-iou must be between 0 and 1")
    if args.yoloe_reacquire_count <= 0:
        raise ValueError("--yoloe-reacquire-count must be positive")
    if args.yoloe_reacquire_distance <= 0:
        raise ValueError("--yoloe-reacquire-distance must be positive")
    if args.pipeline_rate_hz <= 0:
        raise ValueError("--pipeline-rate-hz must be positive")
    positive_rates = (args.yolo_watchdog_rate_hz, args.yolo_degraded_rate_hz,
                      args.yolo_reacquire_rate_hz)
    if any(rate <= 0 for rate in positive_rates):
        raise ValueError("detector scheduling rates must be positive")
    if args.yolo_mask_display_max_age < 0:
        raise ValueError("--yolo-mask-display-max-age cannot be negative")
    if min(args.health_fail_count, args.health_recover_count,
           args.reacquire_confirm_count) <= 0:
        raise ValueError("health and reacquisition counts must be positive")
    if not 0 <= args.out_of_view_visible_fraction <= 1:
        raise ValueError("--out-of-view-visible-fraction must be between 0 and 1")
    if not 0 <= args.min_projected_depth_coverage <= 1:
        raise ValueError("--min-projected-depth-coverage must be between 0 and 1")
    if args.max_translation_speed <= 0 or args.max_rotation_speed_deg <= 0:
        raise ValueError("pose speed limits must be positive")
    if args.detector_image_size <= 0 or not 0 <= args.detector_confidence <= 1:
        raise ValueError("invalid detector image size or confidence")

    source = DdsRgbdSource(args)
    print(f"Subscribing to DDS {source.description} ...", file=sys.stderr)
    try:
        rgb_item, depth_item, delta = source.read(args.startup_timeout_ms, args.sync_tolerance)
        rgb = align_rgb_to_depth(rgb_item[2], depth_item[2], args.rgb_crop)
        depth = depth_item[2]
        calibrated = None
        if not any(value is not None for value in (args.fx, args.fy, args.cx, args.cy)):
            calibrated = source.read_camera_matrix(depth.shape, args.startup_timeout_ms)
        K, intrinsics_source = camera_matrix(depth.shape, args, calibrated)
        print(
            f"RGB {rgb_item[2].shape[1]}x{rgb_item[2].shape[0]} -> {rgb.shape[1]}x{rgb.shape[0]}, "
            f"depth {depth.shape[1]}x{depth.shape[0]}, sync {delta:.3f}s; "
            f"fx={K[0,0]:.2f}, fy={K[1,1]:.2f} ({intrinsics_source})",
            file=sys.stderr,
        )
        if not args.rgb_crop and rgb_item[2].shape[:2] != depth.shape:
            print(
                "warning: RGB was centre-cropped and resized to the depth grid; use "
                "--rgb-crop with measured registration for accuracy", file=sys.stderr,
            )
        if args.inspect_only:
            valid = np.isfinite(depth) & (depth >= args.min_depth) & (depth <= args.max_depth)
            preview = make_camera_preview(
                rgb, depth, args.display_scale, args.min_depth, args.max_depth, delta,
            )
            inspect_path = Path(args.inspect_output).expanduser().resolve()
            save_visualization(inspect_path, preview)
            if np.any(valid):
                values = depth[valid]
                print(
                    f"valid depth: {values.size}/{depth.size} pixels, "
                    f"range {float(values.min()):.3f}-{float(values.max()):.3f} m; "
                    f"preview: {inspect_path}",
                    file=sys.stderr,
                )
            else:
                print(f"no valid depth pixels; preview: {inspect_path}", file=sys.stderr)
            return 0
        mesh_path = Path(args.mesh).expanduser().resolve()
        if args.mesh == DEFAULT_MESH or not mesh_path.is_file():
            raise RuntimeError(f"replace the dummy --mesh path with an existing CAD file: {args.mesh}")
        window = "FoundationPose RGB-D — q quit, r manual reset"
        if not args.headless:
            cv2.namedWindow(window, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)

        yoloe_runtime = None
        latest_yoloe_mask = None
        latest_yoloe_confidence = 0.0
        latest_yoloe_iou = None
        yoloe_poor_checks = 0
        if args.init_source == "yoloe":
            yoloe_runtime = preloaded_yoloe or load_carton_yoloe(args)
            (mask, rgb_item, depth_item, delta, rgb, depth,
             latest_yoloe_confidence) = acquire_yoloe_mask(
                yoloe_runtime, source, rgb_item, depth_item, delta, rgb, depth,
                args, window, session_stop_event,
            )
            latest_yoloe_mask = mask.copy()
        else:
            mask = initial_mask(rgb, depth, args)

        foundationpose_bundle = preloaded_foundationpose or load_foundationpose(mesh_path, args)
        estimator, to_origin, bbox, mesh_vertices, draw_box, draw_axis = foundationpose_bundle
        depth_clean = depth.copy()
        depth_clean[~np.isfinite(depth_clean) | (depth_clean < args.min_depth)
                    | (depth_clean > args.max_depth)] = 0
        if not args.headless:
            registering_rgb = overlay_detector_mask_rgb(rgb, latest_yoloe_mask)
            registering_preview = make_camera_preview(
                registering_rgb, depth_clean, args.display_scale,
                args.min_depth, args.max_depth, delta
            )
            cv2.putText(
                registering_preview, "Registering object pose...", (10, 72),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (80, 255, 255), 2, cv2.LINE_AA,
            )
            show_live_window(window, registering_preview, args)
        with quiet_foundationpose_logs(args.headless and args.debug <= 0):
            pose = estimator.register(
                K=K, rgb=rgb, depth=depth_clean, ob_mask=mask,
                iteration=args.register_iters,
            )
        if not args.headless:
            # Process repaint/expose events accumulated during the blocking CUDA call.
            cv2.waitKey(1)
        if yoloe_runtime is not None:
            if args.tracking_policy == "resilient":
                return run_resilient_pose_worker(
                    args=args, source=source, runtime=yoloe_runtime,
                    estimator=estimator, initial_pose=pose, K=K,
                    intrinsics_source=intrinsics_source, to_origin=to_origin,
                    bbox=bbox, mesh_vertices=mesh_vertices, draw_box=draw_box,
                    draw_axis=draw_axis, window=window,
                    session_stop_event=session_stop_event,
                )
            return run_yoloe_pose_worker(
                args=args, source=source, runtime=yoloe_runtime,
                estimator=estimator, initial_pose=pose, K=K,
                intrinsics_source=intrinsics_source, to_origin=to_origin,
                bbox=bbox, mesh_vertices=mesh_vertices, draw_box=draw_box,
                draw_axis=draw_axis, window=window,
                session_stop_event=session_stop_event,
            )
        last_print = 0.0
        last_frame_time = None
        fps = 0.0
        mode = "yoloe-registered" if yoloe_runtime is not None else "registered"
        frame_count = 0
        output_path = Path(args.pose_output).expanduser().resolve()
        visualization_path = Path(args.visualization_output).expanduser().resolve()
        while True:
            if session_stop_event is not None and session_stop_event.is_set():
                return 0
            now = time.monotonic()
            if last_frame_time is not None:
                elapsed = max(now - last_frame_time, 1e-6)
                instantaneous_fps = 1.0 / elapsed
                fps = instantaneous_fps if fps == 0 else 0.85 * fps + 0.15 * instantaneous_fps
            last_frame_time = now
            center_pose = pose @ np.linalg.inv(to_origin)
            base_rgb = overlay_detector_mask_rgb(rgb, latest_yoloe_mask)
            if args.no_pose_mask:
                vis_rgb = base_rgb
            else:
                vis_rgb, _ = overlay_projected_cad_mask(
                    base_rgb, mesh_vertices, pose, K, args.pose_mask_alpha
                )
            vis_rgb = draw_box(K, img=vis_rgb, ob_in_cam=center_pose, bbox=bbox)
            vis_rgb = draw_axis(
                vis_rgb, ob_in_cam=center_pose, scale=max(0.03, np.max(bbox) * 0.6),
                K=K, thickness=1, transparency=0, is_input_rgb=True,
            )
            display_mode = mode
            if yoloe_runtime is not None:
                iou_text = "--" if latest_yoloe_iou is None else f"{latest_yoloe_iou:.2f}"
                display_mode = (
                    f"{mode} | YOLO {latest_yoloe_confidence:.2f} IoU {iou_text}"
                )
            dashboard = make_pose_dashboard(
                vis_rgb, depth, pose, K, args.display_scale,
                args.min_depth, args.max_depth, delta, intrinsics_source,
                display_mode, fps, include_depth=not args.no_depth_panel,
            )
            should_report = now - last_print >= args.print_period
            if should_report:
                save_and_report(pose, rgb_item[0], depth_item[0], delta,
                                intrinsics_source, output_path)
                save_visualization(visualization_path, dashboard)
                last_print = now
            key = -1
            if not args.headless:
                key = show_live_window(window, dashboard, args)
                if key in (27, ord("q")):
                    return 0

            frame_count += 1
            if args.max_frames is not None and frame_count >= args.max_frames:
                return 0

            rgb_item, depth_item, delta = source.read(1500, args.sync_tolerance)
            rgb = align_rgb_to_depth(rgb_item[2], depth_item[2], args.rgb_crop)
            depth = depth_item[2].copy()
            depth[~np.isfinite(depth) | (depth < args.min_depth) | (depth > args.max_depth)] = 0
            if key == ord("r"):
                if not args.headless:
                    cv2.waitKey(1)
                mask = initial_mask(rgb, depth, args)
                pose = estimator.register(K=K, rgb=rgb, depth=depth, ob_mask=mask,
                                          iteration=args.register_iters)
                mode = "registered"
            else:
                pose = estimator.track_one(rgb=rgb, depth=depth, K=K,
                                           iteration=args.track_iters)
                mode = "tracking"
            if not args.headless:
                # Give Qt/X11 a chance to repaint after the synchronous GPU work.
                cv2.waitKey(1)
    finally:
        source.close()
        cv2.destroyAllWindows()


def save_worker_lifecycle(path: Path, **values) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    payload = {"timestamp": time.time(), **values}
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def run_service_worker(args: argparse.Namespace) -> int:
    """Keep GPU models warm and create camera subscriptions only per session.

    The lightweight supervisor owns the public DDS control plane.  It signals
    this worker with SIGUSR2=Start, SIGHUP=Stop session, and SIGUSR1=Reset pose.
    Terminating the worker is the model-unload operation and releases its CUDA
    context reliably.
    """
    if args.init_source != "yoloe" or not args.headless:
        raise ValueError("--service-worker requires --init-source yoloe --headless")
    if not hasattr(signal, "SIGUSR2") or not hasattr(signal, "SIGHUP"):
        raise RuntimeError("service-worker lifecycle requires POSIX signals")

    lifecycle_path = Path(args.lifecycle_output).expanduser().resolve()
    SERVICE_START_REQUESTED.clear()
    SERVICE_STOP_REQUESTED.clear()
    MANUAL_RESET_REQUESTED.clear()
    signal.signal(signal.SIGUSR1, lambda _signum, _frame: MANUAL_RESET_REQUESTED.set())
    signal.signal(signal.SIGUSR2, lambda _signum, _frame: SERVICE_START_REQUESTED.set())
    signal.signal(signal.SIGHUP, lambda _signum, _frame: SERVICE_STOP_REQUESTED.set())

    mesh_path = Path(args.mesh).expanduser().resolve()
    if args.mesh == DEFAULT_MESH or not mesh_path.is_file():
        raise RuntimeError(f"replace the dummy --mesh path with an existing CAD file: {args.mesh}")

    save_worker_lifecycle(
        lifecycle_path, model_state="loading", session_state="idle", error="",
        pid=os.getpid(),
    )
    yoloe_runtime = load_carton_yoloe(args)
    foundationpose_bundle = load_foundationpose(mesh_path, args)
    print("FOUNDATIONPOSE_WORKER_READY", file=sys.stderr, flush=True)

    last_error = ""
    while True:
        save_worker_lifecycle(
            lifecycle_path, model_state="warm", session_state="warm_idle",
            error=last_error, pid=os.getpid(),
        )
        while not SERVICE_START_REQUESTED.wait(0.5):
            pass
        SERVICE_START_REQUESTED.clear()
        SERVICE_STOP_REQUESTED.clear()
        MANUAL_RESET_REQUESTED.clear()
        save_worker_lifecycle(
            lifecycle_path, model_state="warm", session_state="starting",
            error="", pid=os.getpid(),
        )
        try:
            run_tracking_session(
                args,
                preloaded_yoloe=yoloe_runtime,
                preloaded_foundationpose=foundationpose_bundle,
                session_stop_event=SERVICE_STOP_REQUESTED,
            )
            last_error = ""
        except InterruptedError:
            last_error = ""
        except (RuntimeError, ValueError) as exc:
            last_error = str(exc)
            print(f"tracking session ended: {exc}", file=sys.stderr, flush=True)
        finally:
            SERVICE_STOP_REQUESTED.clear()
            MANUAL_RESET_REQUESTED.clear()


def main() -> int:
    args = arguments()
    if args.service_worker:
        return run_service_worker(args)
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda _signum, _frame: MANUAL_RESET_REQUESTED.set())
    return run_tracking_session(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
    except (RuntimeError, ValueError) as exc:
        print(f"fatal: {exc}", file=sys.stderr)
        raise SystemExit(2)
