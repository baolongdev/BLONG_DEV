"""
obstacle_detection.py — Phát hiện vật cản từ LiDAR point cloud.

Pipeline:
    1. Ground segmentation (RANSAC plane fitting)
    2. Remove ground points
    3. Euclidean clustering (DBSCAN-like)
    4. Bounding box + danger assessment

JSON output:
    {
      "obstacles": [
        {
          "id": int,
          "centroid": [x, y, z],
          "bbox_min": [x, y, z],
          "bbox_max": [x, y, z],
          "height": float,
          "distance": float,
          "angle_deg": float,
          "danger_level": "low"|"medium"|"high",
          "num_points": int
        }
      ],
      "count": int,
      "nearest_distance": float,
      "ground_points": int,
      "total_points": int,
      "ts": float
    }

Env vars:
    OBSTACLE_MIN_HEIGHT   — min height above ground (default 0.05 m)
    OBSTACLE_MAX_DISTANCE — max distance from robot (default 8.0 m)
    OBSTACLE_CLUSTER_EPS  — DBSCAN epsilon (default 0.2 m)
    OBSTACLE_CLUSTER_MIN  — min points per cluster (default 5)
    OBSTACLE_GROUND_THICK — ground plane thickness (default 0.1 m)
"""

import json
import os
import time
from typing import Any, Dict, Optional

import numpy as np

from drivers import livox_ros2, joint_control

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
MIN_HEIGHT: float = float(os.environ.get("OBSTACLE_MIN_HEIGHT", "0.05"))
MAX_DISTANCE: float = float(os.environ.get("OBSTACLE_MAX_DISTANCE", "8.0"))
# (2026-08-15) ĐO ĐƯỢC TRỰC TIẾP: không lọc điểm quá gần thì detect_obstacles()
# LUÔN thấy một cụm ~1300+ điểm cách gốc CHỈ 0.005-0.01m (centroid≈(0,0,-0.1))
# — chính là robot tự thấy thân/chân mình (Livox mid360 gắn trên ngực, nhìn
# xuống thấy chính robot), KHÔNG phải vật cản thật — persistent qua nhiều lần
# poll liên tiếp, không phải nhiễu thoáng qua. Không lọc thì bất cứ tính năng
# nào dùng "nearest_distance"/"obstacles" để ra quyết định an toàn (vd "dừng
# bảo vệ" ở panel Kịch bản, xem useScriptRunner.js's runMove/runTurn) sẽ LUÔN
# thấy vật cản ~0m và dừng ngay lập tức, dù đường thật sự trống trải.
#
# THAM KHẢO unitreeg1_ws (repo ROS 2 cùng robot) đã đo self-mask thật:
# min_sensor_range=0.10m (omnidirectional, an toàn) TÁCH RIÊNG với self_mask
# (0-0.50m NHƯNG chỉ ±90° phía trước, và họ TỰ ghi chú "vẫn khoá lệnh vận tốc
# khi đang thử vùng mù này" — 0.5m che cả phía trước là lựa chọn CHƯA validate,
# không phải số nên copy nguyên). Ở đây chỉ cần lọc self-return rất gần
# (omnidirectional, giống min_sensor_range của họ, nới rộng hơn một chút vì
# cụm quan sát được rộng hơn 0.10m một chút) — KHÔNG che tới tận 0.5m phía
# trước vì "dừng bảo vệ" ở move/turn cần thấy đúng vùng 0.35-0.4m đó.
MIN_DISTANCE: float = float(os.environ.get("OBSTACLE_MIN_DISTANCE", "0.20"))
# (2026-08-25) Lúc khớp tay đang Engage (joint_control.is_engaged()), cánh tay
# tự nó lọt vào vùng nhìn của Livox mid360 xa hơn thân/chân robot (self-return
# thân chỉ ~0.10-0.15m — xem comment MIN_DISTANCE ở trên — nhưng tay đưa ra
# phía trước để giải IK theo thùng có thể xa hơn hẳn 0.20m), nên chỉ TRONG
# lúc engage mới nới ngưỡng lọc self-return lên ARM_ENGAGED_MIN_DISTANCE.
# KHÔNG đổi MIN_DISTANCE nền — move/turn's "dừng bảo vệ" ngoài lúc engage vẫn
# cần thấy vật cản thật từ 0.20m như cũ.
ARM_ENGAGED_MIN_DISTANCE: float = float(os.environ.get("OBSTACLE_ARM_ENGAGED_MIN_DISTANCE", "0.5"))
CLUSTER_EPS: float = float(os.environ.get("OBSTACLE_CLUSTER_EPS", "0.2"))
CLUSTER_MIN: int = int(os.environ.get("OBSTACLE_CLUSTER_MIN", "5"))
GROUND_THICK: float = float(os.environ.get("OBSTACLE_GROUND_THICK", "0.1"))

# Danger thresholds (distance in meters)
DANGER_HIGH = 0.5
DANGER_MEDIUM = 1.5


def _fit_ground_plane(pts: np.ndarray) -> Optional[np.ndarray]:
    """RANSAC plane fitting — tìm mặt phẳng ground (z ≈ const).

    Returns plane normal + offset, hoặc None nếu fail.
    Subsample nếu > 3000 points để tăng tốc — ĐO ĐƯỢC TRỰC TIẾP: bản trước
    lấy mẫu 3000 điểm để chọn 3 điểm dựng mặt phẳng NHƯNG lại tính điểm
    inlier trên TOÀN BỘ mảng gốc (không dùng mẫu), làm mất tác dụng tăng tốc
    (RANSAC chuẩn chấm điểm trên CHÍNH mẫu đã lấy — mẫu i.i.d. đủ đại diện
    cho tập đầy đủ, đó mới là lý do subsample "để tăng tốc" có tác dụng thật).
    Tính điểm trên non_ground/xyz đầy đủ (55k+ điểm thật, đo ~0.7-0.8s) là
    một phần nguyên nhân gây "lag" khi endpoint /api/sensors/livox/obstacles
    bị gọi tần suất cao (panel Kịch bản's dừng bảo vệ, mỗi 250ms).
    """
    if len(pts) < 10:
        return None

    # Subsample for speed
    max_ransac_pts = 3000
    if len(pts) > max_ransac_pts:
        idx = np.random.choice(len(pts), max_ransac_pts, replace=False)
        ransac_pts = pts[idx]
    else:
        ransac_pts = pts

    best_inliers = 0
    best_plane = None
    n_iter = min(80, len(ransac_pts))

    for _ in range(n_iter):
        idx = np.random.choice(len(ransac_pts), 3, replace=False)
        p0, p1, p2 = ransac_pts[idx[0]], ransac_pts[idx[1]], ransac_pts[idx[2]]

        v1 = p1 - p0
        v2 = p2 - p0
        normal = np.cross(v1, v2)
        norm = np.linalg.norm(normal)
        if norm < 1e-6:
            continue
        normal /= norm

        d = -np.dot(normal, p0)
        dists = np.abs(np.dot(ransac_pts, normal) + d)
        inliers = np.sum(dists < GROUND_THICK)

        if inliers > best_inliers:
            best_inliers = inliers
            best_plane = (normal, d)

    return best_plane


def _euclidean_clustering(pts: np.ndarray, eps: float, min_pts: int) -> list:
    """Euclidean clustering (DBSCAN-like, single-linkage: 2 điểm cùng cụm nếu
    có đường nối các điểm cách nhau <= eps).

    (2026-08-15) ĐO ĐƯỢC TRỰC TIẾP: bản Python thuần trước đây (BFS + hash
    voxel thủ công, gọi np.linalg.norm() TỪNG CẶP điểm một trong vòng lặp)
    mất 15-25 GIÂY với ~12k điểm — quá chậm để khối "Di chuyển"/"Quay" (panel
    Kịch bản) gọi mỗi 250ms lúc kiểm tra vật cản (xem
    useScriptRunner.js's runMove/runTurn), gây "lag" toàn hệ thống (backend
    bận giải một request cũ trong lúc dồn thêm request mới). Thay bằng
    scipy.spatial.cKDTree.query_pairs() + scipy.sparse.csgraph
    connected_components() — CÙNG NGỮ NGHĨA (single-linkage qua radius graph)
    nhưng vector hoá/C-implementation, nhanh hơn nhiều bậc cho cùng dữ liệu.

    Returns list of arrays, mỗi array là 1 cluster.
    """
    if len(pts) == 0:
        return []

    from scipy.spatial import cKDTree
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    xyz = pts[:, :3]
    n = len(xyz)
    tree = cKDTree(xyz)
    pairs = tree.query_pairs(r=eps, output_type="ndarray")
    if len(pairs) == 0:
        # Không cặp điểm nào đủ gần — mỗi điểm là 1 "cụm" riêng, chỉ giữ lại
        # nếu min_pts <= 1 (hiếm khi cấu hình vậy, nhưng xử lý cho đúng).
        return [pts[[i]] for i in range(n)] if min_pts <= 1 else []

    row = np.concatenate([pairs[:, 0], pairs[:, 1]])
    col = np.concatenate([pairs[:, 1], pairs[:, 0]])
    graph = coo_matrix((np.ones(len(row), dtype=np.int8), (row, col)), shape=(n, n))
    _, labels = connected_components(graph, directed=False)

    clusters = []
    for label in np.unique(labels):
        idx = np.where(labels == label)[0]
        if len(idx) >= min_pts:
            clusters.append(pts[idx])
    return clusters


def _compute_danger(distance: float, height: float) -> str:
    """评估 danger level dựa vào khoảng cách + chiều cao."""
    if distance < DANGER_HIGH or (height > 0.5 and distance < DANGER_MEDIUM):
        return "high"
    elif distance < DANGER_MEDIUM or height > 0.8:
        return "medium"
    return "low"


def detect_obstacles() -> Optional[Dict[str, Any]]:
    """Phát hiện vật caser từ point cloud tích luỹ."""
    pts = livox_ros2.get_pointcloud_points()
    if pts is None or len(pts) == 0:
        return None

    xyz = pts[:, :3].astype(np.float64)
    total = len(xyz)

    # Filter by distance — 2D (XY, KHÔNG tính Z) để KHỚP đúng cách "distance"
    # từng vật cản được báo cáo bên dưới (distance = norm(centroid[:2]),
    # cũng chỉ XY). Dùng 3D trước đây từng lọt sót: điểm Z cao/XY nhỏ (vd vai
    # robot) qua được ngưỡng 3D≥MIN_DISTANCE nhưng "distance" báo ra vẫn nhỏ
    # hơn MIN_DISTANCE — đo được trực tiếp (cụm 8 điểm, cao 0.01m, ±80°, cách
    # 0.147-0.150m vẫn lọt qua khi lọc 3D). MIN_DISTANCE loại tự-phát-hiện
    # thân robot (xem comment MIN_DISTANCE ở trên), MAX_DISTANCE loại điểm
    # quá xa không liên quan an toàn gần.
    min_distance = ARM_ENGAGED_MIN_DISTANCE if joint_control.is_engaged() else MIN_DISTANCE
    dists_xy = np.linalg.norm(xyz[:, :2], axis=1)
    mask = (dists_xy >= min_distance) & (dists_xy <= MAX_DISTANCE)
    xyz = xyz[mask]
    if len(xyz) == 0:
        return _empty_result(total)

    # Ground segmentation
    plane = _fit_ground_plane(xyz)
    ground_pts = []
    non_ground = xyz

    if plane is not None:
        normal, d = plane
        dists_to_plane = np.abs(np.dot(xyz, normal) + d)
        ground_mask = dists_to_plane < GROUND_THICK
        ground_pts = xyz[ground_mask]
        non_ground = xyz[~ground_mask]

    # Filter by height above ground
    if len(ground_pts) > 0:
        ground_z = np.median(ground_pts[:, 2])
        height_mask = (non_ground[:, 2] - ground_z) > MIN_HEIGHT
        non_ground = non_ground[height_mask]

    if len(non_ground) == 0:
        return {
            "obstacles": [],
            "count": 0,
            "nearest_distance": float("inf"),
            "ground_points": len(ground_pts),
            "total_points": total,
            "ts": time.time(),
        }

    # Clustering
    clusters = _euclidean_clustering(non_ground, CLUSTER_EPS, CLUSTER_MIN)

    # Build obstacle list
    obstacles = []
    nearest = float("inf")

    for i, cluster in enumerate(clusters):
        centroid = cluster.mean(axis=0)
        bbox_min = cluster.min(axis=0)
        bbox_max = cluster.max(axis=0)
        height = float(bbox_max[2] - bbox_min[2])
        distance = float(np.linalg.norm(centroid[:2]))  # 2D distance

        # Angle from robot forward (x-axis)
        angle = float(np.degrees(np.arctan2(centroid[1], centroid[0])))

        danger = _compute_danger(distance, height)

        if distance < nearest:
            nearest = distance

        obstacles.append({
            "id": i,
            "centroid": centroid.tolist(),
            "bbox_min": bbox_min.tolist(),
            "bbox_max": bbox_max.tolist(),
            "height": round(height, 3),
            "distance": round(distance, 3),
            "angle_deg": round(angle, 1),
            "danger_level": danger,
            "num_points": len(cluster),
        })

    # Sort by distance
    obstacles.sort(key=lambda o: o["distance"])

    return {
        "obstacles": obstacles,
        "count": len(obstacles),
        "nearest_distance": round(nearest, 3) if nearest < float("inf") else None,
        "ground_points": len(ground_pts),
        "total_points": total,
        "ts": time.time(),
    }


def _empty_result(total: int) -> Dict[str, Any]:
    return {
        "obstacles": [],
        "count": 0,
        "nearest_distance": None,
        "ground_points": 0,
        "total_points": total,
        "ts": time.time(),
    }


def get_obstacles_json(**kwargs) -> Optional[str]:
    """Trả obstacles dạng JSON string."""
    result = detect_obstacles()
    if result is None:
        return None
    return json.dumps(result)


def get_status() -> dict:
    arm_engaged = joint_control.is_engaged()
    return {
        "min_height": MIN_HEIGHT,
        "max_distance": MAX_DISTANCE,
        "min_distance": MIN_DISTANCE,
        "arm_engaged_min_distance": ARM_ENGAGED_MIN_DISTANCE,
        "arm_engaged": arm_engaged,
        "effective_min_distance": ARM_ENGAGED_MIN_DISTANCE if arm_engaged else MIN_DISTANCE,
        "cluster_eps": CLUSTER_EPS,
        "cluster_min": CLUSTER_MIN,
    }
