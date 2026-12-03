#!/usr/bin/env python3
"""
Chạy AprilTag detection realtime từ webcam / V4L2.

Ví dụ:
  python scripts/detect_live.py
  python scripts/detect_live.py --device 0
  python scripts/detect_live.py --device 4 --width 640 --height 480
  python scripts/detect_live.py --config config/markers.yaml

Phím:
  q / ESC — thoát
  s       — lưu frame annotated
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Cho phép import package khi chạy trực tiếp từ repo
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import cv2
import numpy as np

from apriltag import AprilTagDetector, load_registry
from apriltag.pose import default_camera_matrix


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AprilTag live detection")
    p.add_argument("--device", type=int, default=0, help="OpenCV camera index")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument(
        "--config",
        type=str,
        default=str(_ROOT / "config" / "markers.yaml"),
        help="Đường dẫn markers.yaml",
    )
    p.add_argument("--no-pose", action="store_true", help="Tắt pose estimation")
    p.add_argument("--lang", choices=("vi", "en"), default="vi")
    p.add_argument(
        "--save-dir",
        type=str,
        default=str(_ROOT / "output"),
        help="Thư mục lưu frame khi nhấn s",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    registry = load_registry(args.config)

    print("=== AprilTag marker map ===")
    for tid, info in registry.items():
        print(f"  ID {tid} → {info.label_vi} ({info.name}, kind={info.kind})")
    print(f"Family: {registry.family}")
    print()

    cam = cv2.VideoCapture(args.device)
    if not cam.isOpened():
        print(f"Không mở được camera device={args.device}", file=sys.stderr)
        return 1

    cam.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    # Đọc 1 frame để biết size thật
    ok, frame = cam.read()
    if not ok:
        print("Không đọc được frame từ camera", file=sys.stderr)
        cam.release()
        return 1

    h, w = frame.shape[:2]
    K = default_camera_matrix(w, h)
    detector = AprilTagDetector(
        registry=registry,
        camera_matrix=K,
        estimate_poses=not args.no_pose,
    )

    save_dir = Path(args.save_dir)
    print(f"Camera {args.device} @ {w}x{h} — nhấn q để thoát, s để lưu")
    t0 = time.time()
    n = 0
    fps = 0.0

    while True:
        ok, frame = cam.read()
        if not ok:
            break

        detections = detector.detect(frame)
        annotated = detector.draw(frame, detections, lang=args.lang)

        n += 1
        if n % 15 == 0:
            now = time.time()
            fps = 15.0 / max(now - t0, 1e-6)
            t0 = now

        # HUD
        lines = [f"FPS ~ {fps:.1f}  |  tags: {len(detections)}"]
        for d in detections:
            dist = f"{d.distance_m:.2f}m" if d.distance_m is not None else "—"
            lines.append(f"  [{d.tag_id}] {d.marker.display_label(args.lang)}  {dist}")

        y = 22
        for line in lines:
            cv2.putText(
                annotated,
                line,
                (8, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 0, 0),
                3,
                cv2.LINE_AA,
            )
            cv2.putText(
                annotated,
                line,
                (8, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )
            y += 22

        cv2.imshow("AprilTag", annotated)
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord("s"):
            save_dir.mkdir(parents=True, exist_ok=True)
            path = save_dir / f"apriltag_{int(time.time())}.jpg"
            cv2.imwrite(str(path), annotated)
            print(f"Saved {path}")

    cam.release()
    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
