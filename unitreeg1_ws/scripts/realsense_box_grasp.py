#!/usr/bin/env python3
"""Detect a box top from USB or dashboard DDS depth and show pre-grasps.

This is perception-only: it never publishes robot or hand commands.  The two
poses straddle the shorter edge of the detected top face.  They are pre-grasp
hypotheses, not collision-checked executable grasps.
"""

import argparse
import importlib
import json
import math
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass

try:
    import cv2
    import numpy as np
except ImportError as exc:
    print(f"fatal: missing dependency: {exc}", file=sys.stderr)
    print("Install numpy and opencv-python.", file=sys.stderr)
    raise SystemExit(2)

rs = None


def require_realsense():
    global rs
    if rs is None:
        try:
            rs = importlib.import_module("pyrealsense2")
        except ImportError as exc:
            raise RuntimeError("pyrealsense2 is required only for --source usb") from exc
    return rs


@dataclass
class Detection:
    center: np.ndarray
    long_axis: np.ndarray
    short_axis: np.ndarray
    normal: np.ndarray
    long_m: float
    short_m: float
    distance_m: float
    grasp_axis: np.ndarray
    grasp_span_m: float
    edge_gradient_m: float
    grasp_edges_px: tuple[np.ndarray, np.ndarray]
    contour: np.ndarray
    plane: tuple[np.ndarray, float]


@dataclass
class Intrinsics:
    width: int
    height: int
    fx: float
    fy: float
    ppx: float
    ppy: float


def arguments() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", choices=("dds", "usb"), default="dds",
                   help="dashboard DDS (default) or direct RealSense USB")
    p.add_argument("--serial", help="required camera serial when several are attached")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--min-depth", type=float, default=0.25, help="accepted Z depth [m]")
    p.add_argument("--max-depth", type=float, default=1.50, help="accepted Z depth [m]")
    p.add_argument("--plane-tol", type=float, default=0.008, help="plane inlier tolerance [m]")
    p.add_argument("--min-box-side", type=float, default=0.04)
    p.add_argument("--max-box-side", type=float, default=0.60)
    p.add_argument("--min-area-px", type=int,
                   help="default: 80 for DDS, 1200 for USB")
    p.add_argument("--min-rectangularity", type=float, default=0.72)
    p.add_argument("--max-planes", type=int, default=4)
    p.add_argument("--ransac-iters", type=int, default=70)
    p.add_argument("--sample-step", type=int,
                   help="default: 1 for DDS, 4 for USB")
    p.add_argument("--roi", default="0.08,0.08,0.92,0.92",
                   help="normalized x0,y0,x1,y1 detection ROI")
    p.add_argument("--grasp-clearance", type=float, default=0.05,
                   help="hand offset beyond each selected high-gradient edge [m]")
    p.add_argument("--min-edge-gradient", type=float, default=0.025,
                   help="minimum median depth jump at both grasp edges [m]")
    p.add_argument("--startup-timeout-ms", type=int, default=3000)
    p.add_argument("--list-devices", action="store_true")
    p.add_argument("--dds-interface", help="robot LAN interface; auto-detected by default")
    p.add_argument("--dds-domain", type=int, default=0)
    p.add_argument("--dds-topic", default="rt/dashboard/camera_depth_raw")
    p.add_argument("--horizontal-fov-deg", type=float, default=87.0,
                   help="used to approximate DDS-grid intrinsics")
    p.add_argument("--vertical-fov-deg", type=float, default=58.0,
                   help="used to approximate DDS-grid intrinsics")
    p.add_argument("--fx", type=float, help="calibrated focal length in DDS-grid pixels")
    p.add_argument("--fy", type=float, help="calibrated focal length in DDS-grid pixels")
    p.add_argument("--ppx", type=float, help="calibrated principal X in DDS-grid pixels")
    p.add_argument("--ppy", type=float, help="calibrated principal Y in DDS-grid pixels")
    p.add_argument("--display-scale", type=int, default=4,
                   help="nearest-neighbor enlargement for low-resolution DDS display")
    p.add_argument("--fullscreen", action="store_true",
                   help="show the OpenCV visualization fullscreen")
    p.add_argument("--headless", action="store_true", help="process/print without OpenCV window")
    return p.parse_args()


def device_records() -> list[tuple[str, str]]:
    require_realsense()
    try:
        context = rs.context()
        devices = list(context.query_devices())
    except RuntimeError as exc:
        raise RuntimeError(f"cannot access USB/RealSense backend: {exc}") from exc
    records = []
    for dev in devices:
        name = dev.get_info(rs.camera_info.name)
        serial = dev.get_info(rs.camera_info.serial_number)
        records.append((serial, name))
    return records


def choose_device(serial: str | None) -> str:
    records = device_records()
    if not records:
        raise RuntimeError("no RealSense camera found on USB")
    if serial:
        if serial not in {item[0] for item in records}:
            found = ", ".join(item[0] for item in records)
            raise RuntimeError(f"RealSense serial {serial!r} not found (found: {found})")
        return serial
    if len(records) > 1:
        found = ", ".join(f"{name} [{sn}]" for sn, name in records)
        raise RuntimeError(f"multiple RealSense cameras found; pass --serial ({found})")
    return records[0][0]


def start_camera(args: argparse.Namespace, serial: str):
    require_realsense()
    pipeline = rs.pipeline()
    config = rs.config()
    config.enable_device(serial)
    config.enable_stream(rs.stream.depth, args.width, args.height, rs.format.z16, args.fps)
    config.enable_stream(rs.stream.color, args.width, args.height, rs.format.bgr8, args.fps)
    try:
        profile = pipeline.start(config)
        # Failure here distinguishes a present-but-not-streaming/occupied camera.
        pipeline.wait_for_frames(args.startup_timeout_ms)
    except RuntimeError as exc:
        try:
            pipeline.stop()
        except RuntimeError:
            pass
        raise RuntimeError(
            f"could not open/start RealSense {serial}; it may be disconnected, "
            f"permission-denied, or occupied by another process: {exc}"
        ) from exc
    sensor = profile.get_device().first_depth_sensor()
    return pipeline, rs.align(rs.stream.color), sensor.get_depth_scale()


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


def approximate_intrinsics(shape: tuple[int, int], args: argparse.Namespace) -> Intrinsics:
    rows, cols = shape
    supplied = (args.fx, args.fy, args.ppx, args.ppy)
    if any(value is not None for value in supplied):
        if not all(value is not None and value > 0 for value in supplied[:2]) \
                or args.ppx is None or args.ppy is None:
            raise ValueError("provide all of --fx --fy --ppx --ppy together")
        return Intrinsics(cols, rows, args.fx, args.fy, args.ppx, args.ppy)
    hfov = math.radians(args.horizontal_fov_deg)
    vfov = math.radians(args.vertical_fov_deg)
    if not (0 < hfov < math.pi and 0 < vfov < math.pi):
        raise ValueError("DDS field-of-view values must be between 0 and 180 degrees")
    return Intrinsics(
        cols, rows,
        (cols * 0.5) / math.tan(hfov * 0.5),
        (rows * 0.5) / math.tan(vfov * 0.5),
        (cols - 1) * 0.5,
        (rows - 1) * 0.5,
    )


class DdsDepthSource:
    """Latest-frame subscriber for the dashboard's bare Unitree DDS topic."""

    def __init__(self, args: argparse.Namespace):
        try:
            from cyclonedds.idl import IdlStruct
            import cyclonedds.idl.types as types
            from unitree_sdk2py.core.channel import (
                ChannelFactoryInitialize, ChannelSubscriber,
            )
        except ImportError as exc:
            raise RuntimeError(
                f"DDS mode needs cyclonedds and unitree_sdk2py: {exc}"
            ) from exc

        @dataclass
        class DepthRaw(IdlStruct, typename="g1_dashboard.msg.dds_.DepthRaw_"):
            ts: types.float64
            frame_id: types.uint32
            data: types.sequence[types.uint8]

        self._lock = threading.Lock()
        self._event = threading.Event()
        self._latest = None
        self._error = None
        self._last_read_id = None
        interface = args.dds_interface or detect_robot_interface()
        try:
            ChannelFactoryInitialize(args.dds_domain, interface)
            self._subscriber = ChannelSubscriber(args.dds_topic, DepthRaw)
            self._subscriber.Init(self._on_message, 1)
        except Exception as exc:
            raise RuntimeError(
                f"cannot subscribe to {args.dds_topic} on domain {args.dds_domain}/"
                f"{interface}: {exc}"
            ) from exc
        self.description = f"DDS {args.dds_topic}, domain {args.dds_domain}, {interface}"

    def _on_message(self, message) -> None:
        try:
            raw = bytes(message.data)
            if len(raw) < 4:
                raise ValueError(f"payload is only {len(raw)} bytes")
            rows, cols = np.frombuffer(raw, dtype="<u2", count=2)
            rows, cols = int(rows), int(cols)
            expected = 4 + rows * cols * 4
            if rows <= 0 or cols <= 0 or len(raw) != expected:
                raise ValueError(
                    f"payload is {len(raw)} bytes; expected {expected} for {rows}x{cols}"
                )
            depth = np.frombuffer(raw, dtype="<f4", count=rows * cols, offset=4)
            depth = depth.reshape(rows, cols)
            with self._lock:
                self._latest = (int(message.frame_id), float(message.ts), depth)
                self._error = None
            self._event.set()
        except Exception as exc:
            with self._lock:
                self._error = str(exc)
            self._event.set()

    def read(self, timeout_ms: int):
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            with self._lock:
                error = self._error
                latest = self._latest
            if error:
                raise RuntimeError(f"invalid DDS depth message: {error}")
            if latest is not None and latest[0] != self._last_read_id:
                self._last_read_id = latest[0]
                return latest
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._event.wait(remaining):
                raise RuntimeError("DDS depth frame did not arrive before timeout")
            self._event.clear()

    def close(self) -> None:
        try:
            self._subscriber.Close()
        except Exception:
            # CycloneDDS may already be tearing down after Ctrl+C/SIGINT.
            pass


def point_image(depth_m: np.ndarray, intr) -> np.ndarray:
    yy, xx = np.indices(depth_m.shape, dtype=np.float32)
    x = (xx - intr.ppx) * depth_m / intr.fx
    y = (yy - intr.ppy) * depth_m / intr.fy
    return np.dstack((x, y, depth_m))


def fit_plane_ransac(points: np.ndarray, iterations: int, tol: float, rng):
    if len(points) < 3:
        return None
    best = None
    for _ in range(iterations):
        a, b, c = points[rng.choice(len(points), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        norm = np.linalg.norm(normal)
        if norm < 1e-7:
            continue
        normal /= norm
        d = -float(normal @ a)
        inliers = np.abs(points @ normal + d) < tol
        score = int(inliers.sum())
        if best is None or score > best[0]:
            best = score, normal, d, inliers
    if best is None:
        return None
    _, _, _, inliers = best
    if inliers.sum() < 3:
        return None
    # SVD refinement makes pose axes less jittery than the three-point model.
    cloud = points[inliers]
    center = cloud.mean(axis=0)
    _, _, vh = np.linalg.svd(cloud - center, full_matrices=False)
    normal = vh[-1]
    if normal[2] > 0:  # outward top-face normal points generally toward camera
        normal = -normal
    d = -float(normal @ center)
    refined = np.abs(points @ normal + d) < tol
    return normal, d, refined


def ray_plane(u: float, v: float, intr, normal: np.ndarray, d: float):
    ray = np.array([(u - intr.ppx) / intr.fx, (v - intr.ppy) / intr.fy, 1.0])
    denom = float(normal @ ray)
    if abs(denom) < 1e-6:
        return None
    scale = -d / denom
    return ray * scale if scale > 0 else None


def edge_depth_gradient(depth: np.ndarray, p0: np.ndarray, p1: np.ndarray) -> float:
    """Median metric depth jump across one image-space rectangle edge."""
    edge = p1 - p0
    length = float(np.linalg.norm(edge))
    if length < 4.0:
        return 0.0
    normal = np.array([-edge[1], edge[0]], dtype=np.float64) / length
    # Two pixels reaches across noisy/morphologically softened boundaries on
    # the dashboard's 106x60 grid without sampling too far into nearby clutter.
    offset = 2.0
    count = int(np.clip(length, 8, 64))
    gradients = []
    h, w = depth.shape
    for alpha in np.linspace(0.12, 0.88, count):
        point = p0 + alpha * edge
        plus = np.rint(point + normal * offset).astype(int)
        minus = np.rint(point - normal * offset).astype(int)
        if not (0 <= plus[0] < w and 0 <= plus[1] < h
                and 0 <= minus[0] < w and 0 <= minus[1] < h):
            continue
        za = float(depth[plus[1], plus[0]])
        zb = float(depth[minus[1], minus[0]])
        if math.isfinite(za) and math.isfinite(zb) and za > 0 and zb > 0:
            gradients.append(abs(za - zb))
    if len(gradients) < max(3, count // 3):
        return 0.0
    return float(np.median(gradients))


def plane_candidates(points: np.ndarray, valid: np.ndarray, roi: tuple[int, ...],
                     intr, args: argparse.Namespace) -> list[Detection]:
    x0, y0, x1, y1 = roi
    sampled_mask = np.zeros(valid.shape, dtype=bool)
    sampled_mask[y0:y1:args.sample_step, x0:x1:args.sample_step] = True
    sample_uv = np.argwhere(valid & sampled_mask)
    sample_points = points[sample_uv[:, 0], sample_uv[:, 1]]
    remaining = np.ones(len(sample_points), dtype=bool)
    rng = np.random.default_rng(7)
    detections: list[Detection] = []

    for _ in range(args.max_planes):
        active = sample_points[remaining]
        if len(active) < max(80, args.min_area_px // (args.sample_step ** 2)):
            break
        model = fit_plane_ransac(active, args.ransac_iters, args.plane_tol, rng)
        if model is None:
            break
        normal, d, active_inliers = model
        active_indices = np.flatnonzero(remaining)
        remaining[active_indices[active_inliers]] = False

        # Reject edge-on planes; a usable box top must expose area to the camera.
        if abs(normal[2]) < 0.35:
            continue
        residual = np.abs(points @ normal + d)
        mask = ((residual < args.plane_tol) & valid).astype(np.uint8) * 255
        roi_mask = np.zeros_like(mask)
        roi_mask[y0:y1, x0:x1] = mask[y0:y1, x0:x1]
        kernel = np.ones((5, 5), np.uint8)
        roi_mask = cv2.morphologyEx(roi_mask, cv2.MORPH_CLOSE, kernel)
        roi_mask = cv2.morphologyEx(roi_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(roi_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < args.min_area_px:
                continue
            rect = cv2.minAreaRect(contour)
            rw, rh = rect[1]
            rect_area = rw * rh
            if rect_area <= 0 or area / rect_area < args.min_rectangularity:
                continue
            corners_px = cv2.boxPoints(rect)
            # A border-touching dominant plane is normally the table, not a box.
            margin = 4
            if (corners_px[:, 0].min() <= x0 + margin or corners_px[:, 0].max() >= x1 - margin
                    or corners_px[:, 1].min() <= y0 + margin or corners_px[:, 1].max() >= y1 - margin):
                continue
            corners = [ray_plane(u, v, intr, normal, d) for u, v in corners_px]
            center = ray_plane(*rect[0], intr, normal, d)
            if center is None or any(p is None for p in corners):
                continue
            corners = np.asarray(corners)
            edge_a = corners[1] - corners[0]
            edge_b = corners[2] - corners[1]
            len_a, len_b = np.linalg.norm(edge_a), np.linalg.norm(edge_b)
            short_m, long_m = sorted((float(len_a), float(len_b)))
            if short_m < args.min_box_side or long_m > args.max_box_side:
                continue
            if not (args.min_depth <= center[2] <= args.max_depth):
                continue
            long_axis = edge_a / len_a if len_a >= len_b else edge_b / len_b
            long_axis -= normal * float(long_axis @ normal)
            long_axis /= np.linalg.norm(long_axis)
            short_axis = np.cross(normal, long_axis)
            short_axis /= np.linalg.norm(short_axis)

            # Score the two opposing edge pairs. Use the weaker edge in each
            # pair so one strong clutter boundary cannot choose a grasp alone.
            edge_scores = [
                edge_depth_gradient(points[:, :, 2], corners_px[i], corners_px[(i + 1) % 4])
                for i in range(4)
            ]
            pair_candidates = (
                (min(edge_scores[0], edge_scores[2]), 0, 2),
                (min(edge_scores[1], edge_scores[3]), 1, 3),
            )
            edge_gradient, edge_i, edge_j = max(pair_candidates, key=lambda item: item[0])
            if edge_gradient < args.min_edge_gradient:
                continue
            mid_i_px = 0.5 * (corners_px[edge_i] + corners_px[(edge_i + 1) % 4])
            mid_j_px = 0.5 * (corners_px[edge_j] + corners_px[(edge_j + 1) % 4])
            mid_i = ray_plane(*mid_i_px, intr, normal, d)
            mid_j = ray_plane(*mid_j_px, intr, normal, d)
            if mid_i is None or mid_j is None:
                continue
            grasp_delta = mid_j - mid_i
            grasp_span = float(np.linalg.norm(grasp_delta))
            if grasp_span < args.min_box_side:
                continue
            grasp_axis = grasp_delta / grasp_span
            grasp_edges = (
                np.asarray([corners_px[edge_i], corners_px[(edge_i + 1) % 4]]),
                np.asarray([corners_px[edge_j], corners_px[(edge_j + 1) % 4]]),
            )
            detections.append(Detection(
                center, long_axis, short_axis, normal, long_m, short_m,
                float(center[2]), grasp_axis, grasp_span, edge_gradient,
                grasp_edges, contour, (normal, d),
            ))
    return detections


def hand_poses(det: Detection, clearance: float):
    offset = 0.5 * det.grasp_span_m + clearance
    poses = []
    # A camera-only detector cannot safely assign the robot's anatomical left
    # and right arms. That assignment belongs after camera-to-base TF.
    for name, sign in (("hand_a", 1.0), ("hand_b", -1.0)):
        position = det.center + sign * offset * det.grasp_axis
        approach = -sign * det.grasp_axis  # hand +X points inward
        up = det.normal
        lateral = np.cross(up, approach)
        lateral /= np.linalg.norm(lateral)
        up = np.cross(approach, lateral)
        poses.append((name, position, np.column_stack((approach, lateral, up))))
    return poses


def rotation_quaternion(r: np.ndarray) -> list[float]:
    # Stable matrix-to-quaternion conversion, output ROS ordering x,y,z,w.
    q = np.empty(4)
    trace = np.trace(r)
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        q[:] = ((r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s,
                (r[1, 0] - r[0, 1]) / s, 0.25 * s)
    else:
        i = int(np.argmax(np.diag(r)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(max(1e-12, 1 + r[i, i] - r[j, j] - r[k, k])) * 2
        q[i] = 0.25 * s
        q[3] = (r[k, j] - r[j, k]) / s
        q[j] = (r[j, i] + r[i, j]) / s
        q[k] = (r[k, i] + r[i, k]) / s
    return [round(float(v), 6) for v in q]


def project(point: np.ndarray, intr) -> tuple[int, int] | None:
    if point[2] <= 0:
        return None
    u = intr.fx * float(point[0]) / float(point[2]) + intr.ppx
    v = intr.fy * float(point[1]) / float(point[2]) + intr.ppy
    return int(round(u)), int(round(v))


def draw_pose(image: np.ndarray, origin: np.ndarray, rotation: np.ndarray, intr,
              label: str) -> None:
    p0 = project(origin, intr)
    if p0 is None:
        return
    colors = ((0, 0, 255), (0, 255, 0), (255, 0, 0))
    for axis, color in zip(rotation.T, colors):
        p1 = project(origin + axis * 0.07, intr)
        if p1:
            cv2.arrowedLine(image, p0, p1, color, 2, tipLength=0.2)
    cv2.putText(image, label, (p0[0] + 5, p0[1] - 5),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)


def depth_visualization(depth: np.ndarray, valid: np.ndarray,
                        args: argparse.Namespace) -> np.ndarray:
    clipped = np.clip(depth, args.min_depth, args.max_depth)
    depth_u8 = ((clipped - args.min_depth) * 255.0 /
                (args.max_depth - args.min_depth)).astype(np.uint8)
    image = cv2.applyColorMap(255 - depth_u8, cv2.COLORMAP_TURBO)
    image[~valid] = 0
    return image


def create_display_window(name: str, fullscreen: bool) -> None:
    flags = cv2.WINDOW_NORMAL
    if hasattr(cv2, "WINDOW_GUI_NORMAL"):
        flags |= cv2.WINDOW_GUI_NORMAL
    cv2.namedWindow(name, flags)
    if fullscreen:
        cv2.setWindowProperty(name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)


def process_frame(depth: np.ndarray, color: np.ndarray | None, intr,
                  roi_norm: tuple[float, ...], args: argparse.Namespace,
                  last_report: float, source_frame_id: int | None = None):
    h, w = depth.shape
    if color is None:
        valid_for_display = np.isfinite(depth) & (depth > 0)
        color = depth_visualization(depth, valid_for_display, args)
    else:
        color = color.copy()
    valid = np.isfinite(depth) & (depth >= args.min_depth) & (depth <= args.max_depth)
    roi = (int(roi_norm[0] * w), int(roi_norm[1] * h),
           int(roi_norm[2] * w), int(roi_norm[3] * h))
    points = point_image(depth, intr)
    candidates = plane_candidates(points, valid, roi, intr, args)
    detection = min(candidates, key=lambda d: d.distance_m) if candidates else None

    x0, y0, x1, y1 = roi
    line_width = 1 if args.source == "dds" else 2
    cv2.rectangle(color, (x0, y0), (x1, y1), (160, 160, 160), line_width)
    if detection:
        cv2.drawContours(color, [detection.contour], -1, (0, 255, 255), line_width)
        for edge in detection.grasp_edges_px:
            p0 = tuple(np.rint(edge[0]).astype(int))
            p1 = tuple(np.rint(edge[1]).astype(int))
            cv2.line(color, p0, p1, (255, 0, 255), max(1, line_width + 1))
        poses = hand_poses(detection, args.grasp_clearance)
        box_r = np.column_stack((detection.long_axis, detection.short_axis, detection.normal))
        draw_pose(color, detection.center, box_r, intr, "box")
        for name, position, rotation in poses:
            draw_pose(color, position, rotation, intr, name)
        text = (f"BOX {detection.long_m:.3f}x{detection.short_m:.3f}m "
                f"Z={detection.distance_m:.3f}m")
        cv2.putText(color, text, (3, 12 if h < 200 else 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.28 if h < 200 else 0.62,
                    (0, 255, 255), 1 if h < 200 else 2, cv2.LINE_AA)
        now = time.monotonic()
        if now - last_report >= 1.0:
            output = {
                "frame_id": "camera_depth_optical_frame",
                "source_frame_id": source_frame_id,
                "intrinsics": "calibrated" if args.fx is not None else "fov_approximation",
                "box_size_m": [round(detection.long_m, 4), round(detection.short_m, 4)],
                "grasp_span_m": round(detection.grasp_span_m, 4),
                "edge_gradient_m": round(detection.edge_gradient_m, 4),
                "hands": {},
            }
            for name, position, rotation in poses:
                output["hands"][name] = {
                    "position_m": [round(float(v), 5) for v in position],
                    "quaternion_xyzw": rotation_quaternion(rotation),
                }
            print(json.dumps(output), flush=True)
            last_report = now
    else:
        cv2.putText(color, "NO VALID BOX PLANE", (3, 12 if h < 200 else 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.28 if h < 200 else 0.62,
                    (0, 0, 255), 1 if h < 200 else 2, cv2.LINE_AA)
    return color, last_report


def run_dds(args: argparse.Namespace, roi_norm: tuple[float, ...]) -> int:
    source = DdsDepthSource(args)
    print(f"Subscribing to {source.description} ...", file=sys.stderr)
    last_report = 0.0
    try:
        frame_id, _, depth = source.read(args.startup_timeout_ms)
        intr = approximate_intrinsics(depth.shape, args)
        print(
            f"DDS depth live: {depth.shape[1]}x{depth.shape[0]}, "
            f"fx={intr.fx:.2f}, fy={intr.fy:.2f}", file=sys.stderr,
        )
        window_name = "DDS metric depth box pre-grasp"
        if not args.headless:
            create_display_window(window_name, args.fullscreen)
        while True:
            display, last_report = process_frame(
                depth, None, intr, roi_norm, args, last_report, frame_id
            )
            if not args.headless:
                scale = max(1, args.display_scale)
                if scale > 1:
                    display = cv2.resize(
                        display, None, fx=scale, fy=scale,
                        interpolation=cv2.INTER_NEAREST,
                    )
                cv2.imshow(window_name, display)
                if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                    return 0
            frame_id, _, depth = source.read(1500)
            if depth.shape != (intr.height, intr.width):
                intr = approximate_intrinsics(depth.shape, args)
    finally:
        source.close()
        cv2.destroyAllWindows()


def run_usb(args: argparse.Namespace, roi_norm: tuple[float, ...]) -> int:
    serial = choose_device(args.serial)
    print(f"Opening RealSense {serial} ...", file=sys.stderr)
    pipeline, align, depth_scale = start_camera(args, serial)
    last_report = 0.0
    window_name = "RealSense box pre-grasp (color | depth)"
    if not args.headless:
        create_display_window(window_name, args.fullscreen)
    try:
        while True:
            try:
                frames = align.process(pipeline.wait_for_frames(1000))
            except RuntimeError as exc:
                raise RuntimeError(f"camera stream stopped or USB device disappeared: {exc}") from exc
            depth_frame, color_frame = frames.get_depth_frame(), frames.get_color_frame()
            if not depth_frame or not color_frame:
                raise RuntimeError("camera returned an incomplete aligned frame set")
            depth = np.asanyarray(depth_frame.get_data()).astype(np.float32) * depth_scale
            color = np.asanyarray(color_frame.get_data())
            intr = depth_frame.profile.as_video_stream_profile().intrinsics
            display, last_report = process_frame(
                depth, color, intr, roi_norm, args, last_report
            )
            if not args.headless:
                valid = np.isfinite(depth) & (depth >= args.min_depth) & (depth <= args.max_depth)
                display = np.hstack((display, depth_visualization(depth, valid, args)))
                cv2.imshow(window_name, display)
                if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                    return 0
    finally:
        pipeline.stop()
        cv2.destroyAllWindows()


def main() -> int:
    args = arguments()
    if not (0 < args.min_depth < args.max_depth):
        raise ValueError("require 0 < --min-depth < --max-depth")
    roi_norm = tuple(float(v) for v in args.roi.split(","))
    if len(roi_norm) != 4 or not (0 <= roi_norm[0] < roi_norm[2] <= 1
                                  and 0 <= roi_norm[1] < roi_norm[3] <= 1):
        raise ValueError("--roi must be normalized x0,y0,x1,y1 within [0,1]")
    args.min_area_px = args.min_area_px or (80 if args.source == "dds" else 1200)
    args.sample_step = args.sample_step or (1 if args.source == "dds" else 4)
    if args.min_area_px <= 0 or args.sample_step <= 0:
        raise ValueError("--min-area-px and --sample-step must be positive")
    if args.list_devices:
        for sn, name in device_records():
            print(f"{sn}\t{name}")
        return 0
    return run_dds(args, roi_norm) if args.source == "dds" else run_usb(args, roi_norm)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
    except (RuntimeError, ValueError) as exc:
        print(f"fatal: {exc}", file=sys.stderr)
        raise SystemExit(2)
