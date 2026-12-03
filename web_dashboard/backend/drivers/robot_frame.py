"""
robot_frame.py — Chuỗi biến đổi mid360_link → world (odom frame).

Point cloud từ livox_ros2 đã ở frame **mid360_link** (driver lật 180° quanh X vì
cảm biến gắn úp ngược). Muốn cộng dồn thành bản đồ thì phải đưa về world frame,
qua đúng chuỗi khớp của URDF cộng với tư thế thật của robot:

    world ←(odom x,y,yaw)← base_footprint ←(IMU roll,pitch)← thân
          ←(t_torso)← torso_link ←(mount)← mid360_link

Ba nguồn số liệu, mỗi nguồn lo một phần:
    • odom (`rt/dog_odom`)  — x, y, yaw. Đây là thứ làm bản đồ tích luỹ được.
      (`rt/odom` KHÔNG tồn tại trên G1 này — xem drivers/odometry.py.)
    • IMU (`rt/lowstate`)   — roll, pitch. BẮT BUỘC cho map 2D: thân nghiêng 5°
      thì điểm sàn ở xa 8 m bị nâng lên 0.7 m và bị chấm thành TƯỜNG GIẢ.
    • URDF (hằng số)        — offset cứng torso_link và mid360_joint.

Vì sao yaw lấy odom mà không lấy IMU: yaw của IMU là hướng la bàn tuyệt đối,
không cùng gốc với x/y của odom, trộn hai nguồn sẽ làm bản đồ xoay lệch dần.

Đối chiếu thực nghiệm: cloud thật có mặt sàn ở z ≈ −1.25 trong frame mid360_link,
khớp đúng LIDAR_HEIGHT_M = 0.84086 + 0.40618 = 1.24704 tính từ URDF.
"""

import math
from typing import Optional, Tuple

import numpy as np

from drivers import odometry, sensors
from drivers.perception_sensors import MID360_MOUNT

# torso_link trong frame base_footprint (mặt sàn ngay dưới robot), lấy từ
# g1_29dof.urdf theo đúng cách G1Model dựng: mọi khớp = 0, nâng cho bàn chân
# chạm sàn (baseHeight = 0.75686 + 0.03). Trùng với DEFAULT_ALIGN ở frontend
# (features/mapping/hooks/useCloudAlign.js) để map 2D và cloud 3D chồng khít.
TORSO_IN_FOOTPRINT = np.array([-0.00396, 0.0, 0.84086], dtype=np.float64)

MOUNT_XYZ = np.array(MID360_MOUNT["xyz"], dtype=np.float64)
MOUNT_RPY = MID360_MOUNT["rpy"]

# Chiều cao LiDAR so với mặt sàn khi robot đứng thẳng — dùng để đặt ngưỡng cắt
# theo độ cao và để kiểm tra nhanh (mặt sàn phải ra z ≈ 0 sau khi biến đổi).
LIDAR_HEIGHT_M = float(TORSO_IN_FOOTPRINT[2] + MOUNT_XYZ[2])


def _rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def _rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def _rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def _rpy(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """Quy ước rpy của URDF: R = Rz·Ry·Rx (xoay quanh trục cố định X→Y→Z)."""
    return _rot_z(yaw) @ _rot_y(pitch) @ _rot_x(roll)


# Hằng số — mount không đổi khi chạy, tính sẵn một lần.
_R_MOUNT = _rpy(MOUNT_RPY[0], MOUNT_RPY[1], MOUNT_RPY[2])

# Yaw IMU lúc khởi động, làm gốc cho chế độ "không có odom". IMU cho yaw TUYỆT
# ĐỐI (la bàn), còn bản đồ cần yaw TƯƠNG ĐỐI so với lúc bắt đầu quét — trừ đi
# gốc này để frame đầu tiên luôn nằm ở yaw = 0.
_imu_yaw_origin: Optional[float] = None


def _wrap_pi(a: float) -> float:
    """Gói góc về (−π, π]. Không gói thì hiệu hai yaw quanh ±π nhảy 2π."""
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def reset_yaw_origin():
    """Đặt lại gốc yaw IMU về hướng hiện tại. Gọi khi xoá bản đồ."""
    global _imu_yaw_origin
    _imu_yaw_origin = None

# Gốc yaw của IMU, chốt ở frame đầu tiên khi phải dùng IMU thay odom.
#
# yaw của IMU là hướng tuyệt đối (kiểu la bàn) nên không cùng gốc với odom; trừ
# đi giá trị đầu tiên để bản đồ bắt đầu ở yaw = 0 thay vì bị xoay lệch sẵn một
# góc cố định. Chốt một lần rồi giữ — chốt lại giữa phiên sẽ làm bản đồ nhảy.
_imu_yaw_origin: Optional[float] = None


def get_body_rpy() -> Tuple[float, float, float]:
    """(roll, pitch, yaw) radian từ IMU. Trả (0,0,0) nếu chưa có số liệu."""
    try:
        snap = sensors.get_latest()
        rpy = snap.get("rpy")
        if rpy and len(rpy) >= 3:
            r, p, y = float(rpy[0]), float(rpy[1]), float(rpy[2])
            if all(math.isfinite(v) for v in (r, p, y)):
                return r, p, y
    except Exception:
        pass
    return 0.0, 0.0, 0.0


def get_transform(use_odom: bool = True, use_imu: bool = True, timestamp: float = None):
    """Ma trận (R, t) đưa điểm mid360_link → world.

    Returns
    -------
    (R, t, pose) : (3,3) float64, (3,) float64, dict
        pose là snapshot odometry đã dùng (để caller biết robot đứng ở đâu).
    """
    global _imu_yaw_origin

    pose = odometry.get_pose_at(timestamp) if timestamp is not None else odometry.get_pose()

    roll = pitch = 0.0
    imu_yaw = 0.0
    if use_imu:
        roll, pitch, imu_yaw = get_body_rpy()

    odom_ok = bool(use_odom and pose["valid"])

    if odom_ok:
        yaw = pose["yaw"]
        ox, oy = pose["x"], pose["y"]
    else:
        # Không có odom: vẫn BẮT BUỘC bù yaw bằng IMU, nếu không thì mọi frame
        # được coi như robot chưa từng quay — cloud cũ sẽ xoay theo thân robot và
        # bản đồ "chạy theo" người dùng đúng như triệu chứng đang thấy. Mất odom
        # chỉ mất phần dịch chuyển (x, y), không phải phần quay.
        if use_imu:
            if _imu_yaw_origin is None:
                _imu_yaw_origin = imu_yaw
            yaw = _wrap_pi(imu_yaw - _imu_yaw_origin)
        else:
            yaw = 0.0
        ox = oy = 0.0

    # Thân nghiêng quanh gốc base_footprint (ở mặt sàn), nên offset torso phải
    # nằm TRONG phép quay này — đặt ngoài sẽ sai vị trí LiDAR khi robot nghiêng.
    r_body = _rot_z(yaw) @ _rot_y(pitch) @ _rot_x(roll)

    r_total = r_body @ _R_MOUNT
    t_total = r_body @ (TORSO_IN_FOOTPRINT + MOUNT_XYZ) + np.array([ox, oy, 0.0])

    # pose ĐÃ DÙNG, không phải pose thô của odom: caller (occupancy_2d) cần biết
    # góc/vị trí thực sự áp vào cloud để quyết định có gộp frame hay không. Trả
    # dict thô sẽ báo valid=False dù IMU vẫn bù quay được — và bản đồ đứng im.
    pose_used = dict(pose)
    pose_used.update({
        "x": ox, "y": oy, "yaw": yaw,
        "roll": roll, "pitch": pitch,
        "odom_ok": odom_ok,
        # "odom" = quay + dịch chuyển. "imu" = chỉ quay (robot xoay tại chỗ vẫn
        # dựng được bản đồ đúng; đi bộ thì cloud sẽ nhoè vì thiếu x/y).
        "source": "odom" if odom_ok else ("imu" if use_imu else "none"),
        "valid": odom_ok or (use_imu and _imu_yaw_origin is not None),
    })
    return r_total, t_total, pose_used


def to_world(pts: np.ndarray, use_odom: bool = True, use_imu: bool = True,
             timestamp: float = None):
    """Biến đổi (N,3+) điểm mid360_link → world.

    Returns
    -------
    (xyz_world, sensor_origin, pose) : (N,3) float64, (3,) float64, dict
        sensor_origin là vị trí LiDAR trong world — gốc để ray-cast vùng trống.
    """
    r, t, pose = get_transform(use_odom=use_odom, use_imu=use_imu, timestamp=timestamp)
    xyz = np.ascontiguousarray(pts[:, :3], dtype=np.float64)
    # (R @ xyz.T).T viết dưới dạng xyz @ R.T — tránh hai lần transpose mảng lớn.
    return xyz @ r.T + t, t, pose


def get_status() -> dict:
    roll, pitch, yaw = get_body_rpy()
    return {
        "lidar_height_m": round(LIDAR_HEIGHT_M, 5),
        "torso_in_footprint": TORSO_IN_FOOTPRINT.tolist(),
        "mount_xyz": MOUNT_XYZ.tolist(),
        "mount_rpy": list(MOUNT_RPY),
        "imu_roll_deg": round(math.degrees(roll), 2),
        "imu_pitch_deg": round(math.degrees(pitch), 2),
        "imu_yaw_deg": round(math.degrees(yaw), 2),
        "odom": odometry.get_status(),
    }
