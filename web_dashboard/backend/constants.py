#!/usr/bin/env python3
"""
constants.py — Hằng số chung cho backend.

Joint limits sao chép 1:1 từ arm_ctrl.constants (Unitree G1 EDU developer docs).
"""

# === Joint / motor counts ===
ARM_JOINT_COUNT = 14      # 7DOF tay trái + 7DOF tay phải (L0..L6 + R0..R6)
TOTAL_MOTOR_COUNT = 29    # hợp đồng với frontend: đúng 29 motor

# === Joint IDs (match arm_ctrl.constants) ===
LEFT_JOINT_IDS = list(range(15, 22))   # 15..21
RIGHT_JOINT_IDS = list(range(22, 29))  # 22..28
ARM_JOINT_IDS = LEFT_JOINT_IDS + RIGHT_JOINT_IDS  # 14 DOF
WAIST_JOINT_IDS = [12, 13, 14]
WRIST_JOINT_IDS = [19, 20, 21, 26, 27, 28]

# Joint names (match arm_ctrl.constants)
LEFT_JOINT_NAMES = [
    "LeftShoulderPitch", "LeftShoulderRoll", "LeftShoulderYaw",
    "LeftElbow", "LeftWristRoll", "LeftWristPitch", "LeftWristYaw",
]
RIGHT_JOINT_NAMES = [
    "RightShoulderPitch", "RightShoulderRoll", "RightShoulderYaw",
    "RightElbow", "RightWristRoll", "RightWristPitch", "RightWristYaw",
]
ARM_JOINT_NAMES = LEFT_JOINT_NAMES + RIGHT_JOINT_NAMES

# Joint serial names (full body 0-28, match Unitree docs)
G1_JOINT_SERIAL_NAMES = {
    0: "L_LEG_HIP_PITCH", 1: "L_LEG_HIP_ROLL", 2: "L_LEG_HIP_YAW",
    3: "L_LEG_KNEE", 4: "L_LEG_ANKLE_PITCH", 5: "L_LEG_ANKLE_ROLL",
    6: "R_LEG_HIP_PITCH", 7: "R_LEG_HIP_ROLL", 8: "R_LEG_HIP_YAW",
    9: "R_LEG_KNEE", 10: "R_LEG_ANKLE_PITCH", 11: "R_LEG_ANKLE_ROLL",
    12: "WAIST_YAW", 13: "WAIST_ROLL", 14: "WAIST_PITCH",
    15: "L_SHOULDER_PITCH", 16: "L_SHOULDER_ROLL", 17: "L_SHOULDER_YAW",
    18: "L_ELBOW", 19: "L_WRIST_ROLL", 20: "L_WRIST_PITCH", 21: "L_WRIST_YAW",
    22: "R_SHOULDER_PITCH", 23: "R_SHOULDER_ROLL", 24: "R_SHOULDER_YAW",
    25: "R_ELBOW", 26: "R_WRIST_ROLL", 27: "R_WRIST_PITCH", 28: "R_WRIST_YAW",
}

# === Joint limits — Unitree G1 EDU official (rad) ===
# Source: Unitree "Joint Serial Number and Limits" (G1 EDU / developer docs)
# R_SHOULDER_ROLL (23) is MIRRORED vs L_SHOULDER_ROLL (16)!
G1_JOINT_LIMITS_RAD = {
    # Legs
    0: (-2.5307, 2.8798), 1: (-0.5236, 2.9671), 2: (-2.7576, 2.7576),
    3: (-0.087267, 2.8798), 4: (-0.87267, 0.5236), 5: (-0.2618, 0.2618),
    6: (-2.5307, 2.8798), 7: (-2.9671, 0.5236), 8: (-2.7576, 2.7576),
    9: (-0.087267, 2.8798), 10: (-0.87267, 0.5236), 11: (-0.2618, 0.2618),
    # Waist
    12: (-2.618, 2.618), 13: (-0.52, 0.52), 14: (-0.52, 0.52),
    # Left arm 15–21
    15: (-3.0892, 2.6704), 16: (-1.5882, 2.2515), 17: (-2.618, 2.618),
    18: (-1.0472, 2.0944), 19: (-1.972222054, 1.972222054),
    20: (-1.614429558, 1.614429558), 21: (-1.614429558, 1.614429558),
    # Right arm 22–28 (R_SHOULDER_ROLL mirrored vs left!)
    22: (-3.0892, 2.6704), 23: (-2.2515, 1.5882), 24: (-2.618, 2.618),
    25: (-1.0472, 2.0944), 26: (-1.972222054, 1.972222054),
    27: (-1.614429558, 1.614429558), 28: (-1.614429558, 1.614429558),
}

# Arm-only limits (15-28)
ARM_JOINT_LIMITS_RAD = {i: G1_JOINT_LIMITS_RAD[i] for i in range(15, 29)}


# === Utility ===
def clamp(v, lo, hi):
    """Clamp v trong [lo, hi]."""
    return lo if v < lo else hi if v > hi else v


def clip_joint(mid, q):
    """Clamp q to Unitree G1 EDU official joint range (rad)."""
    lo, hi = G1_JOINT_LIMITS_RAD.get(mid, (-3.14159265, 3.14159265))
    return float(max(lo, min(hi, q)))
