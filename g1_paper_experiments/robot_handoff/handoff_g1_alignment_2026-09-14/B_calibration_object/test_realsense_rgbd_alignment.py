#!/usr/bin/env python3
"""Validate direct RealSense RGB-D alignment and camera calibration.

The script opens one D435i, maps depth onto the color pixel grid with the
factory calibration exposed by ``pyrealsense2``, displays or saves a diagnostic
dashboard, and exports calibration and timing statistics. It does not use DDS
or FoundationPose. A calibrated UV/z-buffer path is used because this device's
CUDA-enabled librealsense build throws inside ``rs.align``.
"""

import argparse
import json
from pathlib import Path
import statistics
import sys
import time

import cv2
import numpy as np

try:
    import pyrealsense2 as rs
except ImportError as exc:
    raise SystemExit(
        "pyrealsense2 is missing; run this with the system Python that owns "
        "the RealSense binding (currently /usr/bin/python3)."
    ) from exc


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="camera serial; default: first D435i")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--frames", type=int, default=120,
                        help="number of measured frames after warm-up")
    parser.add_argument("--warmup-frames", type=int, default=30)
    parser.add_argument("--min-depth", type=float, default=0.15)
    parser.add_argument("--max-depth", type=float, default=4.0)
    parser.add_argument("--headless", action="store_true",
                        help="save results without opening an OpenCV window")
    parser.add_argument("--rs-debug", action="store_true",
                        help="enable verbose librealsense console logging")
    parser.add_argument(
        "--output-dir",
        default="third_party/FoundationPose/debug_alignment",
        help="directory for RGB, depth, dashboard, and calibration report",
    )
    return parser.parse_args()


def intrinsics_dict(intr):
    return {
        "width": int(intr.width),
        "height": int(intr.height),
        "fx": float(intr.fx),
        "fy": float(intr.fy),
        "cx": float(intr.ppx),
        "cy": float(intr.ppy),
        "model": str(intr.model),
        "coefficients": [float(value) for value in intr.coeffs],
        "K": [
            [float(intr.fx), 0.0, float(intr.ppx)],
            [0.0, float(intr.fy), float(intr.ppy)],
            [0.0, 0.0, 1.0],
        ],
    }


def extrinsics_dict(extr):
    # rs2_extrinsics stores its rotation in column-major order.
    rotation = np.asarray(extr.rotation, dtype=np.float64).reshape(3, 3, order="F")
    translation = np.asarray(extr.translation, dtype=np.float64)
    return {
        "rotation": rotation.tolist(),
        "translation_m": translation.tolist(),
    }


def align_depth_to_color(depth_frame, color_frame, depth_scale, depth_intr,
                         color_intr, depth_to_color):
    """Align metric Z to RGB pixels using factory calibration and a z-buffer."""
    depth_raw = np.asanyarray(depth_frame.get_data())
    depth_m = depth_raw.astype(np.float32) * depth_scale
    color_height = int(color_frame.get_height())
    color_width = int(color_frame.get_width())

    # Both active D435i profiles report zero distortion coefficients, so these
    # are the exact RealSense pinhole deprojection/projection equations. Refuse
    # to silently approximate if a future camera/profile reports distortion.
    if max(abs(float(value)) for value in depth_intr.coeffs) > 1e-8:
        raise RuntimeError("CPU fallback requires zero depth distortion coefficients")
    if max(abs(float(value)) for value in color_intr.coeffs) > 1e-8:
        raise RuntimeError("CPU fallback requires zero color distortion coefficients")

    grid_v, grid_u = np.indices(depth_m.shape, dtype=np.float32)
    z = depth_m.reshape(-1)
    x = ((grid_u - depth_intr.ppx) / depth_intr.fx * depth_m).reshape(-1)
    y = ((grid_v - depth_intr.ppy) / depth_intr.fy * depth_m).reshape(-1)
    vertices_depth = np.stack([x, y, z], axis=1)

    rotation = np.asarray(depth_to_color.rotation, dtype=np.float32).reshape(
        3, 3, order="F"
    )
    translation = np.asarray(depth_to_color.translation, dtype=np.float32)
    vertices_color = vertices_depth @ rotation.T + translation
    z_color = vertices_color[:, 2]
    finite = np.isfinite(vertices_color).all(axis=1) & (z > 0) & (z_color > 0)
    projected_u = color_intr.fx * vertices_color[:, 0] / np.maximum(z_color, 1e-9)
    projected_u += color_intr.ppx
    projected_v = color_intr.fy * vertices_color[:, 1] / np.maximum(z_color, 1e-9)
    projected_v += color_intr.ppy

    aligned = np.full(color_height * color_width, np.inf, dtype=np.float32)
    # One depth pixel covers roughly 1.4 x 1.4 color pixels for this profile.
    # A 2x2 conservative splat matches rs.align's filled-pixel behavior while
    # the minimum operation preserves the nearer surface at occlusions.
    base_u = np.floor(projected_u).astype(np.int32)
    base_v = np.floor(projected_v).astype(np.int32)
    for dv in (0, 1):
        for du in (0, 1):
            target_u = base_u + du
            target_v = base_v + dv
            inside = finite & (target_u >= 0) & (target_u < color_width)
            inside &= (target_v >= 0) & (target_v < color_height)
            target = target_v[inside] * color_width + target_u[inside]
            np.minimum.at(aligned, target, z_color[inside])
    aligned[~np.isfinite(aligned)] = 0
    return aligned.reshape(color_height, color_width)


def depth_color_panel(depth_m, valid, minimum, maximum):
    normalized = np.zeros(depth_m.shape, dtype=np.uint8)
    normalized[valid] = np.clip(
        np.round(255.0 * (maximum - depth_m[valid]) / (maximum - minimum)),
        0,
        255,
    ).astype(np.uint8)
    panel = cv2.applyColorMap(normalized, cv2.COLORMAP_TURBO)
    panel[~valid] = 0
    return panel


def edge_alignment_panel(rgb_bgr, depth_m, valid):
    """Overlay RGB edges and metric-depth discontinuities for visual checking."""
    gray = cv2.cvtColor(rgb_bgr, cv2.COLOR_BGR2GRAY)
    rgb_edges = cv2.Canny(gray, 60, 150) > 0
    safe_depth = np.where(valid, depth_m, 0.0).astype(np.float32)
    dx = cv2.Sobel(safe_depth, cv2.CV_32F, 1, 0, ksize=3)
    dy = cv2.Sobel(safe_depth, cv2.CV_32F, 0, 1, ksize=3)
    depth_gradient = np.hypot(dx, dy)
    stable_valid = cv2.erode(valid.astype(np.uint8), None, iterations=1).astype(bool)
    depth_edges = stable_valid & (depth_gradient > 0.08)

    panel = (rgb_bgr.astype(np.float32) * 0.42).astype(np.uint8)
    panel[rgb_edges] = (0, 255, 0)       # RGB edges: green
    panel[depth_edges] = (255, 0, 255)   # Depth edges: magenta
    overlap = rgb_edges & cv2.dilate(depth_edges.astype(np.uint8), None) .astype(bool)
    panel[overlap] = (255, 255, 255)     # Agreement: white
    score = float(np.count_nonzero(overlap)) / max(np.count_nonzero(depth_edges), 1)
    return panel, score


def dashboard(rgb_bgr, depth_m, valid, minimum, maximum, fps, delta_ms, score):
    depth_panel = depth_color_panel(depth_m, valid, minimum, maximum)
    edge_panel, current_score = edge_alignment_panel(rgb_bgr, depth_m, valid)
    if score is None:
        score = current_score
    image = np.concatenate([rgb_bgr, depth_panel, edge_panel], axis=1)
    overlay = image.copy()
    cv2.rectangle(overlay, (0, 0), (image.shape[1], 74), (10, 10, 10), -1)
    cv2.addWeighted(overlay, 0.78, image, 0.22, 0, image)
    cv2.putText(
        image,
        f"RealSense depth aligned to color | {fps:.1f} FPS | RGB-depth delta {delta_ms:.2f} ms",
        (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (100, 255, 100), 1, cv2.LINE_AA,
    )
    cv2.putText(
        image,
        f"RGB | depth {minimum:.2f}-{maximum:.2f} m | edges: green RGB, magenta depth, white overlap ({score:.2f})",
        (12, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (245, 245, 245), 1, cv2.LINE_AA,
    )
    return image, current_score


def save_outputs(output_dir, rgb_bgr, depth_m, view, report):
    output_dir.mkdir(parents=True, exist_ok=True)
    rgb_path = output_dir / "aligned_rgb.png"
    depth_path = output_dir / "aligned_depth_mm.png"
    view_path = output_dir / "alignment_dashboard.jpg"
    report_path = output_dir / "calibration_report.json"
    depth_mm = np.clip(np.round(depth_m * 1000.0), 0, 65535).astype(np.uint16)
    if not cv2.imwrite(str(rgb_path), rgb_bgr):
        raise RuntimeError(f"could not write {rgb_path}")
    if not cv2.imwrite(str(depth_path), depth_mm):
        raise RuntimeError(f"could not write {depth_path}")
    if not cv2.imwrite(str(view_path), view, [cv2.IMWRITE_JPEG_QUALITY, 94]):
        raise RuntimeError(f"could not write {view_path}")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return rgb_path, depth_path, view_path, report_path


def main():
    args = arguments()
    if args.width <= 0 or args.height <= 0 or args.fps <= 0:
        raise ValueError("width, height, and FPS must be positive")
    if args.frames <= 0 or args.warmup_frames < 0:
        raise ValueError("--frames must be positive and --warmup-frames nonnegative")
    if not 0 < args.min_depth < args.max_depth:
        raise ValueError("require 0 < --min-depth < --max-depth")

    if args.rs_debug:
        rs.log_to_console(rs.log_severity.debug)
    pipeline = rs.pipeline()
    config = rs.config()
    if args.serial:
        config.enable_device(args.serial)
    config.enable_stream(rs.stream.depth, args.width, args.height, rs.format.z16, args.fps)
    # Request the camera's native YUYV.  This Jetson's librealsense 2.58 build
    # has a broken CUDA YUYV->RGB synthetic converter (the callback throws
    # before a color frame reaches the pipeline).  OpenCV conversion is both
    # reliable and negligible compared with the alignment operation.
    config.enable_stream(rs.stream.color, args.width, args.height, rs.format.yuyv, args.fps)

    try:
        profile = pipeline.start(config)
    except RuntimeError as exc:
        text = str(exc)
        if "busy" in text.lower() or "resource" in text.lower():
            raise RuntimeError(
                "RealSense is occupied; stop its owning camera service and retry. "
                "Check with: sudo fuser -v /dev/video*"
            ) from exc
        raise

    try:
        device = profile.get_device()
        depth_sensor = device.first_depth_sensor()
        depth_scale = float(depth_sensor.get_depth_scale())
        depth_profile = profile.get_stream(rs.stream.depth).as_video_stream_profile()
        color_profile = profile.get_stream(rs.stream.color).as_video_stream_profile()
        depth_intr = depth_profile.get_intrinsics()
        color_intr = color_profile.get_intrinsics()
        depth_to_color = depth_profile.get_extrinsics_to(color_profile)
        # This Jetson librealsense build's CUDA processing blocks throw for both
        # rs.align and rs.pointcloud. NumPy applies the factory calibration.

        print(
            f"Camera: {device.get_info(rs.camera_info.name)} | "
            f"serial {device.get_info(rs.camera_info.serial_number)} | "
            f"depth scale {depth_scale:.9f} m/unit",
            flush=True,
        )
        print(
            f"FoundationPose/color K: fx={color_intr.fx:.6f} fy={color_intr.fy:.6f} "
            f"cx={color_intr.ppx:.6f} cy={color_intr.ppy:.6f}",
            flush=True,
        )

        for _ in range(args.warmup_frames):
            pipeline.wait_for_frames(5000)

        host_times = []
        timestamp_deltas_ms = []
        valid_fractions = []
        edge_scores = []
        last_rgb_bgr = last_depth_m = last_view = None
        window = "RealSense RGB-D alignment — Q quit"

        for index in range(args.frames):
            frames = pipeline.wait_for_frames(5000)
            depth_frame = frames.get_depth_frame()
            color_frame = frames.get_color_frame()
            if not depth_frame or not color_frame:
                continue

            host_times.append(time.monotonic())
            timestamp_deltas_ms.append(
                abs(float(color_frame.get_timestamp()) - float(depth_frame.get_timestamp()))
            )
            color_raw = np.asanyarray(color_frame.get_data())
            if color_raw.ndim == 2 and color_raw.dtype == np.uint16:
                color_raw = color_raw.view(np.uint8).reshape(
                    color_raw.shape[0], color_raw.shape[1], 2
                )
            if color_raw.ndim == 3 and color_raw.shape[2] == 2:
                rgb_bgr = cv2.cvtColor(color_raw, cv2.COLOR_YUV2BGR_YUY2)
            elif color_raw.ndim == 3 and color_raw.shape[2] == 3:
                rgb_bgr = cv2.cvtColor(color_raw, cv2.COLOR_RGB2BGR)
            else:
                raise RuntimeError(f"unexpected aligned color shape: {color_raw.shape}")
            depth_m = align_depth_to_color(
                depth_frame, color_frame, depth_scale, depth_intr, color_intr,
                depth_to_color,
            )
            valid = (
                np.isfinite(depth_m)
                & (depth_m >= args.min_depth)
                & (depth_m <= args.max_depth)
            )
            valid_fractions.append(float(np.count_nonzero(valid)) / valid.size)
            measured_fps = 0.0
            if len(host_times) > 1:
                measured_fps = (len(host_times) - 1) / (host_times[-1] - host_times[0])
            view, edge_score = dashboard(
                rgb_bgr, depth_m, valid, args.min_depth, args.max_depth,
                measured_fps, timestamp_deltas_ms[-1], None,
            )
            edge_scores.append(edge_score)
            last_rgb_bgr, last_depth_m, last_view = rgb_bgr, depth_m, view

            if not args.headless:
                cv2.imshow(window, view)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q")):
                    break
            if (index + 1) % 30 == 0:
                print(
                    f"frame {index + 1}/{args.frames}: {measured_fps:.1f} FPS, "
                    f"valid depth {100.0 * valid_fractions[-1]:.1f}%, "
                    f"delta {timestamp_deltas_ms[-1]:.2f} ms",
                    flush=True,
                )

        if last_view is None or len(host_times) < 2:
            raise RuntimeError("fewer than two complete aligned RGB-D frames arrived")

        intervals = np.diff(np.asarray(host_times))
        measured_fps = float((len(host_times) - 1) / (host_times[-1] - host_times[0]))
        median_delta_ms = float(statistics.median(timestamp_deltas_ms))
        median_valid_percent = float(100.0 * statistics.median(valid_fractions))
        interval_p95_ms = float(1000.0 * np.percentile(intervals, 95))
        nominal_interval = 1.0 / args.fps
        long_interval_count = int(np.count_nonzero(intervals > 1.5 * nominal_interval))
        checks = {
            "throughput_at_least_80_percent_of_requested": measured_fps >= 0.8 * args.fps,
            "median_rgb_depth_delta_below_5_ms": median_delta_ms < 5.0,
            "median_valid_depth_above_70_percent": median_valid_percent > 70.0,
            "p95_interval_below_2_5_frame_periods": interval_p95_ms < 2500.0 / args.fps,
            "aligned_rgb_depth_shapes_equal": last_rgb_bgr.shape[:2] == last_depth_m.shape,
        }
        report = {
            "camera": {
                "name": device.get_info(rs.camera_info.name),
                "serial": device.get_info(rs.camera_info.serial_number),
                "firmware": device.get_info(rs.camera_info.firmware_version),
                "usb_type": device.get_info(rs.camera_info.usb_type_descriptor),
            },
            "requested_stream": {
                "width": args.width, "height": args.height, "fps": args.fps,
                "alignment_target": "color", "native_color_format": "YUYV",
                "color_conversion": "OpenCV YUYV to BGR",
                "alignment_implementation": "factory calibration + NumPy pinhole z-buffer",
            },
            "depth_scale_m_per_unit": depth_scale,
            "native_depth_intrinsics": intrinsics_dict(depth_intr),
            "native_color_intrinsics": intrinsics_dict(color_intr),
            "foundationpose_intrinsics": intrinsics_dict(color_intr),
            "depth_to_color_extrinsics": extrinsics_dict(depth_to_color),
            "measurement": {
                "complete_frames": len(host_times),
                "measured_fps": measured_fps,
                "frame_interval_ms_median": float(1000.0 * np.median(intervals)),
                "frame_interval_ms_p95": interval_p95_ms,
                "long_interval_count": long_interval_count,
                "rgb_depth_timestamp_delta_ms_median": median_delta_ms,
                "rgb_depth_timestamp_delta_ms_max": float(max(timestamp_deltas_ms)),
                "valid_depth_percent_median": median_valid_percent,
                "edge_overlap_score_median": float(statistics.median(edge_scores)),
            },
            "validation": {
                "overall_pass": all(checks.values()),
                "checks": checks,
                "visual_boundary_review_required": True,
            },
            "notes": {
                "depth_png_units": "millimetres, uint16; zero means invalid",
                "edge_score": "diagnostic only; judge alignment visually at object boundaries",
                "librealsense_cuda_limitation": (
                    "rs.align, rs.pointcloud, and synthetic YUYV-to-RGB processing blocks "
                    "throw in this CUDA-enabled librealsense 2.58.3 build"
                ),
            },
        }
        output_paths = save_outputs(
            Path(args.output_dir).expanduser().resolve(),
            last_rgb_bgr, last_depth_m, last_view, report,
        )
        print(json.dumps(report["measurement"], indent=2), flush=True)
        print("VALIDATION:", "PASS" if report["validation"]["overall_pass"] else "FAIL",
              flush=True)
        print("Saved:", *(str(path) for path in output_paths), sep="\n  ", flush=True)
        return 0
    finally:
        pipeline.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(f"fatal: {exc}", file=sys.stderr)
        raise SystemExit(2)
