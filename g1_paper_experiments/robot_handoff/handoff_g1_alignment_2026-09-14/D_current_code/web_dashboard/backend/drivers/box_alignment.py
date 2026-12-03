"""
box_alignment.py — "Căn chỉnh robot lấy vật" (box alignment), chạy THẲNG
trong backend Python.

2026-08-26: PORT TOÀN BỘ thuật toán hình học từ ~/unitreeg1_ws/src/
g1_box_alignment (alignment_core.cpp) sang đây — corrected_base_object(),
rank_faces(), compute_geometry() vẫn giữ 1:1, test cross-check với vector
test gốc (tests/test_box_alignment.py).

2026-08-28: căn thùng dùng lại Nav2 vì xung WalkController quá ngắn
không vượt được gait deadband của G1. (BỎ 2026-08-29, xem dưới.)

2026-08-29: BỎ Nav2 goal — mỗi correction quá nhỏ (0.04-0.12m/0.16-0.25rad)
so với required_movement_radius (0.05m) của progress_checker Nav2, và
progress_checker chỉ đo dịch chuyển VỊ TRÍ nên coi mọi lần chỉnh góc thuần
(quay tại chỗ) là "không tiến triển" — Nav2 hủy goal trước khi robot kịp
vượt gait deadband, UI báo "Đang di chuyển…" (goal đã gửi) nhưng robot đứng
yên thật. Đổi sang gửi THẲNG vx/vy/omega qua drivers.locomotion.set_velocity(
_force=True), KHÔNG qua Nav2/costmap/collision_monitor. (BỎ, xem dưới.)

2026-08-29 (cùng ngày, sau khi thử sống): vx/vy/omega trực tiếp PHÂN KỲ —
sai số đo được TĂNG dần qua nhiều correction liên tiếp (0.28m→0.62m) thay vì
hội tụ, cuối cùng tự dừng an toàn vì "lateral_step_timeout". Theo yêu cầu
người vận hành, QUAY LẠI Nav2 NavigateToPose goal như trước — nhưng lần này
mỗi goal gửi trong frame "base_footprint" (tương đối theo thân robot tại
thời điểm Nav2 nhận goal, TF tự quy đổi sang "map"), tránh phải tự tính pose
world-frame bằng tay. Để không lặp lại lý do BỎ ở trên: dùng behavior tree
riêng align_box_no_recovery.xml (chọn alignment_goal_checker — 0.02m/0.03rad,
xem nav2.yaml — thay vì goal_checker mặc định 0.10m/0.12rad) và hạ tạm thời
progress_checker.required_movement_radius qua managed_motion.run_nav_goal()
trong lúc goal chạy — bất kỳ dịch chuyển/rung nhỏ nào cũng tính là "tiến
triển", không còn coi correction ngắn/xoay tại chỗ là đứng yên.

2026-08-29 (tiếp, theo phản hồi sống — "start" của 2 correction liên tiếp
lệch >10cm dù robot chỉ thật sự dịch vài cm): gửi goal ở frame "base_footprint"
thay vì "map" — tx/ty/yaw thân robot đi THẲNG cho Nav2/tf2 tự quy đổi sang
pose thực tại đúng lúc xử lý goal, không còn cộng offset vào một snapshot
robot_pose đọc trước (compose_map_pose ở dưới giờ chỉ còn phục vụ hiển thị
UI/motion log, không phải giá trị gửi Nav2) — tránh lệch khi SLAM tự sửa
map->odom giữa lúc goal trước đang chạy/timeout.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

# FoundationPose DDS lives in camera_process.py.  Keep the local name for the
# existing orchestration tests, but read through its bounded loopback client;
# a second DDS subscriber in this busy process was observed going stale for
# 1-23 s while camera_process still had a fresh pose.
from drivers import foundationpose_client as foundationpose_dds, nav2_dds

# ---------------------------------------------------------------------------
# Pure math — port 1:1 từ alignment_core.cpp (không có state ROS nào ở đây,
# test được độc lập, xem tests/test_box_alignment.py).
# ---------------------------------------------------------------------------

_OPTICAL_TO_ROBOT = np.array(
    [[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]], dtype=float,
)


def _rpy_matrix(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """Rz(yaw) @ Ry(pitch) @ Rx(roll) — khớp Eigen::AngleAxisd thứ tự trong
    alignment_core.cpp's rpy()."""
    cz, sz = math.cos(yaw), math.sin(yaw)
    cy, sy = math.cos(pitch), math.sin(pitch)
    cx, sx = math.cos(roll), math.sin(roll)
    rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    return rz @ ry @ rx


def _quat_xyzw_to_matrix(x: float, y: float, z: float, w: float) -> np.ndarray:
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-9:
        raise ValueError("quaternion norm is zero")
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def wrap_angle(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


def planar_delta(start: tuple, finish: tuple) -> dict:
    """start/finish: (x, y, yaw) world. Trả x_body/y_body/yaw/translation —
    y hệt alignment_core.cpp's planar_delta()."""
    sx, sy, syaw = start
    fx, fy, fyaw = finish
    dx_world = fx - sx
    dy_world = fy - sy
    c, s = math.cos(syaw), math.sin(syaw)
    return {
        "x_body": c * dx_world + s * dy_world,
        "y_body": -s * dx_world + c * dy_world,
        "yaw": wrap_angle(fyaw - syaw),
        "translation": math.hypot(dx_world, dy_world),
    }


def compose_map_pose(robot_pose: tuple, offset_x_body: float, offset_y_body: float,
                     offset_yaw: float) -> tuple:
    """Ghép correction hệ thân robot vào pose map-frame hiện tại."""
    x, y, yaw = robot_pose
    c, s = math.cos(yaw), math.sin(yaw)
    return (
        x + c * offset_x_body - s * offset_y_body,
        y + s * offset_x_body + c * offset_y_body,
        wrap_angle(yaw + offset_yaw),
    )


@dataclass
class GeometryConfig:
    base_t_camera: tuple = (0.0536635, 0.01753, 1.26073)
    camera_roll: float = 0.0
    camera_pitch: float = 0.8307767239493009
    camera_yaw: float = 0.0
    object_z_correction: float = 1.5707963267948966
    target_center_distance: float = 0.30
    minimum_center_distance: float = 0.30
    minimum_face_score: float = 0.50
    face_ambiguity_margin: float = 0.05
    maximum_side_vertical_component: float = 0.65


def corrected_base_object(
    position_m: list, quaternion_xyzw: list, config: GeometryConfig,
) -> np.ndarray:
    """base_t_camera * camera_t_object * correction, dạng ma trận 4x4 thuần
    nhất — khớp Eigen::Isometry3d composition trong alignment_core.cpp."""
    t_base_camera = np.eye(4)
    t_base_camera[:3, :3] = _rpy_matrix(
        config.camera_roll, config.camera_pitch, config.camera_yaw,
    ) @ _OPTICAL_TO_ROBOT
    t_base_camera[:3, 3] = config.base_t_camera

    t_camera_object = np.eye(4)
    t_camera_object[:3, :3] = _quat_xyzw_to_matrix(*quaternion_xyzw)
    t_camera_object[:3, 3] = position_m

    t_correction = np.eye(4)
    t_correction[:3, :3] = _rpy_matrix(0.0, 0.0, config.object_z_correction)

    return t_base_camera @ t_camera_object @ t_correction


_FACE_DEFINITIONS = (
    ("+X", np.array([1.0, 0.0, 0.0])),
    ("-X", np.array([-1.0, 0.0, 0.0])),
    ("+Y", np.array([0.0, 1.0, 0.0])),
    ("-Y", np.array([0.0, -1.0, 0.0])),
)


def rank_faces(transform: np.ndarray) -> list:
    """transform: ma trận 4x4. Trả list dict {name, object_normal,
    base_normal, score} SẮP XẾP GIẢM theo score — khớp
    alignment_core.cpp's rank_faces()."""
    object_xy = transform[:2, 3]
    norm = np.linalg.norm(object_xy)
    if norm < 1e-6:
        raise ValueError("object is at robot center")
    object_to_robot = -object_xy / norm
    rotation = transform[:3, :3]
    result = []
    for name, object_normal in _FACE_DEFINITIONS:
        base_normal = rotation @ object_normal
        horizontal = base_normal[:2]
        h_norm = np.linalg.norm(horizontal)
        score = float(np.dot(horizontal / h_norm, object_to_robot)) if h_norm > 1e-6 else -1.0
        result.append({"name": name, "object_normal": object_normal,
                       "base_normal": base_normal, "score": score})
    result.sort(key=lambda f: f["score"], reverse=True)
    return result


def compute_geometry(transform: np.ndarray, config: GeometryConfig,
                     locked_face: Optional[str] = None) -> dict:
    """Khớp alignment_core.cpp's compute_geometry(). Raise ValueError khi
    hình học không hợp lệ (mất mặt/mơ hồ/quá nghiêng) — CÙNG cách C++ throw
    std::runtime_error, gọi nơi bắt try/except."""
    if config.target_center_distance < config.minimum_center_distance:
        raise ValueError("target center distance is below hard minimum")
    ranked = rank_faces(transform)
    if locked_face is not None:
        selected = next((f for f in ranked if f["name"] == locked_face), None)
        if selected is None:
            raise ValueError("locked face is invalid")
    else:
        if ranked[0]["score"] < config.minimum_face_score:
            raise ValueError("no face points toward robot")
        if ranked[0]["score"] - ranked[1]["score"] < config.face_ambiguity_margin:
            raise ValueError("box face selection is ambiguous")
        selected = ranked[0]
    if abs(selected["base_normal"][2]) > config.maximum_side_vertical_component:
        raise ValueError("selected side face is too vertical in floor projection")

    normal_xy = selected["base_normal"][:2]
    normal = normal_xy / np.linalg.norm(normal_xy)
    object_xy = transform[:2, 3]
    object_distance = float(np.linalg.norm(object_xy))
    distance_error = object_distance - config.target_center_distance
    target_translation = object_xy + normal * config.target_center_distance
    tangent = np.array([-normal[1], normal[0]])
    lateral_error = float(np.dot(object_xy, tangent))
    # Dịch ĐIỂM TÂM mục tiêu sang một bên thân robot, không phải chỉ rút
    # ngắn một bước. Đồng thời dịch lateral_error để điều kiện ALIGNED cũng
    # dùng chính điểm 0 mới này; nếu chỉ sửa target_translation thì monitor
    # sẽ dừng theo tâm cũ trước khi robot tới offset mong muốn.
    target_translation[1] -= _TARGET_CENTER_RIGHT_OFFSET_M
    lateral_error += _TARGET_CENTER_RIGHT_OFFSET_M
    yaw_error = wrap_angle(math.atan2(-normal[1], -normal[0]))
    return {
        "face": selected["name"],
        "object_distance": object_distance,
        "distance_error": distance_error,
        "target_translation": target_translation,
        "lateral_error": lateral_error,
        "yaw_error": yaw_error,
    }


# ---------------------------------------------------------------------------
# Tham số hình học — COPY NGUYÊN từ alignment.yaml (2026-08-25 tuning, xem
# docstring module). Không expose qua env/API — feature này chỉ có MỘT nơi
# gọi (script_runner.py's alignBox block), không cần cấu hình runtime như
# livox processing/FoundationPose toggle.
# ---------------------------------------------------------------------------
_GEOMETRY_CONFIG = GeometryConfig()

_CONTROL_RATE_HZ = 20.0
_CONTROL_DT_S = 1.0 / _CONTROL_RATE_HZ
# Sau một quãng strafe, chỉ tin tâm thùng khi 5 pose liên tiếp cùng ổn định.
# Ngưỡng nhảy chặt để ảnh còn rung/lắc không được dùng quyết định đảo hướng.
_REQUIRED_VALID_SAMPLES = 5
_MAX_TRANSLATION_JUMP_M = 0.04
_MAX_ROTATION_JUMP_RAD = math.radians(7.0)
_DISTANCE_TOLERANCE_M = 0.03
_FAR_DISTANCE_FOR_FORWARD_PRIORITY_M = 0.05
_VERY_FAR_DISTANCE_FOR_FORWARD_PRIORITY_M = 0.15
# 4 cm vẫn đủ chặt để căn giữa nhưng không bám theo từng dao động nhỏ của
# FoundationPose quanh tâm.
_LATERAL_TOLERANCE_M = 0.04
# Nếu vật lệch ngang quá xa, tiến thẳng làm nó trôi khỏi FOV trước khi vòng
# điều khiển tới pha căn ngang. Ưu tiên strafe ở vùng này để giữ tracking.
_URGENT_LATERAL_ERROR_M = 0.20
_YAW_TOLERANCE_RAD = math.radians(5.0)
_SETTLE_TIME_S = 3.0
# 2026-08-29: đã thử 3cm/5cm trái rồi 5cm/7cm phải, đều theo phản hồi sống —
# tắt hẳn hiệu chỉnh (0), quay lại đúng tâm hình học đo được, không dịch nữa.
_TARGET_CENTER_RIGHT_OFFSET_M = 0.0

# Mỗi correction là một NavigateToPose goal tuyệt đối trong frame "map",
# được tính từ pose robot và delta hệ thân. File BT riêng chọn
# alignment_goal_checker (tolerance chặt hơn goal_checker mặc định).
_ALIGN_BEHAVIOR_TREE = (
    "/home/unitree/unitreeg1_ws/install/g1_nav_bringup/share/g1_nav_bringup/"
    "behavior_trees/align_box_no_recovery.xml"
)
# Trần thời gian cho MỘT goal căn thùng (đủ rộng cho quãng ngắn +
# planner/controller overhead, nhưng vẫn bị chặn — không chờ vô hạn nếu Nav2
# treo).
_ALIGN_NAV_GOAL_TIMEOUT_S = 20.0
# Hạ tạm progress_checker.required_movement_radius (mặc định 0.05m, xem
# nav2.yaml) trong lúc goal căn thùng chạy — progress_checker chỉ đo dịch
# chuyển VỊ TRÍ, coi mọi lần chỉnh góc thuần (quay tại chỗ, tx=ty=0) là
# "không tiến triển" ở ngưỡng mặc định (đây là lý do BỎ Nav2 goal lần trước,
# xem module docstring). 5mm đủ nhỏ để bất kỳ dịch chuyển/rung nào trong lúc
# đứng cũng tính là tiến triển, nhưng vẫn còn ý nghĩa nếu robot THẬT SỰ kẹt
# hoàn toàn suốt movement_time_allowance (15s).
_ALIGN_PROGRESS_CHECKER_RADIUS_M = 0.005
# Mỗi correction ngang là một bước hữu hạn theo mét trong body frame; floor
# goal trái/phải chỉ dùng để bảo đảm gait bắt đầu bước, không được biến
# thành một chuỗi strafe dài không đo lại pose. Do bias cơ khí trôi/nghiêng
# phải, bước trái lớn hơn; bước phải ngắn để tránh cộng thêm lệch đó.
# Robot có bias cơ khí sang phải nên bước trái lớn, bước phải rất ngắn để
# không khuếch đại lệch phải. Dấu ở đây vẫn là body-frame chuẩn (+Y=trái);
# compose_map_pose() đổi nó sang goal map tuyệt đối giống tính năng chọn điểm.
_LEFT_LATERAL_GAIN = 2.5
_LEFT_LATERAL_STEP_M = 0.50
_RIGHT_LATERAL_STEP_M = 0.02
_MAX_FORWARD_NAV_STEP_M = 0.10
# Robot trôi cơ khí sang phải khi tiến: dịch goal tiến sang trái theo tỷ lệ
# quãng tiến, tối đa 5 cm cho một correction 10 cm.
_FORWARD_LEFT_BIAS_RATIO = 0.50
_FORWARD_LEFT_BIAS_MAX_M = 0.05
_MAX_YAW_NAV_STEP_RAD = 0.25
# Khi thân đã chéo đáng kể với mặt thùng, tiến tiếp làm tx rất nhỏ/khó hiểu
# dù radial distance_error vẫn lớn. Chỉ ưu tiên tiến xa khi góc còn trong
# vùng này; ngoài vùng đó sửa yaw trước.
_MAX_YAW_FOR_FORWARD_PRIORITY_RAD = math.radians(8.0)
# Sau MỌI correction: đã dừng, chờ thân/gait hết lắc rồi FoundationPose phải
# gom lại quorum mới. Không phát correction kế tiếp trực tiếp từ mẫu còn rung.
_POST_GOAL_REMEASURE_DELAY_S = 3.0
# Không đảo trái/phải từ một lần đo sau bước. Mỗi confirmation ở đây đã là
# một cụm _REQUIRED_VALID_SAMPLES message FoundationPose độc lập.
# Đổi hướng ngang cần 6 cụm đo độc lập (mỗi cụm đã có quorum FoundationPose),
# tránh thân còn lắc/bật phải sau bước trái làm robot đảo phải quá sớm.
_LATERAL_REVERSAL_CONFIRMATIONS = 6

# Mỗi vòng gửi một goal Nav2, dừng rồi đo lại pose.
_MAX_ALIGNMENT_GOALS = 20
# Ngưỡng tiến triển GỘP (distance_error + lateral_error + yaw_error, m+m+rad
# cộng thô — chỉ để phát hiện "correction vừa gửi không cải thiện gì đáng kể"
# qua NHIỀU lần thử liên tiếp, không phải một phép đo vật lý chính xác).
_MINIMUM_PROGRESS = 0.005
_MAX_NONPROGRESS_ATTEMPTS = 6
_MAX_CONSECUTIVE_NAV_GOAL_FAILURES = 3
_FEEDBACK_INTERVAL_S = 0.20

_MOTION_LOG_PATH = "/tmp/box_alignment_motion.log"
_motion_log_lock = threading.Lock()


def _record_motion_log(message: str) -> None:
    """Ghi log correction ra stdout và file để xem lại sau lần chạy thật."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    print(f"[align-motion] {line}", flush=True)
    try:
        with _motion_log_lock, open(_MOTION_LOG_PATH, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError as error:
        print(f"[align-motion] không ghi được {_MOTION_LOG_PATH}: {error}", flush=True)
_GEOMETRY_ACQUIRE_TIMEOUT_S = 8.0
# Missing/stale pose used to wait forever in measure(): the geometry timeout
# below only starts once a *running* pose has invalid geometry.  Bound the
# no-pose case separately so a dead camera/IPC path returns a useful failure
# instead of leaving the script and robot parked in ACQUIRE indefinitely.
_POSE_ACQUIRE_TIMEOUT_S = 8.0
# Bbox chạm biên ngang nghĩa là một phần vật đã ra khỏi ảnh; translation/yaw
# 6D lúc đó có thể vẫn mang cờ tracking nhưng không đủ tin cậy để lái robot.
_YOLO_HORIZONTAL_EDGE_MARGIN_NORM = 0.005
# 2026-08-27 (theo phản hồi sống — UI chớp về "Measuring box position…/
# Searching for box…" giữa lúc đang canh, mất hết số liệu đang hiện):
# foundationpose_dds.get_pose()["running"] có thể False THOÁNG QUA (driver
# đó tự có STALE_S=2.0s riêng, nhưng một khung hình bị miss/YOLO trượt một
# nhịp vẫn có thể làm "running" nhấp nháy false-true rất nhanh — đã quan sát
# sống). measure() TRƯỚC ĐÂY xoá last_geometry NGAY lần đầu thấy running=
# False, khiến UI mất hết số liệu chỉ vì một nhịp mất dấu
# thoáng qua, dù geometry vẫn còn đúng. Chỉ thật sự xoá/báo "Searching" sau
# khi mất liên tục quá _POSE_LOST_GRACE_S — trong lúc chờ, giữ nguyên
# last_geometry/state cũ (không emit gì mới), UI tiếp tục hiện số liệu gần
# nhất thay vì chớp về trống.
# 2026-08-29 (theo phản hồi sống — UI vẫn nhấp nháy dù đã có grace 1.0s):
# robot đang DI CHUYỂN thật (căn thùng) — thùng dễ rời khung hình một chút
# hoặc mờ do rung camera trong lúc bước, khoảng mất dấu thực tế có thể dài
# hơn 1.0s. Nới lên 2.0s (khớp STALE_S của chính foundationpose_dds.py) —
# đủ để chịu qua một khoảng mất track liên tục khi robot đang xoay/dịch
# chuyển, mà không làm chậm việc phát hiện mất-dấu-thật-sự (thùng ra khỏi
# khung hình hẳn) quá nhiều.
_POSE_LOST_GRACE_S = 2.0


def _failure(code: str, message: str, **extra) -> dict:
    return {"ok": False, "error_code": code, "error": message, **extra}


class _PoseAcquireTimeout(RuntimeError):
    pass


def _pose_horizontal_bbox_clipped(pose: dict) -> bool:
    bbox = pose.get("yolo_bbox_norm")
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return False
    try:
        x_min, x_max = float(bbox[0]), float(bbox[2])
    except (TypeError, ValueError):
        return True
    return (
        x_min <= _YOLO_HORIZONTAL_EDGE_MARGIN_NORM
        or x_max >= 1.0 - _YOLO_HORIZONTAL_EDGE_MARGIN_NORM
    )


def _within_tolerance(geometry: dict, distance_tol: float = _DISTANCE_TOLERANCE_M,
                      lateral_tol: float = _LATERAL_TOLERANCE_M,
                      yaw_tol: float = _YAW_TOLERANCE_RAD) -> bool:
    """Một nguồn duy nhất cho điều kiện đã căn đúng.

    Cùng một điều kiện được dùng cho quyết định dừng và UI.

    Tolerance có thể truyền từ block (UI); mặc định về hằng số module.
    """
    return (
        abs(geometry["distance_error"]) <= distance_tol
        and abs(geometry["lateral_error"]) <= lateral_tol
        and abs(geometry["yaw_error"]) <= yaw_tol
    )


def _nav_lateral_goal(ty: float) -> float:
    """Quãng ngang một bước theo body frame chuẩn: +Y trái, -Y phải."""
    if ty > 0.0:
        # Bù bias cơ khí sang phải: goal trái dài hơn sai số đo, nhưng vẫn
        # chặn ở 50 cm để chạy vài nhịp chân cùng hướng rồi mới đo lại.
        return min(ty * _LEFT_LATERAL_GAIN, _LEFT_LATERAL_STEP_M)
    if ty < 0.0:
        return -min(abs(ty), _RIGHT_LATERAL_STEP_M)
    return ty


def _forward_left_bias(tx: float) -> float:
    """Bù +Y (trái) chỉ khi tiến tới; lùi không thêm lệch ngang."""
    if tx <= 0.0:
        return 0.0
    return min(tx * _FORWARD_LEFT_BIAS_RATIO, _FORWARD_LEFT_BIAS_MAX_M)




def _feedback_event(state: str, face: Optional[str], geometry: Optional[dict]) -> dict:
    """Tạo feedback UI."""
    return {
        "event": "feedback",
        "state": state,
        "face": face,
        "distance_error_m": round(geometry["distance_error"], 4) if geometry else None,
        "lateral_error_m": round(geometry["lateral_error"], 4) if geometry else None,
        "yaw_error_deg": round(math.degrees(geometry["yaw_error"]), 2) if geometry else None,
    }


def run_alignment(distance: float,
                  stop_event: Optional[threading.Event] = None,
                  event_callback: Optional[Callable[[dict], None]] = None,
                  distance_tolerance: float = _DISTANCE_TOLERANCE_M,
                  lateral_tolerance: float = _LATERAL_TOLERANCE_M,
                  yaw_tolerance: float = _YAW_TOLERANCE_RAD,
                  settle_time: float = _SETTLE_TIME_S,
                  nav_behavior_tree: Optional[str] = None,
                  nav_non_lateral_behavior_tree: Optional[str] = None) -> dict:
    """Chạy state machine ACQUIRE→goal Nav2→đo lại→ALIGNED, đồng bộ, gọi từ
    script_runner.py's worker thread riêng (xem docstring script_runner.py —
    mọi block đã chạy kiểu này).

    Mỗi correction chỉ sửa một trục — lateral dùng một NavigateToPose goal
    đủ dài cho nhiều nhịp chân cùng hướng trong frame map. Sau khi goal kết
    thúc, thân phải đứng yên và FoundationPose gom đủ cụm pose ổn định rồi
    mới được chọn correction hoặc xác nhận đảo hướng kế tiếp.

    Trả {"ok": True, ...} khi ALIGNED, {"ok": False, "error_code":...,
    "error":...} khi FAULT/CANCELED — cùng khuôn _failure() các block khác
    dùng.

    nav_behavior_tree/nav_non_lateral_behavior_tree giữ lại trong signature
    CHỈ để tương thích script cũ đã lưu tham số này — không còn dùng, mỗi
    goal căn thùng luôn dùng cùng một BT cố định (_ALIGN_BEHAVIOR_TREE).
    """
    if not (0.0 < distance <= 1.0) or distance < _GEOMETRY_CONFIG.minimum_center_distance:
        return _failure("invalid_distance",
                        f"khoảng cách mục tiêu không hợp lệ: {distance}")

    def stopped() -> bool:
        return stop_event is not None and stop_event.is_set()

    def emit(event: dict) -> None:
        if event_callback is None:
            return
        try:
            event_callback(event)
        except Exception:
            pass  # UI/status observers must never break motion cleanup.

    config = GeometryConfig(**{**_GEOMETRY_CONFIG.__dict__, "target_center_distance": distance})

    # Tolerance từ block (UI) — measure/settle và vòng lặp chính dùng
    # chung một nguồn.
    distance_tol = distance_tolerance
    lateral_tol = lateral_tolerance
    yaw_tol = yaw_tolerance
    settle_secs = settle_time

    valid_samples = 0
    last_pose_seq: Optional[int] = None
    last_sample_transform: Optional[np.ndarray] = None
    pose_lost_since: Optional[float] = None
    pose_wait_started: Optional[float] = None
    last_pose_source_error: Optional[str] = None
    locked_face: Optional[str] = None
    last_state = None
    last_feedback_ts = 0.0
    last_geometry: Optional[dict] = None
    current_map_goal: Optional[tuple[float, float, float]] = None
    current_motion_log: Optional[str] = None
    settle_started: Optional[float] = None
    attempt_count = 0
    nonprogress_attempts = 0
    consecutive_nav_goal_failures = 0
    prior_attempt_error: Optional[float] = None
    lateral_direction = 0
    pending_reverse_direction = 0
    reverse_confirmations = 0
    invalid_geometry_started: Optional[float] = None
    last_geometry_error: Optional[ValueError] = None

    def feedback(state: str) -> None:
        nonlocal last_state, last_feedback_ts
        now = time.monotonic()
        if state != last_state or (now - last_feedback_ts) >= _FEEDBACK_INTERVAL_S:
            feedback_face = locked_face
            if feedback_face is None and last_geometry is not None:
                feedback_face = last_geometry.get("face")
            event = _feedback_event(state, feedback_face, last_geometry)
            if current_map_goal is not None:
                event.update({
                    "goal_x": round(current_map_goal[0], 4),
                    "goal_y": round(current_map_goal[1], 4),
                    "goal_yaw_deg": round(math.degrees(current_map_goal[2]), 2),
                })
            if current_motion_log is not None:
                event["motion_log"] = current_motion_log
            emit(event)
            last_state = state
            last_feedback_ts = now

    def within_current_tolerance(geometry: dict) -> bool:
        # Không dùng hysteresis để báo hoàn thành: tâm thùng phải thật sự nằm
        # trong dung sai. Chống đảo trái/phải được xử lý riêng bằng nhiều cụm
        # đo ổn định ở nhánh lateral bên dưới.
        return _within_tolerance(geometry, distance_tol, lateral_tol, yaw_tol)

    def measure(interrupt_event: Optional[threading.Event] = None) -> Optional[dict]:
        """Chờ tới khi có đủ mẫu FoundationPose hợp lệ liên tiếp rồi trả
        geometry mới nhất. None nếu bị dừng giữa chừng."""
        nonlocal valid_samples, last_pose_seq, last_sample_transform
        nonlocal locked_face, last_geometry, pose_lost_since
        nonlocal pose_wait_started, last_pose_source_error
        nonlocal invalid_geometry_started, last_geometry_error
        while True:
            if stopped() or (interrupt_event is not None and interrupt_event.is_set()):
                return None
            pose = foundationpose_dds.get_pose()
            if not pose.get("running"):
                now = time.monotonic()
                if pose_wait_started is None:
                    pose_wait_started = now
                source_error = pose.get("source_error")
                if source_error:
                    last_pose_source_error = str(source_error)
                if pose_lost_since is None:
                    pose_lost_since = now
                if now - pose_lost_since < _POSE_LOST_GRACE_S:
                    # Thoáng qua — giữ nguyên last_geometry cũ, không
                    # emit gì mới (UI tiếp tục hiện số liệu gần nhất thay vì
                    # chớp về "Searching for box…").
                    pass
                else:
                    valid_samples = 0
                    last_pose_seq = None
                    last_sample_transform = None
                    last_geometry = None
                    invalid_geometry_started = None
                    last_geometry_error = None
                    feedback("ACQUIRE")
                if now - pose_wait_started >= _POSE_ACQUIRE_TIMEOUT_S:
                    detail = last_pose_source_error or (
                        "không nhận được pose FoundationPose mới trong "
                        f"{_POSE_ACQUIRE_TIMEOUT_S:.0f} giây"
                    )
                    raise _PoseAcquireTimeout(detail)
            else:
                pose_lost_since = None
                pose_wait_started = None
                last_pose_source_error = None
                pose_seq = pose.get("pose_seq")
                preview_geometry = None
                preview_error = None
                if pose_seq is not None and pose_seq != last_pose_seq:
                    transform = corrected_base_object(
                        pose["position_m"], pose["quaternion_xyzw"], config)
                    jumped = False
                    if last_sample_transform is not None:
                        translation_jump = float(np.linalg.norm(
                            transform[:3, 3] - last_sample_transform[:3, 3]))
                        relative_rotation = last_sample_transform[:3, :3].T @ transform[:3, :3]
                        rotation_jump = math.acos(float(np.clip(
                            (np.trace(relative_rotation) - 1.0) / 2.0, -1.0, 1.0)))
                        jumped = (translation_jump > _MAX_TRANSLATION_JUMP_M
                                  or rotation_jump > _MAX_ROTATION_JUMP_RAD)
                    last_pose_seq = int(pose_seq)
                    last_sample_transform = transform
                    valid_samples = 1 if jumped else valid_samples + 1
                    # Feedback UI dùng ngay pose hợp lệ mới nhất. Quorum
                    # mẫu bên dưới vẫn giữ nguyên cho quyết định gửi/dừng
                    # chuyển động, nên tăng độ phản hồi không làm robot chạy
                    # theo một frame nhiễu.
                    try:
                        preview_geometry = compute_geometry(
                            transform, config, locked_face)
                        # Chạm mép ngang không được làm cả nhiệm vụ fault:
                        # đây chính là lúc cần ưu tiên correction ngang để
                        # kéo vật trở lại giữa ảnh. Controller bên dưới dùng
                        # cờ này để cấm tiến/quay cho tới khi hết clip.
                        preview_geometry["horizontal_bbox_clipped"] = (
                            _pose_horizontal_bbox_clipped(pose))
                    except ValueError as error:
                        preview_error = error
                        preview_geometry = None
                    if preview_geometry is not None:
                        invalid_geometry_started = None
                        last_geometry_error = None
                        last_geometry = preview_geometry
                        feedback("ACQUIRE")
                if valid_samples >= _REQUIRED_VALID_SAMPLES:
                    geometry = preview_geometry
                    if geometry is None:
                        now = time.monotonic()
                        if invalid_geometry_started is None:
                            invalid_geometry_started = now
                        if preview_error is not None:
                            last_geometry_error = preview_error
                        valid_samples = 0
                        feedback("ACQUIRE_GEOMETRY")
                        if now - invalid_geometry_started >= _GEOMETRY_ACQUIRE_TIMEOUT_S:
                            raise last_geometry_error or ValueError(
                                "box geometry remained invalid")
                        continue
                    if locked_face is None:
                        locked_face = geometry["face"]
                    last_geometry = geometry
                    valid_samples = 0
                    return geometry
                feedback("ACQUIRE")
            if stop_event is not None:
                stop_event.wait(_CONTROL_DT_S)
            else:
                time.sleep(_CONTROL_DT_S)

    def settle_sample(interrupt_event: Optional[threading.Event] = None) -> Optional[dict]:
        """Đợi đúng một mẫu FoundationPose mới trong state SETTLE.

        Quyết định gửi goal vẫn phải qua quorum của measure(); fast-path này
        chỉ xác nhận robot đang đứng yên và tiếp tục nằm trong ngưỡng.
        Mẫu nhảy hoặc mất track trả None để caller quay lại gom đủ quorum.
        """
        nonlocal last_pose_seq, last_sample_transform, last_geometry
        while True:
            if stopped() or (interrupt_event is not None and interrupt_event.is_set()):
                return None
            pose = foundationpose_dds.get_pose()
            if not pose.get("running"):
                return None
            pose_seq = pose.get("pose_seq")
            if pose_seq is not None and pose_seq != last_pose_seq:
                transform = corrected_base_object(
                    pose["position_m"], pose["quaternion_xyzw"], config)
                jumped = False
                if last_sample_transform is not None:
                    translation_jump = float(np.linalg.norm(
                        transform[:3, 3] - last_sample_transform[:3, 3]))
                    relative_rotation = last_sample_transform[:3, :3].T @ transform[:3, :3]
                    rotation_jump = math.acos(float(np.clip(
                        (np.trace(relative_rotation) - 1.0) / 2.0, -1.0, 1.0)))
                    jumped = (translation_jump > _MAX_TRANSLATION_JUMP_M
                              or rotation_jump > _MAX_ROTATION_JUMP_RAD)
                last_pose_seq = int(pose_seq)
                last_sample_transform = transform
                if jumped:
                    return None
                try:
                    geometry = compute_geometry(transform, config, locked_face)
                except ValueError:
                    return None
                geometry["horizontal_bbox_clipped"] = (
                    _pose_horizontal_bbox_clipped(pose))
                last_geometry = geometry
                return geometry
            if stop_event is not None:
                stop_event.wait(_CONTROL_DT_S)
            else:
                time.sleep(_CONTROL_DT_S)

    try:
        while True:
            if settle_started is not None:
                geometry = settle_sample()
                if geometry is None:
                    if stopped():
                        return _failure("stopped", "đã dừng kịch bản")
                    # Mất track/mẫu nhảy ngay lúc đang settle — không tin một
                    # mẫu đơn lẻ bất thường ngay trước ngưỡng ALIGNED, quay
                    # lại đo đủ quorum như bình thường.
                    settle_started = None
                    geometry = measure()
            else:
                geometry = measure()
            if geometry is None:
                return _failure("stopped", "đã dừng kịch bản")

            within = within_current_tolerance(geometry)
            if within:
                now = time.monotonic()
                if settle_started is None:
                    settle_started = now
                    feedback("SETTLE")
                if now - settle_started >= settle_secs:
                    feedback("ALIGNED")
                    return {
                        "ok": True, "final_state": "ALIGNED",
                        "message": "alignment converged",
                        "final_distance_error_m": geometry["distance_error"],
                        "final_lateral_error_m": geometry["lateral_error"],
                        "final_yaw_error_deg": math.degrees(geometry["yaw_error"]),
                    }
                if stop_event is not None:
                    stop_event.wait(_CONTROL_DT_S)
                else:
                    time.sleep(_CONTROL_DT_S)
                continue
            settle_started = None

            current_error = (abs(geometry["distance_error"]) + abs(geometry["lateral_error"])
                             + abs(geometry["yaw_error"]))
            if prior_attempt_error is not None:
                if prior_attempt_error - current_error >= _MINIMUM_PROGRESS:
                    nonprogress_attempts = 0
                else:
                    nonprogress_attempts += 1
                    if nonprogress_attempts >= _MAX_NONPROGRESS_ATTEMPTS:
                        return _failure(
                            "alignment_failed",
                            "robot không có tiến triển sau nhiều goal căn thùng",
                            final_state="FAULT",
                        )
                # Chỉ đánh giá tiến triển một lần sau mỗi goal. Các vòng chỉ
                # đo lại để xác nhận đảo hướng không được tính thành một lần
                # "không tiến triển" mới.
                prior_attempt_error = None

            tx, ty = geometry["target_translation"]
            urgent_lateral = (
                (
                    geometry.get("horizontal_bbox_clipped", False)
                    or abs(geometry["lateral_error"]) > _URGENT_LATERAL_ERROR_M
                )
                and abs(ty) > lateral_tol
            )
            lateral_active = (
                urgent_lateral
                or (
                    abs(geometry["lateral_error"]) > lateral_tol
                    and abs(ty) > 1e-6
                )
            )
            yaw_priority = (
                not lateral_active
                and abs(geometry["yaw_error"]) > yaw_tol
            )
            forward_priority = (
                not lateral_active
                and not yaw_priority
                and geometry["distance_error"] > _FAR_DISTANCE_FOR_FORWARD_PRIORITY_M
                and abs(tx) > distance_tol
                and (
                    geometry["distance_error"]
                    > _VERY_FAR_DISTANCE_FOR_FORWARD_PRIORITY_M
                    or abs(geometry["yaw_error"])
                    <= _MAX_YAW_FOR_FORWARD_PRIORITY_RAD
                )
            )
            # Thứ tự correction bắt buộc: ngang → góc → khoảng cách. Không
            # được lủi tới khi tâm thùng còn lệch trái/phải ngoài dung sai.
            if lateral_active:
                goal_axis = "lateral"
                desired_direction = 1 if ty > 0.0 else -1
                if lateral_direction == 0:
                    lateral_direction = desired_direction
                elif desired_direction != lateral_direction:
                    if pending_reverse_direction == desired_direction:
                        reverse_confirmations += 1
                    else:
                        pending_reverse_direction = desired_direction
                        reverse_confirmations = 1
                    if reverse_confirmations < _LATERAL_REVERSAL_CONFIRMATIONS:
                        feedback("VERIFY_LATERAL_REVERSAL")
                        continue
                    lateral_direction = desired_direction
                    pending_reverse_direction = 0
                    reverse_confirmations = 0
                else:
                    pending_reverse_direction = 0
                    reverse_confirmations = 0

                tx = 0.0
                ty = _nav_lateral_goal(ty)
                goal_yaw_error = 0.0
            elif yaw_priority:
                goal_axis = "yaw"
                correction = min(
                    abs(geometry["yaw_error"]),
                    _MAX_YAW_NAV_STEP_RAD,
                )
                tx, ty = 0.0, 0.0
                goal_yaw_error = math.copysign(correction, geometry["yaw_error"])
                pending_reverse_direction = 0
                reverse_confirmations = 0
            elif forward_priority:
                goal_axis = "distance"
                correction = min(abs(tx), _MAX_FORWARD_NAV_STEP_M)
                tx = math.copysign(correction, tx)
                ty = _forward_left_bias(tx)
                goal_yaw_error = 0.0
                pending_reverse_direction = 0
                reverse_confirmations = 0
            else:
                pending_reverse_direction = 0
                reverse_confirmations = 0
                if abs(geometry["distance_error"]) > distance_tol and abs(tx) > 1e-6:
                    goal_axis = "distance"
                    correction = min(abs(tx), _MAX_FORWARD_NAV_STEP_M)
                    tx = math.copysign(correction, tx)
                    ty = _forward_left_bias(tx)
                    goal_yaw_error = 0.0
                else:
                    goal_axis = "yaw"
                    correction = min(
                        abs(geometry["yaw_error"]),
                        _MAX_YAW_NAV_STEP_RAD,
                    )
                    tx, ty = 0.0, 0.0
                    goal_yaw_error = math.copysign(
                        correction, geometry["yaw_error"])

            attempt_count += 1
            if attempt_count > _MAX_ALIGNMENT_GOALS:
                return _failure("alignment_failed", "maximum alignment goal attempts reached",
                               final_state="FAULT")
            prior_attempt_error = current_error

            print(
                f"[align] correction #{attempt_count} axis={goal_axis} "
                f"body_delta=({tx:.3f}, {ty:.3f}, {goal_yaw_error:.4f}) "
                f"distance_error={geometry['distance_error']:.4f} "
                f"lateral_error={geometry['lateral_error']:.4f} "
                f"yaw_error={geometry['yaw_error']:.4f}",
                flush=True,
            )

            # Vẫn cần một pose "map" hợp lệ để xác nhận localization sống
            # (Nav2 cần map->odom để lập kế hoạch dù goal gửi ở frame nào).
            robot_pose = nav2_dds.get_robot_pose()
            if (robot_pose is None or robot_pose.get("stale")
                    or robot_pose.get("frame_id") != "map"):
                return _failure(
                    "localization_unavailable",
                    "pose Nav2 hệ map không sẵn sàng để tính bước căn thùng",
                    final_state="FAULT",
                )
            # 2026-08-29 (tiếp): "start" của MỖI correction phải ưu tiên độ
            # gần thùng THỰC TẾ, không phải một snapshot pose map đã đọc
            # trước khi gửi goal — quan sát sống: SLAM có thể tự sửa
            # map->odom (nhảy pose) GIỮA lúc goal trước đang chạy/timeout,
            # khiến "start" đọc được lệch >10cm so với vị trí robot thật, kéo
            # goal kế tiếp lệch theo dù offset thân robot (tx/ty) tính từ
            # hình học đo được vẫn đúng. Gửi thẳng offset thân robot trong
            # frame "base_footprint" (zero-stamp, xem nav_goal.py) để Nav2/
            # tf2 tự quy đổi sang pose THỰC tại đúng lúc goal được xử lý,
            # không phụ thuộc snapshot nào đọc trước đó. map_goal_* dưới đây
            # CHỈ còn dùng để hiển thị (UI Map2D/motion log ước lượng), không
            # còn là giá trị thật sự gửi cho Nav2.
            map_goal_x, map_goal_y, map_goal_yaw = compose_map_pose(
                (
                    float(robot_pose["x"]),
                    float(robot_pose["y"]),
                    float(robot_pose["yaw"]),
                ),
                tx,
                ty,
                goal_yaw_error,
            )
            current_map_goal = (map_goal_x, map_goal_y, map_goal_yaw)
            direction_label = (
                "trái" if goal_axis == "lateral" and ty > 0.0
                else "phải" if goal_axis == "lateral" and ty < 0.0
                else goal_axis
            )
            requested_translation = math.hypot(tx, ty)
            current_motion_log = (
                f"#{attempt_count} {direction_label}: start="
                f"({float(robot_pose['x']):.3f},{float(robot_pose['y']):.3f}) "
                f"goal=({map_goal_x:.3f},{map_goal_y:.3f}) "
                f"yêu_cầu={requested_translation:.3f}m timeout="
                f"{_ALIGN_NAV_GOAL_TIMEOUT_S:.0f}s"
            )
            _record_motion_log(current_motion_log)
            # Chỉ phát GOAL sau khi đã có tọa độ map tuyệt đối để Map2D vẽ
            # đúng điểm mà correction căn thùng sắp gửi cho Nav2.
            feedback(f"GOAL_{attempt_count}")
            # Không forward event_callback ở đây: sự kiện "feedback" của
            # NavigateToPose (distance_remaining/recoveries) khác khuôn với
            # sự kiện alignment UI đang dùng (state/lateral_error_m/...) —
            # forward thẳng sẽ ghi đè _align_progress bằng giá trị None.
            from drivers import managed_motion
            nav_result = managed_motion.run_nav_goal(
                tx, ty, goal_yaw_error, _ALIGN_NAV_GOAL_TIMEOUT_S,
                stop_event=stop_event,
                require_ready=True,
                progress_checker_radius=_ALIGN_PROGRESS_CHECKER_RADIUS_M,
                behavior_tree=_ALIGN_BEHAVIOR_TREE,
                frame="base_footprint",
            )
            move_failed = not nav_result.get("ok")

            end_pose = nav2_dds.get_robot_pose()
            if (end_pose is not None and not end_pose.get("stale")
                    and end_pose.get("frame_id") == "map"):
                start_x = float(robot_pose["x"])
                start_y = float(robot_pose["y"])
                start_yaw = float(robot_pose["yaw"])
                dx = float(end_pose["x"]) - start_x
                dy = float(end_pose["y"]) - start_y
                actual_forward = math.cos(start_yaw) * dx + math.sin(start_yaw) * dy
                actual_left = -math.sin(start_yaw) * dx + math.cos(start_yaw) * dy
                remaining = math.hypot(
                    map_goal_x - float(end_pose["x"]),
                    map_goal_y - float(end_pose["y"]),
                )
                current_motion_log = (
                    f"#{attempt_count} {direction_label}: kết_quả="
                    f"{'OK' if not move_failed else 'FAIL'} "
                    f"thực_tế_body=(tiến {actual_forward:+.3f}m, trái {actual_left:+.3f}m) "
                    f"còn_goal={remaining:.3f}m lỗi={nav_result.get('error') or '-'}"
                )
            else:
                current_motion_log = (
                    f"#{attempt_count} {direction_label}: kết_quả="
                    f"{'OK' if not move_failed else 'FAIL'} pose_cuối=không_sẵn_sàng "
                    f"lỗi={nav_result.get('error') or '-'}"
                )
            _record_motion_log(current_motion_log)

            print(
                f"[align] correction #{attempt_count} result: "
                f"ok={not move_failed} error={nav_result.get('error')}",
                flush=True,
            )
            if stopped():
                return _failure("stopped", "đã dừng kịch bản")
            if move_failed:
                consecutive_nav_goal_failures += 1
                if consecutive_nav_goal_failures >= _MAX_CONSECUTIVE_NAV_GOAL_FAILURES:
                    return _failure(
                        "alignment_failed",
                        nav_result.get("error") or "không gửi được goal Nav2",
                        final_state="FAULT",
                    )
                prior_attempt_error = None
                feedback("RETRY_NAV_GOAL")
            else:
                consecutive_nav_goal_failures = 0

            # Đã dừng: đứng yên cho gait/thân hết lắc, rồi bỏ toàn bộ quorum
            # cũ. Vòng kế tiếp bắt buộc gom đủ FoundationPose mới trước khi
            # quyết định đi tiếp hoặc đảo hướng.
            feedback("REMEASURE")
            if stop_event is not None:
                if stop_event.wait(_POST_GOAL_REMEASURE_DELAY_S):
                    return _failure("stopped", "đã dừng kịch bản")
            else:
                time.sleep(_POST_GOAL_REMEASURE_DELAY_S)
            valid_samples = 0
            last_sample_transform = None
            settle_started = None
    except _PoseAcquireTimeout as error:
        return _failure("pose_lost", str(error), final_state="FAULT")
    except Exception as error:  # noqa: BLE001 — mirror alignment_node.cpp's tick() catch-all
        return _failure("alignment_failed", str(error), final_state="FAULT")
