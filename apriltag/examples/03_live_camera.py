#!/usr/bin/env python3
"""
03 — Detect AprilTag realtime từ camera (học + thực hành)

Orin NX + RealSense D435i:
  RGB thường là /dev/video4 → OpenCV index 4
  Depth/IR (/dev/video0,2) KHÔNG dùng để detect tag màu in giấy.

Chạy:
  python examples/03_live_camera.py --device 4
  python examples/03_live_camera.py --device 4 --width 640 --height 480
  python examples/03_live_camera.py --device 4 --no-pose   # chỉ ID + corners

Phím:
  q / ESC  thoát
  s        lưu frame
  p        bật/tắt pose axes
  h        in lại hướng dẫn ra terminal
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apriltag import AprilTagDetector, load_registry
from apriltag.pose import default_camera_matrix


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Live AprilTag — script học (D435i RGB = device 4)"
    )
    p.add_argument(
        "--device",
        type=int,
        default=4,
        help="OpenCV camera index (D435i RGB thường = 4, webcam = 0)",
    )
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument(
        "--config",
        type=str,
        default=str(_ROOT / "config" / "markers.yaml"),
    )
    p.add_argument("--no-pose", action="store_true")
    p.add_argument("--lang", choices=("vi", "en"), default="vi")
    p.add_argument(
        "--save-dir",
        type=str,
        default=str(_ROOT / "output"),
    )
    return p.parse_args()


def print_help(registry) -> None:
    print()
    print("=== Hướng dẫn học nhanh ===")
    print("1. In tag trong print/apriltag_all_A4_print.png (scale 100%)")
    print("2. Đo cạnh vuông đen ≈ 80mm → tag_size_m=0.08 trong markers.yaml")
    print("3. Dán ID 0 lên thùng, ID 1/2 bàn, ID 3 đất")
    print("4. Đưa tag vào khung camera — khung màu + khoảng cách hiện lên")
    print()
    print("Marker map hiện tại:")
    for tid, info in registry.items():
        print(f"  ID {tid}: {info.label_vi:14s}  kind={info.kind:10s}  size={info.tag_size_m}m")
    print()
    print("Phím: q=thoát  s=lưu  p=pose on/off  h=help")
    print()


def main() -> int:
    args = parse_args()
    registry = load_registry(args.config)
    print_help(registry)

    # V4L2: OpenCV index thường trùng số /dev/videoN
    cam = cv2.VideoCapture(args.device, cv2.CAP_V4L2)
    if not cam.isOpened():
        cam = cv2.VideoCapture(args.device)
    if not cam.isOpened():
        print(
            f"Không mở được camera index={args.device}.\n"
            "  Thử: ls /dev/video*\n"
            "  D435i RGB: --device 4\n"
            "  Webcam:    --device 0",
            file=sys.stderr,
        )
        return 1

    cam.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    # Giảm buffer để latency thấp
    cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    ok, frame = cam.read()
    if not ok:
        print("Không đọc frame", file=sys.stderr)
        cam.release()
        return 1

    h, w = frame.shape[:2]
    K = default_camera_matrix(w, h)
    estimate_poses = not args.no_pose
    detector = AprilTagDetector(
        registry=registry,
        camera_matrix=K,
        estimate_poses=estimate_poses,
    )

    save_dir = Path(args.save_dir)
    print(f"Camera index={args.device}  resolution={w}x{h}  pose={estimate_poses}")
    print("Cửa sổ OpenCV: 'AprilTag Learn' — focus cửa sổ rồi bấm phím")

    t0 = time.time()
    n = 0
    fps = 0.0
    draw_axes = estimate_poses

    while True:
        ok, frame = cam.read()
        if not ok:
            break

        # Pipeline cốt lõi: detect → draw
        detections = detector.detect(frame)
        annotated = detector.draw(
            frame, detections, draw_axes=draw_axes, lang=args.lang
        )

        n += 1
        if n % 15 == 0:
            now = time.time()
            fps = 15.0 / max(now - t0, 1e-6)
            t0 = now

        # HUD học tập
        hud = [
            f"FPS {fps:.1f} | tags={len(detections)} | pose={'ON' if draw_axes else 'OFF'}",
            f"device={args.device}  family={registry.family}",
        ]
        for d in detections:
            dist = f"{d.distance_m:.2f}m" if d.distance_m is not None else "no-pose"
            # tvec.z ≈ khoảng cách dọc trục nhìn (gần đúng khi tag nhìn thẳng)
            z = ""
            if d.tvec is not None:
                z = f"  z={float(d.tvec.reshape(3)[2]):.2f}m"
            hud.append(
                f"  ID{d.tag_id} {d.marker.display_label(args.lang)}  {dist}{z}"
            )

        if not detections:
            hud.append("  (chua thay tag — dua tag vao khung, du sang, phang)")

        y = 24
        for line in hud:
            for thick, color in ((3, (0, 0, 0)), (1, (0, 255, 255))):
                cv2.putText(
                    annotated,
                    line,
                    (10, y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    thick,
                    cv2.LINE_AA,
                )
            y += 22

        cv2.imshow("AprilTag Learn", annotated)
        key = cv2.waitKey(1) & 0xFF

        if key in (ord("q"), 27):
            break
        if key == ord("s"):
            save_dir.mkdir(parents=True, exist_ok=True)
            path = save_dir / f"live_{int(time.time())}.jpg"
            cv2.imwrite(str(path), annotated)
            print(f"Saved {path}")
        if key == ord("p") and estimate_poses:
            draw_axes = not draw_axes
            print(f"draw_axes = {draw_axes}")
        if key == ord("h"):
            print_help(registry)

    cam.release()
    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
