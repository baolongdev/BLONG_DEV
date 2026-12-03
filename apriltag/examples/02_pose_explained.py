#!/usr/bin/env python3
"""
02 — Pose AprilTag: corners → solvePnP → (rvec, tvec)

Hiểu rõ:
  - 4 góc pixel (image) + 4 điểm 3D (object) + K → pose
  - tag_size_m quyết định thang mét (in tag 8cm → 0.08)
  - Ma trận 4×4 T_cam_tag: điểm_cam = R @ điểm_tag + t

Chạy:
  python examples/02_pose_explained.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apriltag.pose import (
    default_camera_matrix,
    estimate_pose,
    rvec_tvec_to_matrix,
    tag_object_points,
)


def detect_corners(gray: np.ndarray, family_dict_id: int = cv2.aruco.DICT_APRILTAG_36h11):
    """Detect thuần OpenCV (không qua wrapper) — dễ đọc khi học."""
    dictionary = cv2.aruco.getPredefinedDictionary(family_dict_id)
    params = cv2.aruco.DetectorParameters()
    detector = cv2.aruco.ArucoDetector(dictionary, params)
    corners_list, ids, rejected = detector.detectMarkers(gray)
    return corners_list, ids, rejected


def main() -> int:
    print("=" * 60)
    print("BÀI 02 — Pose từ AprilTag (solvePnP)")
    print("=" * 60)

    # --- 1. Tạo tag ID=1 trên canvas ---
    tag_id = 1
    tag_size_m = 0.08  # cạnh thật khi in (mét) — PHẢI đo lại
    tag_px = 300
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    tag = cv2.aruco.generateImageMarker(dictionary, tag_id, tag_px)

    w, h = 640, 480
    canvas = np.full((h, w), 255, dtype=np.uint8)
    x0, y0 = (w - tag_px) // 2, (h - tag_px) // 2
    canvas[y0 : y0 + tag_px, x0 : x0 + tag_px] = tag

    print(f"[1] Tag ID={tag_id}, vẽ {tag_px}px trên canvas {w}x{h}")
    print(f"    tag_size_m = {tag_size_m}  (giả sử in cạnh 8 cm)")

    # --- 2. Detect corners ---
    corners_list, ids, _ = detect_corners(canvas)
    if ids is None or len(ids) == 0:
        print("Không detect được — dừng.")
        return 1

    corners = np.asarray(corners_list[0], dtype=np.float64).reshape(4, 2)
    found_id = int(np.asarray(ids).reshape(-1)[0])
    print(f"[2] Detected ID={found_id}")
    print("    Corners (pixel) — thứ tự: TL, TR, BR, BL")
    for i, name in enumerate(("TL", "TR", "BR", "BL")):
        print(f"      {name}: ({corners[i, 0]:.1f}, {corners[i, 1]:.1f})")

    # --- 3. Object points (hệ tag) ---
    # Origin = tâm tag, Z vuông góc ra ngoài mặt tag
    obj = tag_object_points(tag_size_m)
    print("[3] Object points (mét, hệ tag):")
    print(obj)

    # --- 4. Camera matrix ---
    K = default_camera_matrix(w, h)
    dist = np.zeros((5, 1), dtype=np.float64)
    print("[4] K =\n", K)

    # --- 5. solvePnP (IPPE square — tối ưu cho marker vuông) ---
    pose = estimate_pose(corners, tag_size_m, K, dist)
    if pose is None:
        print("solvePnP thất bại")
        return 1
    rvec, tvec = pose
    T = rvec_tvec_to_matrix(rvec, tvec)

    print("[5] Kết quả pose:")
    print(f"    rvec (Rodrigues) = {rvec.reshape(3)}")
    print(f"    tvec (mét)       = {tvec.reshape(3)}")
    print(f"    ||t|| distance   = {float(np.linalg.norm(tvec)):.4f} m")
    print("[6] T_cam_tag (4×4):")
    print(np.array2string(T, precision=4, suppress_small=True))

    # --- 7. Thử nghiệm: sai tag_size → distance sai tỉ lệ ---
    print()
    print("[7] Thí nghiệm: đổi tag_size_m (sai số in)")
    for size in (0.04, 0.08, 0.16):
        p = estimate_pose(corners, size, K, dist)
        if p:
            d = float(np.linalg.norm(p[1]))
            print(f"    tag_size={size:.2f}m → distance≈{d:.4f}m  (tỉ lệ ~ size)")

    print()
    print("Ghi nhớ:")
    print("  • Distance tỉ lệ thuận với tag_size_m giả định.")
    print("  • In tag 8cm nhưng khai báo 16cm → robot nghĩ tag XA gấp đôi.")
    print("  • Calibrate camera (K, dist) để pose chính xác hơn FOV xấp xỉ.")
    print()
    print("Tiếp: python examples/03_live_camera.py --device 4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
