"""
Pose estimation helpers cho AprilTag (OpenCV solvePnP).
"""

from __future__ import annotations

from typing import Optional, Sequence, Tuple

import numpy as np

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore


def tag_object_points(tag_size_m: float) -> np.ndarray:
    """
    4 góc tag trong hệ toạ độ object (Z ra khỏi mặt tag).

    Thứ tự OpenCV ArUco/AprilTag corners:
      0: top-left, 1: top-right, 2: bottom-right, 3: bottom-left
    Tâm tag = origin.
    """
    s = float(tag_size_m) / 2.0
    return np.array(
        [
            [-s, s, 0.0],
            [s, s, 0.0],
            [s, -s, 0.0],
            [-s, -s, 0.0],
        ],
        dtype=np.float64,
    )


def estimate_pose(
    corners: np.ndarray,
    tag_size_m: float,
    camera_matrix: np.ndarray,
    dist_coeffs: Optional[np.ndarray] = None,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """
    Ước lượng pose tag trong camera frame.

    Returns:
        (rvec, tvec) — mỗi cái shape (3, 1), hoặc None nếu fail.
        tvec đơn vị mét (cùng đơn vị tag_size_m).
    """
    if cv2 is None:
        raise ImportError("Cần opencv-python (cv2) cho estimate_pose")

    obj = tag_object_points(tag_size_m)
    img = np.asarray(corners, dtype=np.float64).reshape(4, 2)
    dist = (
        np.zeros((5, 1), dtype=np.float64)
        if dist_coeffs is None
        else np.asarray(dist_coeffs, dtype=np.float64)
    )
    K = np.asarray(camera_matrix, dtype=np.float64)

    ok, rvec, tvec = cv2.solvePnP(
        obj,
        img,
        K,
        dist,
        flags=cv2.SOLVEPNP_IPPE_SQUARE,
    )
    if not ok:
        return None
    return rvec, tvec


def rvec_tvec_to_matrix(rvec: np.ndarray, tvec: np.ndarray) -> np.ndarray:
    """Chuyển (rvec, tvec) → ma trận 4x4 T_cam_tag."""
    if cv2 is None:
        raise ImportError("Cần opencv-python (cv2)")
    R, _ = cv2.Rodrigues(np.asarray(rvec, dtype=np.float64))
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = R
    T[:3, 3] = np.asarray(tvec, dtype=np.float64).reshape(3)
    return T


def default_camera_matrix(width: int, height: int, fov_h_deg: float = 69.0) -> np.ndarray:
    """
    Camera matrix xấp xỉ khi chưa calibrate.
    Dùng cho demo; production nên load từ file calib.
    """
    fx = (width / 2.0) / np.tan(np.deg2rad(fov_h_deg) / 2.0)
    fy = fx
    cx = width / 2.0
    cy = height / 2.0
    return np.array(
        [[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )


def object_bbox_corners_from_extents(
    extents_m: Sequence[float],
) -> np.ndarray:
    """
    8 đỉnh hộp từ **tâm tag**, mở rộng 6 hướng (mét).

    Hệ tag OpenCV: gốc = tâm AprilTag
      X+ phải · X− trái · Y+ xuống · Y− lên · Z+ về camera · Z− vào thùng

    Args:
        extents_m: (x_neg, x_pos, y_neg, y_pos, z_neg, z_pos)
          mỗi số ≥ 0 = khoảng cách từ tâm ra hướng đó

    Returns:
        (8, 3) — 0–3 mặt +Z (trước), 4–7 mặt −Z (sau); TL,TR,BR,BL
    """
    if len(extents_m) < 6:
        raise ValueError("extents_m cần 6 số: -X +X -Y +Y -Z +Z")
    xn, xp, yn, yp, zn, zp = (max(0.0, float(v)) for v in extents_m[:6])
    x0, x1 = -xn, xp
    y0, y1 = -yn, yp
    z0, z1 = -zn, zp  # z0 sau, z1 trước

    def face(z: float) -> list:
        return [
            [x0, y0, z],  # "TL" (nhỏ X, nhỏ Y)
            [x1, y0, z],
            [x1, y1, z],
            [x0, y1, z],
        ]

    # mặt trước = +Z (về camera), mặt sau = -Z
    return np.array(face(z1) + face(z0), dtype=np.float64)


def object_bbox_corners_tag_frame(
    size_xyz_m: Optional[Sequence[float]] = None,
    center_offset_m: Optional[Sequence[float]] = None,
    tag_on: str = "front",
    extents_m: Optional[Sequence[float]] = None,
) -> np.ndarray:
    """
    8 đỉnh hộp trong hệ tag (mét).

    Ưu tiên ``extents_m`` (6 hướng từ tâm tag).
    Không có extents → dùng size_xyz_m + tag_on (tương thích cũ).
    """
    if extents_m is not None and len(extents_m) >= 6:
        return object_bbox_corners_from_extents(extents_m)

    if size_xyz_m is None:
        raise ValueError("Cần extents_m hoặc size_xyz_m")

    sx, sy, sz = (float(size_xyz_m[0]), float(size_xyz_m[1]), float(size_xyz_m[2]))
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    mode = (tag_on or "front").strip().lower().replace("-", "_")

    # Tâm hộp lệch + half-size → 6 extents từ gốc tag
    if center_offset_m is not None:
        cx, cy, cz = (
            float(center_offset_m[0]),
            float(center_offset_m[1]),
            float(center_offset_m[2]),
        )
        return object_bbox_corners_from_extents(
            (
                max(0.0, hx - cx),  # -X extent: distance from 0 to left face
                max(0.0, hx + cx),
                max(0.0, hy - cy),
                max(0.0, hy + cy),
                max(0.0, hz - cz),
                max(0.0, hz + cz),
            )
        )
        # Wait: left face at cx-hx, extent -X from 0 is max(0, -(cx-hx)) = max(0, hx-cx)
        # right face cx+hx, +X = max(0, cx+hx) if cx+hx>0 ... correct for origin-relative extents
        # Actually if box is entirely in +X, xn=0, xp=cx+hx. Good.

    if mode in ("top_front", "top", "from_tag_down"):
        # Tag mép trên: chỉ +Y, ±X/2, chỉ -Z
        return object_bbox_corners_from_extents((hx, hx, 0.0, sy, sz, 0.0))
    if mode == "center":
        return object_bbox_corners_from_extents((hx, hx, hy, hy, hz, hz))
    # front: tag giữa mặt trước — ±X ±Y, chỉ -Z
    return object_bbox_corners_from_extents((hx, hx, hy, hy, sz, 0.0))


def project_tag_points(
    points_tag: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: Optional[np.ndarray] = None,
) -> Optional[np.ndarray]:
    """Chiếu điểm 3D hệ tag → pixel. Returns (N, 2) hoặc None."""
    if cv2 is None:
        raise ImportError("Cần opencv-python (cv2)")
    pts = np.asarray(points_tag, dtype=np.float64).reshape(-1, 1, 3)
    dist = (
        np.zeros((5, 1), dtype=np.float64)
        if dist_coeffs is None
        else np.asarray(dist_coeffs, dtype=np.float64)
    )
    K = np.asarray(camera_matrix, dtype=np.float64)
    try:
        img_pts, _ = cv2.projectPoints(
            pts,
            np.asarray(rvec, dtype=np.float64),
            np.asarray(tvec, dtype=np.float64),
            K,
            dist,
        )
    except cv2.error:
        return None
    return img_pts.reshape(-1, 2)


# Cạnh hộp: 4 mặt trước, 4 mặt sau, 4 cạnh nối
_BBOX_EDGES = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 0),  # front
    (4, 5),
    (5, 6),
    (6, 7),
    (7, 4),  # back
    (0, 4),
    (1, 5),
    (2, 6),
    (3, 7),  # pillars
)


def draw_object_bbox(
    image: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    size_xyz_m: Optional[Sequence[float]] = None,
    dist_coeffs: Optional[np.ndarray] = None,
    center_offset_m: Optional[Sequence[float]] = None,
    tag_on: str = "front",
    extents_m: Optional[Sequence[float]] = None,
    color: Tuple[int, int, int] = (0, 165, 255),
    thickness: int = 2,
) -> np.ndarray:
    """
    Vẽ wireframe bbox 3D của vật thể gắn tag (in-place).

    Ưu tiên extents_m (6 hướng từ tâm tag): -X +X -Y +Y -Z +Z.
    """
    if cv2 is None:
        raise ImportError("Cần opencv-python (cv2)")

    corners3d = object_bbox_corners_tag_frame(
        size_xyz_m,
        center_offset_m=center_offset_m,
        tag_on=tag_on,
        extents_m=extents_m,
    )
    corners2d = project_tag_points(
        corners3d, rvec, tvec, camera_matrix, dist_coeffs
    )
    if corners2d is None:
        return image

    h, w = image.shape[:2]
    pts = corners2d.astype(np.int32)
    bgr = (int(color[0]), int(color[1]), int(color[2]))

    for i, j in _BBOX_EDGES:
        p1 = tuple(pts[i])
        p2 = tuple(pts[j])
        # Bỏ cạnh nếu cả 2 điểm ngoài khung (tránh vẽ bậy khi sau camera)
        if (p1[0] < -w or p1[0] > 2 * w or p1[1] < -h or p1[1] > 2 * h) and (
            p2[0] < -w or p2[0] > 2 * w or p2[1] < -h or p2[1] > 2 * h
        ):
            continue
        cv2.line(image, p1, p2, bgr, thickness, cv2.LINE_AA)

    # Tô nhẹ mặt trước (gần tag) để nhận biết "mặt dán tag"
    front = pts[:4].reshape((-1, 1, 2))
    overlay = image.copy()
    cv2.fillPoly(overlay, [front], bgr)
    cv2.addWeighted(overlay, 0.15, image, 0.85, 0, image)
    cv2.polylines(image, [front], True, bgr, thickness + 1, cv2.LINE_AA)

    return image
