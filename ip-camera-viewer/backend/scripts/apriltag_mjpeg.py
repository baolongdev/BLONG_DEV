#!/usr/bin/env python3
"""
Stream MJPEG (multipart) từ camera RGB + vẽ AprilTag (box + trục XYZ).

Gọi từ backend Node:
  python3 apriltag_mjpeg.py --device /dev/video4 --width 640 --height 480 --fps 15

Stdout: multipart/x-mixed-replace boundary=ipcamviewer
Stderr: log / lỗi
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

BOUNDARY = "ipcamviewer"

# BLONG_DEV/apriltag (package root chứa apriltag/)
_DEFAULT_APRILTAG_ROOT = Path(__file__).resolve().parents[3] / "apriltag"


def _setup_path(apriltag_root: Path) -> None:
    root = str(apriltag_root)
    if root not in sys.path:
        sys.path.insert(0, root)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AprilTag annotated MJPEG stream")
    p.add_argument("--device", default="/dev/video4", help="V4L2 path hoặc index")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--fps", type=int, default=15)
    p.add_argument("--quality", type=int, default=80, help="JPEG quality 1-100")
    p.add_argument(
        "--apriltag-root",
        default=os.environ.get("APRILTAG_ROOT", str(_DEFAULT_APRILTAG_ROOT)),
        help="Thư mục chứa package apriltag/",
    )
    p.add_argument(
        "--config",
        default="",
        help="markers.yaml (mặc định: <apriltag-root>/config/markers.yaml)",
    )
    p.add_argument("--axis-m", type=float, default=0.05, help="Độ dài trục XYZ (m)")
    p.add_argument("--no-axes", action="store_true")
    p.add_argument(
        "--bbox-extents-m",
        default="",
        help="6 hướng từ tâm tag (m): -X,+X,-Y,+Y,-Z,+Z — vd 0.125,0.125,0.075,0.075,0.15,0.15",
    )
    p.add_argument(
        "--bbox-m",
        default="",
        help="(cũ) rộng,cao,dài mét — dùng nếu không có extents",
    )
    p.add_argument(
        "--bbox-tag-on",
        default="",
        help="top_front | front | center (khi dùng --bbox-m)",
    )
    p.add_argument(
        "--bbox-tag-id",
        type=int,
        default=0,
        help="AprilTag ID áp dụng bbox override (mặc định 0 = thùng)",
    )
    return p.parse_args()


def _parse_floats(s: str, n: int):
    if not s or not str(s).strip():
        return None
    parts = [p.strip() for p in str(s).replace(" ", "").split(",") if p.strip()]
    if len(parts) < n:
        return None
    try:
        return tuple(float(parts[i]) for i in range(n))
    except ValueError:
        return None


def apply_bbox_override(registry, tag_id: int, extents_m, bbox_m, tag_on: str):
    """Ghi đè bbox 6 hướng (hoặc size cũ) cho marker — UI chỉnh realtime."""
    from apriltag.markers import MarkerInfo

    base = registry.get(int(tag_id))
    if extents_m is None and bbox_m is None and not tag_on:
        return base
    info = MarkerInfo(
        tag_id=base.tag_id,
        name=base.name,
        label_vi=base.label_vi,
        label_en=base.label_en,
        kind=base.kind,
        color=base.color,
        tag_size_m=base.tag_size_m,
        bbox_extents_m=extents_m if extents_m is not None else base.bbox_extents_m,
        bbox_m=bbox_m if bbox_m is not None else base.bbox_m,
        bbox_center_m=base.bbox_center_m,
        bbox_tag_on=(tag_on.strip() if tag_on and tag_on.strip() else base.bbox_tag_on)
        or "center",
    )
    registry.register(info)
    return info


def open_capture(device: str, width: int, height: int, fps: int) -> cv2.VideoCapture:
    # /dev/videoN hoặc index số
    src: str | int
    if device.isdigit():
        src = int(device)
    elif device.startswith("/dev/video"):
        src = device
    else:
        # thử parse "4" style already handled; fallback path
        src = device

    cap = cv2.VideoCapture(src, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được camera {device}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass
    return cap


def write_mjpeg_part(jpeg: bytes) -> None:
    header = (
        f"--{BOUNDARY}\r\n"
        f"Content-Type: image/jpeg\r\n"
        f"Content-Length: {len(jpeg)}\r\n"
        f"\r\n"
    ).encode("ascii")
    out = sys.stdout.buffer
    out.write(header)
    out.write(jpeg)
    out.write(b"\r\n")
    out.flush()


def draw_hud(img: np.ndarray, detections, fps: float, bbox_hint: str = "") -> None:
    lines = [f"AprilTag  FPS {fps:.1f}  tags={len(detections)}"]
    if bbox_hint:
        lines.append(bbox_hint)
    for d in detections[:6]:
        dist = f"{d.distance_m:.2f}m" if d.distance_m is not None else "—"
        lines.append(f"ID{d.tag_id} {d.label_vi}  {dist}")
    y = 22
    for line in lines:
        for thick, color in ((3, (0, 0, 0)), (1, (0, 255, 255))):
            cv2.putText(
                img,
                line,
                (8, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                thick,
                cv2.LINE_AA,
            )
        y += 20


def main() -> int:
    args = parse_args()
    root = Path(args.apriltag_root).resolve()
    _setup_path(root)

    try:
        from apriltag import AprilTagDetector, load_registry
        from apriltag.pose import default_camera_matrix
    except ImportError as e:
        print(f"Import apriltag thất bại (root={root}): {e}", file=sys.stderr)
        return 2

    cfg = args.config or str(root / "config" / "markers.yaml")
    registry = load_registry(cfg if Path(cfg).is_file() else None)

    extents_override = _parse_floats(args.bbox_extents_m, 6)
    bbox_override = _parse_floats(args.bbox_m, 3)
    tag_on_override = (args.bbox_tag_on or "").strip()
    if extents_override or bbox_override or tag_on_override:
        info = apply_bbox_override(
            registry,
            args.bbox_tag_id,
            extents_override,
            bbox_override,
            tag_on_override,
        )
        print(
            f"[apriltag_mjpeg] bbox override ID{args.bbox_tag_id}: "
            f"extents={info.bbox_extents_m or info.resolved_extents_m()}",
            file=sys.stderr,
        )

    try:
        cap = open_capture(args.device, args.width, args.height, args.fps)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1

    ok, frame = cap.read()
    if not ok or frame is None:
        print("Không đọc được frame đầu", file=sys.stderr)
        cap.release()
        return 1

    h, w = frame.shape[:2]
    K = default_camera_matrix(w, h)
    detector = AprilTagDetector(
        registry=registry,
        camera_matrix=K,
        estimate_poses=True,
    )

    m0 = registry.get(0)
    ext0 = m0.resolved_extents_m()
    print(
        f"[apriltag_mjpeg] device={args.device} {w}x{h} family={registry.family} "
        f"markers={registry.known_ids()} extents_m={ext0}",
        file=sys.stderr,
    )

    t0 = time.time()
    n = 0
    fps = 0.0
    encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), int(args.quality)]
    if ext0:
        bbox_hint = (
            f"ext cm -X{ext0[0]*100:.0f}/+X{ext0[1]*100:.0f} "
            f"-Y{ext0[2]*100:.0f}/+Y{ext0[3]*100:.0f} "
            f"-Z{ext0[4]*100:.0f}/+Z{ext0[5]*100:.0f}"
        )
    else:
        bbox_hint = ""

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.02)
                continue

            detections = detector.detect(frame)
            out = detector.draw(
                frame,
                detections,
                draw_axes=not args.no_axes,
                axis_length_m=float(args.axis_m),
                lang="vi",
            )

            n += 1
            if n % 10 == 0:
                now = time.time()
                fps = 10.0 / max(now - t0, 1e-6)
                t0 = now

            draw_hud(out, detections, fps, bbox_hint=bbox_hint)

            ok_enc, buf = cv2.imencode(".jpg", out, encode_params)
            if not ok_enc:
                continue
            try:
                write_mjpeg_part(buf.tobytes())
            except BrokenPipeError:
                break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
