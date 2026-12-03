"""G1 arm action / joint layout constants.

Port nội bộ 1:1 từ arm_ctrl/constants.py (xem g1sdk/__init__.py) — mọi giá
trị/bảng/comment giữ nguyên, không viết lại.
"""

from typing import Dict, List, Tuple

# Robot LAN on this PC is eth1 (192.168.123.x). eth0 is often DOWN / no carrier.
DEFAULT_NETWORK = "eth1"

# ---------------------------------------------------------------------------
# G1 FSM state ids — shared by arm actions (which FSM they are legal in) and
# by walk (which FSM to drive the robot into). Defined here, above both users,
# so neither has to spell the numbers out.
# ---------------------------------------------------------------------------
FSM_ZERO_TORQUE = 0
FSM_DAMP = 1
FSM_SIT = 3
FSM_STAND = 4
FSM_WALK_READY = 500
FSM_WALK_VARIANT = 501
FSM_LIE_TO_STAND = 702
FSM_SQUAT_TO_STAND = 706
FSM_EXPERT = 801

FSM_LABELS: Dict[int, str] = {
    FSM_ZERO_TORQUE: "zero torque",
    FSM_DAMP: "damp",
    FSM_SIT: "sit",
    FSM_STAND: "stand",
    FSM_WALK_READY: "walk/ready",
    FSM_WALK_VARIANT: "walk variant",
    FSM_LIE_TO_STAND: "lie→stand",
    FSM_SQUAT_TO_STAND: "squat→stand",
    FSM_EXPERT: "expert",
}

# High-level built-in arm actions (G1ArmActionClient)
ACTION_MAP: Dict[str, int] = {
    "release arm": 99,
    "two-hand kiss": 11,
    "left kiss": 12,
    "right kiss": 13,
    "hands up": 15,
    "clap": 17,
    "high five": 18,
    "hug": 19,
    "heart": 20,
    "right heart": 21,
    "reject": 22,
    "right hand up": 23,
    "x-ray": 24,
    "face wave": 25,
    "high wave": 26,
    "shake hand": 27,
}

# Actions that usually need release arm afterwards
ACTIONS_NEED_RELEASE = {
    "shake hand",
    "high five",
    "hug",
    "heart",
    "right heart",
    "hands up",
    "x-ray",
    "right hand up",
    "reject",
}

# FSM where arm actions work (not stand-only FSM 4)
VALID_ARM_ACTION_FSM = {FSM_WALK_READY, FSM_WALK_VARIANT, FSM_EXPERT}

# FSM where the robot actually acts on a velocity command. Outside these,
# LocoClient.Move() is acknowledged with code 0 and the robot does not take a
# step — so a UI that reports "walk → vx=+0.05" on the strength of that code is
# lying. Kept separate from VALID_ARM_ACTION_FSM (currently the same ids) because
# they answer different questions and are free to diverge.
VALID_WALK_FSM = {FSM_WALK_READY, FSM_WALK_VARIANT, FSM_EXPERT}

ARM_ACTION_ERRORS: Dict[int, str] = {
    7400: "rt/arm_sdk occupied (stop teleop/debug)",
    7401: "Arm holding pose — run release first",
    7402: "Invalid action id",
    7404: "Invalid FSM — need 500/501/801 (walk/ready), not stand(4)",
}

# ---------------------------------------------------------------------------
# Low-level joint control (rt/arm_sdk stream) — NOT ExecuteAction RPC
# ---------------------------------------------------------------------------
TOPIC_ARM_SDK = "rt/arm_sdk"
TOPIC_LOWSTATE = "rt/lowstate"
# motor_cmd[29].q = weight: 1 enable arm_sdk, 0 release
ARM_SDK_WEIGHT_JOINT = 29

# Joint indices on LowState / arm_sdk (G1 29dof style)
JOINT_NAMES_LEFT: List[str] = [
    "LeftShoulderPitch",  # 15
    "LeftShoulderRoll",  # 16
    "LeftShoulderYaw",  # 17
    "LeftElbow",  # 18
    "LeftWristRoll",  # 19
    "LeftWristPitch",  # 20
    "LeftWristYaw",  # 21
]
JOINT_NAMES_RIGHT: List[str] = [
    "RightShoulderPitch",  # 22
    "RightShoulderRoll",  # 23
    "RightShoulderYaw",  # 24
    "RightElbow",  # 25
    "RightWristRoll",  # 26
    "RightWristPitch",  # 27
    "RightWristYaw",  # 28
]
LEFT_JOINT_IDS = list(range(15, 22))
RIGHT_JOINT_IDS = list(range(22, 29))
ARM_JOINT_IDS = LEFT_JOINT_IDS + RIGHT_JOINT_IDS  # 14 DOF
ARM_JOINT_NAMES = JOINT_NAMES_LEFT + JOINT_NAMES_RIGHT

# Waist — must be held when using rt/arm_sdk (official SDK streams waist with arms)
# 12 WAIST_YAW, 13 WAIST_ROLL, 14 WAIST_PITCH
WAIST_JOINT_IDS = [12, 13, 14]
WAIST_JOINT_NAMES = ["WAIST_YAW", "WAIST_ROLL", "WAIST_PITCH"]

# Short aliases for CLI (case-insensitive)
# L0..L6 / R0..R6 also accepted in parser
JOINT_ALIASES: Dict[str, int] = {}
for _i, (_name, _mid) in enumerate(zip(JOINT_NAMES_LEFT, LEFT_JOINT_IDS)):
    JOINT_ALIASES[_name.lower()] = _mid
    JOINT_ALIASES[f"l{_i}"] = _mid
    JOINT_ALIASES[f"left{_i}"] = _mid
for _i, (_name, _mid) in enumerate(zip(JOINT_NAMES_RIGHT, RIGHT_JOINT_IDS)):
    JOINT_ALIASES[_name.lower()] = _mid
    JOINT_ALIASES[f"r{_i}"] = _mid
    JOINT_ALIASES[f"right{_i}"] = _mid

# Common short names
JOINT_ALIASES.update(
    {
        "lsp": 15,
        "lsr": 16,
        "lsy": 17,
        "le": 18,
        "lelbow": 18,
        "lwr": 19,
        "lwp": 20,
        "lwy": 21,
        "rsp": 22,
        "rsr": 23,
        "rsy": 24,
        "re": 25,
        "relbow": 25,
        "rwr": 26,
        "rwp": 27,
        "rwy": 28,
    }
)

# ---------------------------------------------------------------------------
# Official Unitree G1 — Joint serial number and joint limit (rad)
# Source: Unitree "Joint Serial Number and Limits" (G1 EDU / developer docs)
# Copy 1:1 — do not invent alternate ranges.
# ---------------------------------------------------------------------------
G1_JOINT_SERIAL_NAMES: Dict[int, str] = {
    0: "L_LEG_HIP_PITCH",
    1: "L_LEG_HIP_ROLL",
    2: "L_LEG_HIP_YAW",
    3: "L_LEG_KNEE",
    4: "L_LEG_ANKLE_PITCH",
    5: "L_LEG_ANKLE_ROLL",
    6: "R_LEG_HIP_PITCH",
    7: "R_LEG_HIP_ROLL",
    8: "R_LEG_HIP_YAW",
    9: "R_LEG_KNEE",
    10: "R_LEG_ANKLE_PITCH",
    11: "R_LEG_ANKLE_ROLL",
    12: "WAIST_YAW",
    13: "WAIST_ROLL",
    14: "WAIST_PITCH",
    15: "L_SHOULDER_PITCH",
    16: "L_SHOULDER_ROLL",
    17: "L_SHOULDER_YAW",
    18: "L_ELBOW",
    19: "L_WRIST_ROLL",
    20: "L_WRIST_PITCH",
    21: "L_WRIST_YAW",
    22: "R_SHOULDER_PITCH",
    23: "R_SHOULDER_ROLL",
    24: "R_SHOULDER_YAW",
    25: "R_ELBOW",
    26: "R_WRIST_ROLL",
    27: "R_WRIST_PITCH",
    28: "R_WRIST_YAW",
}

G1_JOINT_LIMITS_RAD: Dict[int, Tuple[float, float]] = {
    # Legs
    0: (-2.5307, 2.8798),
    1: (-0.5236, 2.9671),
    2: (-2.7576, 2.7576),
    3: (-0.087267, 2.8798),
    4: (-0.87267, 0.5236),
    5: (-0.2618, 0.2618),
    6: (-2.5307, 2.8798),
    7: (-2.9671, 0.5236),
    8: (-2.7576, 2.7576),
    9: (-0.087267, 2.8798),
    10: (-0.87267, 0.5236),
    11: (-0.2618, 0.2618),
    # Waist
    12: (-2.618, 2.618),
    13: (-0.52, 0.52),
    14: (-0.52, 0.52),
    # Left arm 15–21
    15: (-3.0892, 2.6704),
    16: (-1.5882, 2.2515),
    17: (-2.618, 2.618),
    18: (-1.0472, 2.0944),
    19: (-1.972222054, 1.972222054),
    20: (-1.614429558, 1.614429558),
    21: (-1.614429558, 1.614429558),
    # Right arm 22–28  (R_SHOULDER_ROLL mirrored vs left)
    22: (-3.0892, 2.6704),
    23: (-2.2515, 1.5882),
    24: (-2.618, 2.618),
    25: (-1.0472, 2.0944),
    26: (-1.972222054, 1.972222054),
    27: (-1.614429558, 1.614429558),
    28: (-1.614429558, 1.614429558),
}

# Arm-only slice used by realtime CLI (motor 15–28)
G1_EDU_ARM_JOINT_LIMITS_RAD: Dict[int, Tuple[float, float]] = {
    i: G1_JOINT_LIMITS_RAD[i] for i in range(15, 29)
}

# Official max joint effort / velocity from URDF arm joints.
# REFERENCE ONLY — deliberately unused: nothing here enforces them, the command
# path is position-only (see DEFAULT_MAX_JOINT_SPEED for the limit that does
# apply). Kept because they are the manufacturer's numbers and are needed when
# reasoning about what the hardware will accept.
G1_EDU_ARM_JOINT_EFFORT_NM = 25.0
G1_EDU_ARM_JOINT_VELOCITY_RAD_S = 37.0

# Keep a tiny margin inside hardware stops (rad). 0 = exact Unitree limit.
# Positive margin shrinks [lo+m, hi-m] for software safety.
LIMIT_MARGIN_RAD = 0.0


def _effective_limits(
    source: Dict[int, Tuple[float, float]] = None,
    margin: float = LIMIT_MARGIN_RAD,
) -> Dict[int, Tuple[float, float]]:
    """Apply optional software margin inside manufacturer limits."""
    src = G1_EDU_ARM_JOINT_LIMITS_RAD if source is None else source
    out: Dict[int, Tuple[float, float]] = {}
    m = max(0.0, float(margin))
    for mid, (lo, hi) in src.items():
        lo_e = lo + m
        hi_e = hi - m
        if lo_e >= hi_e:
            mid_q = 0.5 * (lo + hi)
            lo_e, hi_e = mid_q - 1e-6, mid_q + 1e-6
        out[mid] = (lo_e, hi_e)
    return out


# Command limits for arm joint control (= official table when margin=0)
JOINT_LIMITS_RAD: Dict[int, Tuple[float, float]] = _effective_limits()

# ---------------------------------------------------------------------------
# Match xr_teleoperate G1_29_ArmController (robot_arm.py)
# ---------------------------------------------------------------------------
# Publish rate: teleop motor thread = 250


DEFAULT_CONTROL_HZ = 250.0

# PD gains (same as teleop debug arm control)
DEFAULT_KP = 80.0          # shoulder / elbow  (kp_low)
DEFAULT_KD = 3.0
DEFAULT_KP_WRIST = 40.0    # wrist roll/pitch/yaw
DEFAULT_KD_WRIST = 1.5
DEFAULT_KP_WAIST = 150.0   # hold waist while arm_sdk on (2026-08-13: 80->150,
DEFAULT_KD_WAIST = 20.0    # 3->20 theo yêu cầu người dùng — eo cảm giác lỏng
                           # ở mặc định cũ, xem scripts/control.py's ví dụ
                           # --kp-waist 150 --kd-waist 10 đã dùng thật (kd ở
                           # đây cao hơn ví dụ đó để damping chắc hơn, vẫn
                           # trong trần WAIST_GAIN_KD_MAX=30 bên dưới).

# Giới hạn an toàn cho set_waist_gains() (điều chỉnh kp/kd giữ eo lúc đang
# engage) — không phải giới hạn góc, chỉ để chặn số phi lý (âm, hoặc quá lớn
# gây giật/nóng động cơ). 300/30 rộng hơn scripts/control.py's ví dụ 150/10
# đã dùng thật (~2x/3x default) để còn chỗ tinh chỉnh mà vẫn có trần.
WAIST_GAIN_KP_MAX = 300.0
WAIST_GAIN_KD_MAX = 30.0

# Joint velocity clip — teleop: arm_velocity_limit = 20 rad/s (→30 gradual)
# clip: max |Δq| per dt = velocity_limit * control_dt
# This is the ONLY shaping applied to the command stream; see
# ArmJointController._publish_loop. There is deliberately no separate accel
# limit — teleop's clip_arm_q_target does not have one either.
DEFAULT_MAX_JOINT_SPEED = 20.0
DEFAULT_RAMP_S = 1.5

# stop(release=True) settle wait — nếu người dùng vừa chỉnh khớp (set_target()
# ramp riêng từng khớp) rồi bấm Release ngay, "measured" chụp lúc bắt đầu
# release có thể chưa thật sự đứng yên (khớp còn đang tới đích/rung dư) — giữ
# nguyên toàn quyền (weight=1, kp/kd bình thường) tại vị trí vừa đóng băng
# thêm DEFAULT_RELEASE_SETTLE_S giây trước khi mới bắt đầu ramp weight→0, để
# đảm bảo tay thật sự tĩnh trước khi bắt đầu nhường quyền điều khiển.
DEFAULT_RELEASE_SETTLE_S = 5.0

# Wrist motor ids (G1 29) — lower kp like teleop
WRIST_JOINT_IDS = [19, 20, 21, 26, 27, 28]

# Fine TUI nudge still small steps; speed follows teleop limit
DEFAULT_STEP_RAD = 0.04
DEFAULT_MAX_DELTA_RAD = 0.08
DEFAULT_FINE_MAX_SPEED = 20.0  # same as teleop arm_velocity_limit
DEFAULT_PLAY_RAMP_S = 1.5  # goal S-curve (online vel clip shapes actual motion)
DEFAULT_PLAY_HOLD_S = 1.0

# ---------------------------------------------------------------------------
# Walk / locomotion (G1LocoClient via rt/api/sport RPC)
# FSM state ids live at the top of this file — they are shared with arm actions.
# ---------------------------------------------------------------------------
# FSM order the TUI 'f' key cycles through
FSM_WALK_CYCLE = [FSM_DAMP, FSM_STAND, FSM_WALK_READY]
# FSM ids the TUI/REPL accept as a direct number key
FSM_DIRECT_KEYS: Dict[str, int] = {
    "1": FSM_DAMP,
    "3": FSM_SIT,
    "4": FSM_STAND,
    "5": FSM_WALK_READY,
}

# Walk velocity defaults (m/s, rad/s)
DEFAULT_WALK_SPEED_STEP = 0.05  # speed increment per key press
DEFAULT_WALK_MAX_SPEED = 0.6    # |vx|, |vy|, |omega| ceiling
# Bounds for the +/- speed_step adjust. Single source of truth — the TUI and
# the walk REPL both go through WalkController.adjust_speed_step().
WALK_SPEED_STEP_MIN = 0.01
WALK_SPEED_STEP_MAX = 0.20
# Spring-return: once idle (no key press for DEFAULT_WALK_DECAY_GRACE_S),
# vx/vy/omega decay toward 0. Each key press bumps the value by speed_step and
# resets the idle timer.
#
# The decay is EXPONENTIAL (v *= exp(-elapsed / tau)), not linear, and that is
# the whole point. Linear decay at a rate fast enough to stop the robot promptly
# removed decay_per_s * tick = 1.5 * 0.05 = 0.075 per heartbeat tick — which is
# MORE than a single key press adds (speed_step = 0.05). The decay helper clamps
# at zero, so any press below that quantum was erased in one tick and the
# documented break-even period T = grace + speed_step/decay_per_s never existed.
# What existed was a hard binary cliff at exactly T = grace:
#
#   tap faster than grace  → the idle timer never expires, speed runs to max
#   tap one ms slower      → every press dies in a single tick, so ten taps of
#                            'w' produced exactly the same velocity as one
#
# That cliff is the "I press w over and over and it doesn't move" report this
# tuning was meant to fix, and it fired on a perfectly healthy link.
#
# Exponential has no cliff, because the decay shrinks with the velocity it is
# acting on. Tapping every T seconds settles at
#
#     v_ss = speed_step / (1 - exp(-(T - grace) / tau))
#
# With tau = 0.3s, grace = 0.8s, speed_step = 0.05:
#
#     T = 0.9s → 0.18 m/s    T = 1.0s → 0.10 m/s    T = 1.5s → 0.06 m/s
#
# and T <= grace still accumulates to max_speed, so hold-to-go is unchanged. A
# real stop (hand off the keyboard, SSH drop) coasts 0.6 → rest in
# grace + tau*ln(0.6/eps) ≈ 0.8 + 1.4 = 2.2s.
#
# The exponential also blunts the slow-link failure: a heartbeat tick stretched
# to 250ms by a stalled RPC multiplies a fresh press by exp(-0.25/0.3) = 0.43
# instead of subtracting 0.375 and wiping it, so the press still reaches the
# robot instead of being silently discarded.
DEFAULT_WALK_DECAY_TAU_S = 0.3
DEFAULT_WALK_DECAY_GRACE_S = 0.8

# Below this an axis counts as stopped and is no longer re-sent.
#
# Must stay strictly BELOW WALK_SPEED_STEP_MIN. The heartbeat's send gate is
# `abs(v) > WALK_VEL_EPS`, so when the two were equal (both 0.01) an operator who
# had pressed '-' down to the minimum step got exactly 0.01 from a press at rest,
# failed the strict >, and the command was never sent — on a perfect link, every
# single time, with the TUI reporting success.
WALK_VEL_EPS = WALK_SPEED_STEP_MIN / 2.0

# Giới hạn gia tốc/giảm tốc khi RAMP vận tốc thực gửi ra robot mỗi tick
# heartbeat (xem WalkController._vel_heartbeat_loop()) — trước đây set_velocity_
# raw()/bump() đổi self.vx/vy/omega (ĐÍCH) tức thời, và heartbeat gửi thẳng giá
# trị đó, không có ramp nào cả (chỉ có decay-về-0 khi mất lệnh, KHÁC ramp chủ
# động khi tăng/giảm tốc). Số dưới đây là lựa chọn hợp lý TỰ CHỌN — không có số
# thật nào để lấy từ tài liệu Nav2 (UNIFIED_NAV2_DASHBOARD_ARCHITECTURE.md tự
# thừa nhận "hardware velocity/acceleration ... calibration is not complete").
# Giảm tốc nhanh hơn tăng tốc có chủ đích: dừng gấp an toàn hơn tăng tốc gấp.
DEFAULT_WALK_MAX_LINEAR_ACCEL = 0.5    # m/s² — 0→0.3 m/s (WEB_MAX_SPEED) trong ~0.6s
DEFAULT_WALK_MAX_LINEAR_DECEL = 2.0    # m/s² — nhanh khi đảo chiều/dừng
DEFAULT_WALK_MAX_ANGULAR_ACCEL = 1.5   # rad/s²
DEFAULT_WALK_MAX_ANGULAR_DECEL = 4.0   # rad/s² — nhanh khi đổi Q↔E
