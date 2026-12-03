#!/usr/bin/env python3
"""
01 — Hello AprilTag (pipeline tối thiểu)

Mục tiêu học:
  1. Sinh một ảnh AprilTag (family tag36h11, ID 0)
  2. Detect: lấy corners + tag_id
  3. Pose: ước lượng vị trí tag trong camera frame (mét)
  4. Vẽ khung / nhãn / trục XYZ lên ảnh

Chạy:
  cd apriltag
  python examples/01_hello_apriltag.py
  # → tạo output/hello_apriltag.jpg
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

# Cho phép import package khi chạy từ thư mục examples/
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apriltag import AprilTagDetector, load_registry
from apriltag.pose import default_camera_matrix, tag_object_points


def make_synthetic_scene(
    tag_id: int = 0,
    tag_px: int = 280,
    canvas_wh: tuple[int, int] = (640, 480),
) -> np.ndarray:
    """
    Tạo ảnh giả lập: nền xám + 1 AprilTag ở giữa.

    Trong thực tế bạn sẽ lấy frame từ camera (D435i RGB = /dev/video4).
    """
    # 1) Dictionary = "bộ mã" AprilTag. tag36h11 phổ biến, nhiều ID, ít nhầm.
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)

    # 2) Sinh ảnh marker (đen-trắng). Cạnh = tag_px pixel.
    tag_img = cv2.aruco.generateImageMarker(dictionary, tag_id, tag_px)

    # 3) Đặt tag lên canvas màu (BGR) — mô phỏng frame camera.
    w, h = canvas_wh
    canvas = np.full((h, w, 3), 220, dtype=np.uint8)
    x0 = (w - tag_px) // 2
    y0 = (h - tag_px) // 2
    canvas[y0 : y0 + tag_px, x0 : x0 + tag_px] = cv2.cvtColor(
        tag_img, cv2.COLOR_GRAY2BGR
    )
    return canvas


def main() -> int:
    print("=" * 60)
    print("BÀI 01 — Hello AprilTag")
    print("=" * 60)

    # --- Bước A: tạo scene ---
    frame = make_synthetic_scene(tag_id=0)
    h, w = frame.shape[:2]
    print(f"[A] Scene giả: {w}x{h}, tag ID 0 (carton_box trong config)")

    # --- Bước B: registry = map ID → tên vật thể ---
    # File: config/markers.yaml  (ID 0 = Thùng carton, 1 = Bàn 1, ...)
    registry = load_registry()
    print("[B] Marker map:")
    for tid, info in registry.items():
        print(f"     ID {tid} → {info.label_vi} ({info.name})")

    # --- Bước C: camera matrix ---
    # Pose cần K (intrinsics). Chưa calibrate → xấp xỉ theo FOV.
    # Production: load từ file calib RealSense / chessboard.
    K = default_camera_matrix(w, h, fov_h_deg=69.0)
    print("[C] Camera matrix K (xấp xỉ):\n", np.array2string(K, precision=1))

    # --- Bước D: detect ---
    detector = AprilTagDetector(
        registry=registry,
        family="tag36h11",
        camera_matrix=K,
        estimate_poses=True,
    )
    detections = detector.detect(frame)
    print(f"[D] Số tag phát hiện: {len(detections)}")

    if not detections:
        print("Không thấy tag — kiểm tra family / ảnh.")
        return 1

    for d in detections:
        print("-" * 40)
        print(f"  tag_id     = {d.tag_id}")
        print(f"  object     = {d.object_name}  ({d.label_vi})")
        print(f"  center_px  = ({d.center[0]:.1f}, {d.center[1]:.1f})")
        print(f"  corners    =\n{d.corners}")
        # corners thứ tự OpenCV: TL, TR, BR, BL
        if d.tvec is not None:
            t = d.tvec.reshape(3)
            print(f"  tvec (m)   = [{t[0]:+.4f}, {t[1]:+.4f}, {t[2]:+.4f}]")
            print(f"  distance   = {d.distance_m:.4f} m  (||tvec||)")
            print("  → tvec là vị trí TÂM tag trong hệ camera (X phải, Y xuống, Z tới)")

        # Gợi ý học: 4 điểm 3D trên mặt tag (object frame)
        obj_pts = tag_object_points(d.marker.tag_size_m)
        print(f"  object pts (tag frame, size={d.marker.tag_size_m}m):")
        print(obj_pts)

    # --- Bước E: vẽ kết quả ---
    annotated = detector.draw(frame.copy(), detections, draw_axes=True, lang="vi")
    out_dir = _ROOT / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "hello_apriltag.jpg"
    cv2.imwrite(str(out_path), annotated)
    print("-" * 40)
    print(f"[E] Đã lưu ảnh annotated: {out_path}")
    print()
    print("Tiếp theo:")
    print("  python examples/02_pose_explained.py")
    print("  python examples/03_live_camera.py --device 4   # D435i RGB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
