"""
box_grip_ik.py — Giải IK 2 tay gắp thùng detect (chế độ "open" ONLY), bản
BACKEND của nút "Giải IK theo thùng detect" + "Áp dụng" ở JointControl.jsx
(xem frontend/src/features/mapping/hooks/useScriptRunner.js's runArmJoints
action "box_grip_ik" — file này port THẲNG từ đó để script_runner.py (chạy ở
backend, không có trình duyệt/THREE.js) gọi được).

Port TỪ (không tự chế công thức, chỉ dịch ngôn ngữ — sai một dấu ở đây là tay
thật đưa sai chỗ):
    frontend/src/features/pose/scene/lib/foundationPoseWorld.js
        resolveFoundationPoseWorld() — pose thùng (optical → world)
    frontend/src/features/mapping/hooks/useCloudAlign.js
        DEFAULT_ALIGN + torso_link's pos/quat — khung "world" mà
        resolveFoundationPoseWorld() thực ra dùng ở trang Mapping (xem giải
        thích "world" ở dưới, KHÔNG phải toạ độ bản đồ/odom thật)
    frontend/src/features/arm-ik/armIk.js
        ARM_CHAIN/armForwardKinematics/solveArmIk/boxGripTargets/
        solveBoxGripIk — CHỈ port nhánh armMode="open" (script kịch bản không
        bao giờ gọi "close", nhánh đó có 2 lượt giải lồng nhau phức tạp hơn
        hẳn, không port cho đỡ diện tích sai số).

=== "world" ở đây KHÔNG phải toạ độ bản đồ/odom thật ===

useCloudAlign.js's torso_link CHỦ Ý bỏ qua yaw IMU và không hề cộng x/y odom
(đọc kỹ docstring/comment gốc: "Cloud ở trang này là hệ quy chiếu THÂN — chỉ
cần cân bằng theo trọng lực"), CHỈ áp roll/pitch đo được từ IMU quanh một
điểm chốt cố định ngay trên mắt cá chân (pivot, không phải quanh thân) — tức
đây là hệ quy chiếu GẮN VÀO ROBOT (robot đứng ở gốc, mặt luôn hướng +X), khớp
ĐÚNG với armIk.js's armForwardKinematics's torsoFrame() (cũng cố định, "giữ
chân/eo ở 0 rad"). Hai bên PHẢI cùng một quy ước hệ quy chiếu thì thùng mới
gắp đúng chỗ — dùng robot_frame.py's odom/yaw thật ở đây sẽ SAI (thùng lệch
đi đúng bằng độ dịch chuyển/quay của robot kể từ lúc bật SLAM).

DEFAULT_ALIGN (x=-0.00396, y=0, z=0.84086, rollDeg=pitchDeg=yawDeg=0,
useImu=True) là hằng số MẶC ĐỊNH của useCloudAlign — người dùng có thể chỉnh
tay qua UI Mapping (localStorage "mapping.cloudAlign.v3", bù sai số lắp đặt),
backend không thấy được giá trị đã chỉnh tay đó. Chấp nhận được: đây vốn là
một hiệu chỉnh thủ công hiếm khi đụng tới sau khi căn xong một lần.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np

import state_store
# Use the same camera-process-owned pose cache as box alignment.  The main
# backend must not open a competing FoundationPose DDS subscriber.
from drivers import foundationpose_client as foundationpose_dds, robot_frame
from drivers.g1sdk.constants import G1_EDU_ARM_JOINT_LIMITS_RAD
from drivers.perception_sensors import D435I_MOUNT

# --- useCloudAlign.js's DEFAULT_ALIGN (xem docstring module) ---
_ALIGN_XY = (-0.00396, 0.0)
_ALIGN_Z = 0.84086
_ALIGN_PIVOT_Z = _ALIGN_Z - 0.054   # = align.z - 0.054, mắt cá chân
_ALIGN_TORSO_LOCAL = np.array([_ALIGN_XY[0], _ALIGN_XY[1], 0.054], dtype=np.float64)

# --- armIk.js's ROBOT_BASE_HEIGHT (coords.js), torsoFrame() offset ---
ROBOT_BASE_HEIGHT = 0.793
_TORSO_OFFSET_1 = np.array([-0.0039635, 0.0, 0.035], dtype=np.float64)
_TORSO_OFFSET_2 = np.array([0.0, 0.0, 0.019], dtype=np.float64)

ARM_IK_JOINTS = {
    "left": [15, 16, 17, 18, 19, 20, 21],
    "right": [22, 23, 24, 25, 26, 27, 28],
}
CONTROLLED_JOINTS = {
    "left": [15, 16, 17, 18, 19, 21],
    "right": [22, 23, 24, 25, 26, 28],
}
# (2026-08-21) Đồng bộ với armIk.js's OPEN_GRIP_CLEARANCE_M — hai bản PHẢI
# khớp số (script kịch bản chạy đường này, ArmIkPage.jsx chạy đường JS, cùng
# một constant ý nghĩa).
OPEN_GRIP_CLEARANCE_M = 0.09
IK_POSITION_TOLERANCE_M = 0.040
# Exploratory solver-dispatch gates widened on 2026-10-23 at operator request.
# These are pilot dispatch limits only; physical approach success is measured
# separately from the robot's observed palm-to-target error.
IK_ORIENTATION_TOLERANCE_RAD = math.radians(40.0)
DEFAULT_BOX_SIZE_M = [0.24, 0.36, 0.15]
SHOULDER_YAW_LIMIT_RAD = math.pi / 3
# Đồng bộ với armIk.js's MAX_SHOULDER_ABDUCTION_RAD — xem docstring ở đó
# (giới hạn góc dang vai khi thùng gần vai, tránh "banh ngang"/IK không hội
# tụ khi thùng sát ngực).
MAX_SHOULDER_ABDUCTION_RAD = (40 * math.pi) / 180

OPEN_SHOULDER_ROLL_BAND_DEG = 20
OPEN_SHOULDER_ROLL_MIN_WIDTH_M = 0.2
OPEN_SHOULDER_ROLL_MAX_WIDTH_M = 0.6
OPEN_SHOULDER_ROLL_MIN_DEG = 12
OPEN_SHOULDER_ROLL_MAX_DEG = 38

# Chuỗi URDF NGUYÊN VĂN armIk.js's ARM_CHAIN — {xyz, rpy, axis} mỗi khớp,
# axis=None ở khớp cuối (điểm nắm, không xoay).
ARM_CHAIN = {
    "left": [
        {"xyz": (0.0039563, 0.10022, 0.23778), "rpy": (0.27931, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0, 0.038, -0.013831), "rpy": (-0.27925, 0, 0), "axis": (1, 0, 0)},
        {"xyz": (0, 0.00624, -0.1032), "rpy": (0, 0, 0), "axis": (0, 0, 1)},
        {"xyz": (0.015783, 0, -0.080518), "rpy": (0, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0.1, 0.00188791, -0.01), "rpy": (0, 0, 0), "axis": (1, 0, 0)},
        {"xyz": (0.038, 0, 0), "rpy": (0, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0.046, 0, 0), "rpy": (0, 0, 0), "axis": (0, 0, 1)},
        # Exact fixed palm joint from g1_29dof.urdf. The solver target is the
        # rubber-hand palm frame, not the wrist-yaw pivot.
        {"xyz": (0.1074147, -0.0116273, 0.0102105), "rpy": (0, 0, 0), "axis": None},
    ],
    "right": [
        {"xyz": (0.0039563, -0.10021, 0.23778), "rpy": (-0.27931, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0, -0.038, -0.013831), "rpy": (0.27925, 0, 0), "axis": (1, 0, 0)},
        {"xyz": (0, -0.00624, -0.1032), "rpy": (0, 0, 0), "axis": (0, 0, 1)},
        {"xyz": (0.015783, 0, -0.080518), "rpy": (0, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0.1, -0.00188791, -0.01), "rpy": (0, 0, 0), "axis": (1, 0, 0)},
        {"xyz": (0.038, 0, 0), "rpy": (0, 0, 0), "axis": (0, 1, 0)},
        {"xyz": (0.046, 0, 0), "rpy": (0, 0, 0), "axis": (0, 0, 1)},
        {"xyz": (0.1074140, 0.0116273, 0.0102105), "rpy": (0, 0, 0), "axis": None},
    ],
}

I3 = np.eye(3)


# ---------------------------------------------------------------------------
# Toán ma trận nhỏ — y hệt armIk.js (matmul/matvec/compose/rotX-Y-Z...)
# ---------------------------------------------------------------------------

def _rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def _rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def _rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def _rot_axis(axis, angle: float) -> np.ndarray:
    if axis[0]:
        return _rot_x(angle)
    if axis[1]:
        return _rot_y(angle)
    return _rot_z(angle)


def rotation_from_rpy(rpy) -> np.ndarray:
    roll, pitch, yaw = rpy
    return _rot_z(yaw) @ _rot_y(pitch) @ _rot_x(roll)


def rpy_from_rotation(R: np.ndarray) -> List[float]:
    pitch = math.asin(max(-1.0, min(1.0, -R[2][0])))
    cp = math.cos(pitch)
    if abs(cp) > 1e-7:
        return [math.atan2(R[2][1], R[2][2]), pitch, math.atan2(R[1][0], R[0][0])]
    return [0.0, pitch, math.atan2(-R[0][1], R[1][1])]


def _upright_cuboid_rpy(box_rpy) -> List[float]:
    """Resolve the 180° cuboid ambiguity using the task's upright-box prior.

    The measured model has local Z as its 145 mm height axis and is symmetric
    under a half-turn about local Y. If FoundationPose reports that axis down,
    choose the equivalent upright branch while preserving local Y (the tagged
    front-face normal for this setup). This is a pose disambiguation, not a
    relaxation of the IK acceptance gates.
    """
    rotation = rotation_from_rpy(box_rpy)
    if float(rotation[2, 2]) < 0.0:
        rotation = rotation @ _rot_y(math.pi)
    return rpy_from_rotation(rotation)


def _rotation_log(R: np.ndarray) -> np.ndarray:
    cos_angle = max(-1.0, min(1.0, (R[0][0] + R[1][1] + R[2][2] - 1) / 2))
    angle = math.acos(cos_angle)
    skew = np.array([R[2][1] - R[1][2], R[0][2] - R[2][0], R[1][0] - R[0][1]])
    if angle < 1e-7:
        return skew / 2
    sin_angle = math.sin(angle)
    if abs(sin_angle) < 1e-7:
        return np.array([(angle / 2) * (math.copysign(1.0, v) if v != 0 else 1.0) for v in skew])
    return skew * (angle / (2 * sin_angle))


def _rotation_x_axis(R: np.ndarray) -> np.ndarray:
    return np.array([R[0][0], R[1][0], R[2][0]])


# ---------------------------------------------------------------------------
# Pose thùng (optical → "world" quy ước robot-gắn-cứng, xem docstring module)
# ---------------------------------------------------------------------------

# _permMatrix ở foundationPoseWorld.js: optical(+X phải/+Y xuống/+Z tới
# trước) → local(+X tới trước/+Y trái/+Z lên).
_R_PERM = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]], dtype=np.float64)
_R_Z_CORRECTION = _rot_z(-math.pi / 2)  # khớp frontend: OBJECT_Z_CORRECTION_QUAT, −90° quanh Z vật thể

_D435_MOUNT_R = rotation_from_rpy(D435I_MOUNT["rpy"])
_D435_MOUNT_XYZ = np.array(D435I_MOUNT["xyz"], dtype=np.float64)


def _quat_xyzw_to_matrix(x: float, y: float, z: float, w: float) -> np.ndarray:
    """Chuẩn (khớp THREE.Quaternion/Matrix4.makeRotationFromQuaternion)."""
    n = x * x + y * y + z * z + w * w
    if n < 1e-12:
        return I3.copy()
    s = 2.0 / n
    xx, yy, zz = x * x * s, y * y * s, z * z * s
    xy, xz, yz = x * y * s, x * z * s, y * z * s
    wx, wy, wz = w * x * s, w * y * s, w * z * s
    return np.array([
        [1 - (yy + zz), xy - wz, xz + wy],
        [xy + wz, 1 - (xx + zz), yz - wx],
        [xz - wy, yz + wx, 1 - (xx + yy)],
    ])


def _camera_pose() -> Tuple[np.ndarray, np.ndarray]:
    """(R_cam, t_cam) — pose camera D435i trong hệ "world" của useCloudAlign
    (robot-gắn-cứng, KHÔNG phải odom/bản đồ thật — xem docstring module).

    torso_link: pivot cố định [0,0,_ALIGN_PIVOT_Z] (mắt cá chân) + R(roll,
    pitch, yaw=0)·[_ALIGN_TORSO_LOCAL] — ĐÚNG công thức useCloudAlign.js
    (yaw IMU CHỦ Ý bỏ qua, xem docstring). D435i: mount cố định (torso_link →
    d435_link, perception_sensors.py's D435I_MOUNT) nhân tiếp lên trên.
    """
    roll, pitch, _yaw = robot_frame.get_body_rpy()
    r_body = _rot_y(pitch) @ _rot_x(roll)   # yaw=0, xem docstring
    torso_pos = np.array([0.0, 0.0, _ALIGN_PIVOT_Z]) + r_body @ _ALIGN_TORSO_LOCAL

    r_cam = r_body @ _D435_MOUNT_R
    t_cam = torso_pos + r_body @ _D435_MOUNT_XYZ
    return r_cam, t_cam


def _resolve_box_pose() -> Tuple[Optional[List[float]], Optional[List[float]], Optional[str]]:
    """(boxPosition, boxRpy, error) — error != None nếu chưa track được thùng."""
    pose = foundationpose_dds.get_pose()
    if not pose.get("running") or not pose.get("position_m") or not pose.get("quaternion_xyzw"):
        return None, None, "FoundationPose chưa track vật thể nào (running=false)"

    ox, oy, oz = pose["position_m"]
    qx, qy, qz, qw = pose["quaternion_xyzw"]

    pos_local = _R_PERM @ np.array([ox, oy, oz])
    r_raw = _quat_xyzw_to_matrix(qx, qy, qz, qw)
    r_optical = r_raw @ _R_Z_CORRECTION
    r_local = _R_PERM @ r_optical

    r_cam, t_cam = _camera_pose()
    world_pos = r_cam @ pos_local + t_cam
    world_r = r_cam @ r_local

    return world_pos.tolist(), rpy_from_rotation(world_r), None


def read_box_size_m() -> List[float]:
    try:
        size = state_store.get_section("boxTargetSizeM")
        if isinstance(size, (list, tuple)) and len(size) == 3:
            return [float(v) for v in size]
    except Exception:
        pass
    return list(DEFAULT_BOX_SIZE_M)


# ---------------------------------------------------------------------------
# boxGripTargets() — mặt nào (local +Y/-Y) cho tay nào, xem armIk.js docstring
# (fix 180°: chọn theo mặt local đang THẬT SỰ nằm bên world +Y, không cố định)
# ---------------------------------------------------------------------------

def _shoulder_position(side: str) -> np.ndarray:
    """Vị trí vai (q=0) — vị trí frame[0] KHÔNG phụ thuộc q[0] (chỉ xoay, dịch
    bằng 0), nên tính thẳng torso+xyz[0] mà không cần chạy FK đủ 7 khớp."""
    R, t = _torso_frame()
    return t + R @ np.array(ARM_CHAIN[side][0]["xyz"], dtype=np.float64)


def box_grip_targets(box_position, box_rpy, box_size, grip_clearance: float = 0.0) -> dict:
    box_rotation = rotation_from_rpy(box_rpy)
    half_width = box_size[1] / 2.0
    safe_clearance = max(0.0, grip_clearance)
    desired_offset = half_width + safe_clearance

    local_plus_y_world = box_rotation @ np.array([0.0, 1.0, 0.0])
    plus_y_is_left = local_plus_y_world[1] >= 0

    # Thùng đối xứng 2 chiều quanh trục Z cục bộ (2 mặt ±Y song song, gắp mặt
    # nào cũng như nhau) — khi đổi mặt +Y sang bên world khác (plus_y_is_left
    # đổi dấu), hướng mục tiêu (target_rotation, canh trục X cục bộ bàn tay ở
    # mode "axis") PHẢI xoay bù thêm 180° quanh Z CỦA CHÍNH THÙNG, không thì
    # solver ráng canh tay theo trục X đã lật ngược so với lúc 0°, ra tư thế
    # vẹo/kẹt dù thùng nhìn y hệt (đối xứng) — bug đã sửa ở armIk.js cùng
    # phiên, port lại đây (KHÔNG có ở bản armIk.js lúc fork này đọc source).
    target_rotation_base = box_rotation if plus_y_is_left else box_rotation @ _rot_z(math.pi)

    out = {}
    box_pos = np.array(box_position, dtype=np.float64)
    for side in ("left", "right"):
        wants_plus_y = plus_y_is_left if side == "left" else (not plus_y_is_left)
        sign = 1.0 if wants_plus_y else -1.0

        # Co offset lại khi thùng gần vai — xem docstring MAX_SHOULDER_ABDUCTION_RAD.
        reach_m = float(np.linalg.norm(box_pos - _shoulder_position(side)))
        capped_offset = min(desired_offset, reach_m * math.tan(MAX_SHOULDER_ABDUCTION_RAD))

        local_offset = np.array([0.0, sign * capped_offset, 0.0])
        world_offset = box_rotation @ local_offset
        target_rotation = target_rotation_base.copy()
        out[side] = {
            "position": (box_pos + world_offset).tolist(),
            "rotation": target_rotation,
            "rpy": rpy_from_rotation(target_rotation),
        }
    return out


def _shoulder_roll_limits_for_box_width(side: str, box_width: float) -> Tuple[float, float]:
    safe_width = box_width if math.isfinite(box_width) else DEFAULT_BOX_SIZE_M[1]
    width_ratio = max(0.0, min(1.0, (safe_width - OPEN_SHOULDER_ROLL_MIN_WIDTH_M)
                                / (OPEN_SHOULDER_ROLL_MAX_WIDTH_M - OPEN_SHOULDER_ROLL_MIN_WIDTH_M)))
    center_deg = OPEN_SHOULDER_ROLL_MIN_DEG + width_ratio * (OPEN_SHOULDER_ROLL_MAX_DEG - OPEN_SHOULDER_ROLL_MIN_DEG)
    deg_to_rad = math.pi / 180.0
    low = (center_deg - OPEN_SHOULDER_ROLL_BAND_DEG) * deg_to_rad
    high = (center_deg + OPEN_SHOULDER_ROLL_BAND_DEG) * deg_to_rad
    if side == "right":
        return -high, -low
    return low, high


def _joint_limits_for_open_mode(box_width: float) -> Dict[int, Tuple[float, float]]:
    """jointLimitsForArmMode(mode="open", boxWidth) — CHỈ nhánh open (xem
    docstring module: nhánh close không port)."""
    left_roll = _shoulder_roll_limits_for_box_width("left", box_width)
    right_roll = _shoulder_roll_limits_for_box_width("right", box_width)
    return {
        16: left_roll,
        17: (-SHOULDER_YAW_LIMIT_RAD, SHOULDER_YAW_LIMIT_RAD),
        19: (0.0, 0.0),
        21: (0.0, 0.0),
        23: right_roll,
        24: (-SHOULDER_YAW_LIMIT_RAD, SHOULDER_YAW_LIMIT_RAD),
        26: (0.0, 0.0),
        28: (0.0, 0.0),
    }


# ---------------------------------------------------------------------------
# FK cánh tay — armForwardKinematics()
# ---------------------------------------------------------------------------

def _torso_frame() -> Tuple[np.ndarray, np.ndarray]:
    t = np.array([0.0, 0.0, ROBOT_BASE_HEIGHT]) + _TORSO_OFFSET_1 + _TORSO_OFFSET_2
    return I3.copy(), t


def arm_forward_kinematics(side: str, q) -> Tuple[np.ndarray, np.ndarray]:
    """(position, rotation) của điểm nắm — y hệt armIk.js's armForwardKinematics
    (chỉ trả position/rotation cuối, không cần `frames` trung gian — chỉ
    wrist_roll_to_align_z() bên dưới cần frame TẠI khớp wrist roll, tự tính
    lại riêng thay vì trả cả mảng frames cho MỌI lần gọi FK)."""
    chain = ARM_CHAIN[side]
    R, t = _torso_frame()
    for i, part in enumerate(chain):
        t = t + R @ np.array(part["xyz"], dtype=np.float64)
        R = R @ rotation_from_rpy(part["rpy"])
        if part["axis"] is not None:
            R = R @ _rot_axis(part["axis"], q[i] if i < len(q) else 0.0)
    return t, R


def wrist_roll_to_align_z(side: str, q) -> Tuple[float, float]:
    """(angle, error_rad) — góc wrist roll (q[4]) làm trục Z cục bộ của bàn
    tay song song trục Z THẾ GIỚI (lòng bàn tay nằm ngang) — NGUYÊN VĂN
    armIk.js's wristRollToAlignZ(). (2026-08-21) Port lại — trước đây bỏ vì
    open-mode gọi alignWristRoll=false, giờ bật lại theo yêu cầu."""
    chain = ARM_CHAIN[side]
    R, t = _torso_frame()
    for i in range(4):
        part = chain[i]
        t = t + R @ np.array(part["xyz"], dtype=np.float64)
        R = R @ rotation_from_rpy(part["rpy"])
        if part["axis"] is not None:
            R = R @ _rot_axis(part["axis"], q[i] if i < len(q) else 0.0)

    wrist = chain[4]
    t = t + R @ np.array(wrist["xyz"], dtype=np.float64)
    R = R @ rotation_from_rpy(wrist["rpy"])
    axis = R @ np.array(wrist["axis"], dtype=np.float64)
    current_z = (R @ _rot_axis(wrist["axis"], q[4] if len(q) > 4 else 0.0)) @ np.array([0.0, 0.0, 1.0])
    world_z = np.array([0.0, 0.0, 1.0])
    axis_len = float(np.linalg.norm(axis))

    target = 0.0
    if axis_len > 1e-9:
        axis_hat = axis / axis_len
        z_perp = current_z - np.dot(axis_hat, current_z) * axis_hat
        w_perp = world_z - np.dot(axis_hat, world_z) * axis_hat
        z_perp_len = float(np.linalg.norm(z_perp))
        w_perp_len = float(np.linalg.norm(w_perp))
        if z_perp_len > 1e-9 and w_perp_len > 1e-9:
            target = math.atan2(
                float(np.dot(np.cross(axis_hat, current_z), w_perp)) / (z_perp_len * w_perp_len),
                float(np.dot(z_perp, w_perp)) / (z_perp_len * w_perp_len),
            )

    joint_id = ARM_IK_JOINTS[side][4]
    lo, hi = G1_EDU_ARM_JOINT_LIMITS_RAD.get(joint_id, (-math.pi, math.pi))
    current = q[4] if len(q) > 4 else 0.0
    candidates = [max(lo, min(hi, current + value)) for value in (target, target + math.pi, target - math.pi)]

    best_angle, best_error, best_travel = current, math.inf, math.inf
    for candidate in candidates:
        rotated_z = (R @ _rot_axis(wrist["axis"], candidate)) @ np.array([0.0, 0.0, 1.0])
        error = math.acos(max(-1.0, min(1.0, float(np.dot(rotated_z, world_z)))))
        travel = abs(candidate - current)
        if error < best_error - 1e-9 or (abs(error - best_error) <= 1e-9 and travel < best_travel):
            best_angle, best_error, best_travel = candidate, error, travel
    return best_angle, best_error


def _resolved_joint_limit(joint_id: int, solver_limits: Optional[Dict[int, Tuple[float, float]]]) -> Tuple[float, float]:
    mech_lo, mech_hi = G1_EDU_ARM_JOINT_LIMITS_RAD.get(joint_id, (-math.pi, math.pi))
    if solver_limits and joint_id in solver_limits:
        req_lo, req_hi = solver_limits[joint_id]
        return max(mech_lo, req_lo), min(mech_hi, req_hi)
    return mech_lo, mech_hi


def _clamp_joint(joint_id: int, q: float, solver_limits) -> float:
    lo, hi = _resolved_joint_limit(joint_id, solver_limits)
    return max(lo, min(hi, q))


# ---------------------------------------------------------------------------
# solveArmIk() — Jacobian damped-least-squares, mode "axis" (+ point-only
# fallback) — NGUYÊN VĂN armIk.js, dùng numpy.linalg.lstsq/solve thay
# solveLinearSystem() thủ công (cùng nghiệm, gọn hơn — xem docstring hàm).
# ---------------------------------------------------------------------------

def _task_error(position, rotation, target_position, target_rotation, mode):
    position_error = np.array(target_position) - np.array(position)
    orientation_error = np.zeros(0)
    if mode == "pose":
        orientation_error = _rotation_log(target_rotation @ rotation.T)
    elif mode == "axis":
        orientation_error = _rotation_x_axis(target_rotation) - _rotation_x_axis(rotation)
    return position_error, orientation_error


def _orientation_error_magnitude(mode, orientation_error) -> float:
    if mode == "axis":
        return 2 * math.asin(min(1.0, float(np.linalg.norm(orientation_error)) / 2))
    return float(np.linalg.norm(orientation_error))


def _score_solution(position, rotation, target_position, target_rotation, mode, orientation_weight):
    position_error, orientation_error = _task_error(position, rotation, target_position, target_rotation, mode)
    orientation_error_rad = _orientation_error_magnitude(mode, orientation_error)
    position_error_m = float(np.linalg.norm(position_error))
    score = position_error_m + (0.0 if mode == "point" else orientation_weight * orientation_error_rad)
    return position_error_m, orientation_error_rad, score


def _solve_from_seed(side, seed, active_joint_indices, joint_limits, target_position, target_rotation,
                      mode, orientation_weight, max_iterations, damping):
    ids = ARM_IK_JOINTS[side]
    q = [_clamp_joint(ids[i], v, joint_limits) for i, v in enumerate(seed)]
    dimension = 3 if mode == "point" else 6
    eps = 1e-4

    for _iteration in range(max_iterations):
        position, rotation = arm_forward_kinematics(side, q)
        position_error, orientation_error = _task_error(position, rotation, target_position, target_rotation, mode)
        position_error_m = float(np.linalg.norm(position_error))
        orientation_error_rad = _orientation_error_magnitude(mode, orientation_error)
        if position_error_m < 0.004 and (mode == "point" or orientation_error_rad < 0.035):
            break

        error = position_error if mode == "point" else np.concatenate(
            [position_error, orientation_error * orientation_weight])
        J = np.zeros((dimension, len(active_joint_indices)))
        for active_index, joint in enumerate(active_joint_indices):
            perturbed = list(q)
            perturbed[joint] += eps
            next_position, next_rotation = arm_forward_kinematics(side, perturbed)
            J[0:3, active_index] = (next_position - position) / eps
            if mode != "point":
                if mode == "axis":
                    delta_rotation = _rotation_x_axis(next_rotation) - _rotation_x_axis(rotation)
                else:
                    delta_rotation = _rotation_log(next_rotation @ rotation.T)
                J[3:6, active_index] = (delta_rotation / eps) * orientation_weight

        A = J.T @ J + (damping * damping) * np.eye(len(active_joint_indices))
        try:
            dq = np.linalg.solve(A, J.T @ error)
        except np.linalg.LinAlgError:
            break

        max_step = float(np.max(np.abs(dq))) if len(dq) else 0.0
        scale = 0.18 / max_step if max_step > 0.18 else 1.0
        for active_index, joint in enumerate(active_joint_indices):
            q[joint] = _clamp_joint(ids[joint], q[joint] + dq[active_index] * scale, joint_limits)

    position, rotation = arm_forward_kinematics(side, q)
    position_error_m, orientation_error_rad, score = _score_solution(
        position, rotation, target_position, target_rotation, mode, orientation_weight)
    return {
        "q": q, "position": position, "rotation": rotation,
        "positionErrorM": position_error_m, "orientationErrorRad": orientation_error_rad, "score": score,
    }


def solve_arm_ik(side, target_position, target_rpy=(0, 0, 0), mode="point",
                  controlled_joint_ids=None, joint_limits=None, orientation_weight=0.35,
                  position_tolerance_m=0.02, orientation_tolerance_rad=0.15,
                  max_iterations=140, damping=0.055, align_wrist_roll=False):
    """Y HỆT armIk.js's solveArmIk — initialRobotAngles luôn None (script
    kịch bản's box_grip_ik KHÔNG truyền initialRobotAngles, xem
    useScriptRunner.js's runArmJoints), nên bỏ hẳn continuityWeight/seed=
    initial (initial luôn toàn 0). (2026-08-21) align_wrist_roll thêm lại —
    solveBoxGripIk's nhánh open giờ gọi True (bật lại canh lòng bàn tay nằm
    ngang theo yêu cầu, xem wrist_roll_to_align_z())."""
    ids = ARM_IK_JOINTS[side]
    controlled_indices = ([ids.index(j) for j in controlled_joint_ids if j in ids]
                           if controlled_joint_ids else list(range(len(ids))))
    if not controlled_indices:
        raise ValueError(f"Không có controlledJointIds hợp lệ cho tay {side}")
    active_indices = [i for i in controlled_indices
                       if (_resolved_joint_limit(ids[i], joint_limits)[1]
                           - _resolved_joint_limit(ids[i], joint_limits)[0]) > 1e-9]
    active_set = set(active_indices)
    sign = 1.0 if side == "left" else -1.0
    initial = [0.0] * 7
    raw_seeds = [
        initial,
        [0, 0, 0, 0.7, 0, 0, 0],
        [-0.55, sign * 0.25, 0, 1.0, 0, 0, 0],
        [0.35, sign * 0.45, -sign * 0.35, 1.25, 0, 0.2, 0],
        [-1.2, sign * 0.3, 0, 1.3, 0, 0, 0],
        [-1.5, sign * 0.35, 0, 1.5, 0, 0, 0],
    ]
    seeds = [[v if i in active_set else initial[i] for i, v in enumerate(seed)] for seed in raw_seeds]
    target_rotation = rotation_from_rpy(target_rpy)

    best = None
    for seed in seeds:
        result = _solve_from_seed(side, seed, active_indices, joint_limits, target_position, target_rotation,
                                   mode, orientation_weight, max_iterations, damping)
        if best is None or result["score"] < best["score"]:
            best = result

    if mode != "point" and best["positionErrorM"] > position_tolerance_m:
        best_position = None
        for seed in seeds:
            point_result = _solve_from_seed(side, seed, active_indices, joint_limits, target_position,
                                             target_rotation, "point", orientation_weight, max_iterations, damping)
            position_error_m, orientation_error_rad, score = _score_solution(
                point_result["position"], point_result["rotation"], target_position, target_rotation,
                mode, orientation_weight)
            rescored = {**point_result, "positionErrorM": position_error_m,
                        "orientationErrorRad": orientation_error_rad, "score": score}
            if best_position is None or rescored["positionErrorM"] < best_position["positionErrorM"]:
                best_position = rescored
            if rescored["positionErrorM"] < 0.004:
                break
        if best_position is not None and best_position["positionErrorM"] <= position_tolerance_m:
            refinement = _solve_from_seed(side, best_position["q"], active_indices, joint_limits, target_position,
                                           target_rotation, mode, min(orientation_weight, 0.015),
                                           max_iterations, damping)
            position_error_m, orientation_error_rad, score = _score_solution(
                refinement["position"], refinement["rotation"], target_position, target_rotation,
                mode, orientation_weight)
            if position_error_m <= position_tolerance_m and orientation_error_rad < best_position["orientationErrorRad"]:
                best_position = {**refinement, "positionErrorM": position_error_m,
                                  "orientationErrorRad": orientation_error_rad, "score": score}
        if best_position is not None and (best_position["positionErrorM"] <= position_tolerance_m
                                           or best_position["positionErrorM"] < best["positionErrorM"]):
            best = best_position

    q = list(best["q"])
    # canAlignZ — NGUYÊN VĂN armIk.js's solveArmIk: chỉ canh lại wrist roll
    # (q[4]) khi joint đó THẬT SỰ nằm trong controlled_joint_ids VÀ wrist
    # pitch/yaw (q[5]/q[6]) đang ~0 (nếu khác 0 thì hướng bàn tay đã bị xoay
    # theo hướng khác, canh riêng trục Z sẽ sai).
    can_align_z = (align_wrist_roll and 4 in controlled_indices
                   and abs(q[5]) < 1e-6 and abs(q[6]) < 1e-6)
    wrist_z_error_rad = None
    if can_align_z:
        q[4], wrist_z_error_rad = wrist_roll_to_align_z(side, q)
    position, rotation = arm_forward_kinematics(side, q)
    position_error_m, orientation_error_rad, score = _score_solution(
        position, rotation, target_position, target_rotation, mode, orientation_weight)
    success = position_error_m <= position_tolerance_m and (
        mode == "point" or orientation_error_rad <= orientation_tolerance_rad)
    return {
        "q": q, "positionErrorM": position_error_m, "orientationErrorRad": orientation_error_rad,
        "wristZErrorRad": wrist_z_error_rad,
        "success": success, "side": side, "jointIds": ids,
        "controlledJointIds": [ids[i] for i in controlled_indices],
        "controlledJointIndices": controlled_indices,
    }


def solve_box_grip_ik(box_position, box_rpy, box_size) -> dict:
    """solveBoxGripIk({..., armMode:"open"}) — CHỈ nhánh open, xem docstring
    module."""
    grip_targets = box_grip_targets(box_position, box_rpy, box_size, grip_clearance=OPEN_GRIP_CLEARANCE_M)
    joint_limits = _joint_limits_for_open_mode(box_size[1])
    solutions = {}
    for side in ("left", "right"):
        solutions[side] = solve_arm_ik(
            side,
            target_position=grip_targets[side]["position"],
            target_rpy=grip_targets[side]["rpy"],
            mode="axis",
            controlled_joint_ids=CONTROLLED_JOINTS[side],
            joint_limits=joint_limits,
            orientation_weight=0.05,
            position_tolerance_m=IK_POSITION_TOLERANCE_M,
            orientation_tolerance_rad=IK_ORIENTATION_TOLERANCE_RAD,
            align_wrist_roll=True,
        )
    return {"gripTargets": grip_targets, "solutions": solutions}


# ---------------------------------------------------------------------------
# API chính — script_runner.py gọi đúng một hàm này
# ---------------------------------------------------------------------------

def _play_alert(key: str) -> None:
    # Lazy import + nuốt lỗi, giống hệt quy ước path_planner.py's _play_alert()
    # — tránh vòng phụ thuộc và không để một sự cố phát âm thanh làm hỏng cả
    # phép giải IK.
    try:
        from drivers import audio_events
        audio_events.emit(key)
    except Exception as e:
        print(f"[box_grip_ik] _play_alert({key!r}) lỗi: {e}")


def solve() -> dict:
    """Đọc FoundationPose + IMU + kích thước thùng hiện tại, giải IK 2 tay
    (chế độ "open"), trả {"ok": True, "targets": {joint_id: q}} sẵn để
    truyền thẳng vào joint_control.goto_targets(). Không bao giờ raise."""
    try:
        box_position, box_rpy, error = _resolve_box_pose()
        if error:
            return {"ok": False, "error": error}
        # The paper target and installed box are upright cuboids. FoundationPose
        # can return the geometrically equivalent upside-down mesh pose.
        box_rpy = _upright_cuboid_rpy(box_rpy)
        # Câu chêm TRƯỚC khi giải (không phải sau) — CHỈ khi đã có pose thật
        # (không kêu nếu chưa detect được thùng, coi như chưa bắt đầu giải gì
        # cả). Robot đứng im trong lúc solve_box_grip_ik() chạy, cùng lý do với
        # path_planner.plan_to()'s "planningRoute" (xem
        # audio_events.EVENT_SPECS["solvingArmIk"]).
        _play_alert("solvingArmIk")
        box_size = read_box_size_m()
        result = solve_box_grip_ik(box_position, box_rpy, box_size)
        rejected = []
        for side in ("left", "right"):
            solution = result["solutions"][side]
            if not solution["success"]:
                rejected.append(
                    f"{side}: palm position error {solution['positionErrorM']:.3f} m "
                    f"(limit {IK_POSITION_TOLERANCE_M:.3f}), axis error "
                    f"{math.degrees(solution['orientationErrorRad']):.1f} deg "
                    f"(limit {math.degrees(IK_ORIENTATION_TOLERANCE_RAD):.1f})"
                )
        if rejected:
            return {
                "ok": False,
                "error": "IK palm solution rejected: " + "; ".join(rejected),
                "solutions": result["solutions"],
            }
        targets: Dict[int, float] = {}
        for side in ("left", "right"):
            solution = result["solutions"][side]
            for i, joint_id in enumerate(solution["controlledJointIds"]):
                q_index = solution["controlledJointIndices"][i]
                targets[joint_id] = float(solution["q"][q_index])
        return {"ok": True, "targets": targets}
    except Exception as e:
        return {"ok": False, "error": f"lỗi giải IK theo thùng: {e}"}
