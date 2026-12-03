/**
 * joints.js
 *
 * PURPOSE:
 *   Static data for G1 robot joints:
 *   - JOINT_NAMES: Human readable names in index order
 *   - JOINT_INDEX: Name → motor index mapping (0-28)
 *   - BONES: Hierarchical bone connections for skeleton visualization
 *   - Helper functions for display labels
 */

/**
 * JOINT_NAMES
 * Names corresponding to motor indices 0-28.
 */
export const JOINT_NAMES = [
  "L_hip_pitch", "L_hip_roll", "L_hip_yaw", "L_knee", "L_ankle_pitch", "L_ankle_roll",
  "R_hip_pitch", "R_hip_roll", "R_hip_yaw", "R_knee", "R_ankle_pitch", "R_ankle_roll",
  "waist_yaw", "waist_roll", "waist_pitch",
  "L_shoulder_pitch", "L_shoulder_roll", "L_shoulder_yaw", "L_elbow", "L_wrist_roll", "L_wrist_pitch", "L_wrist_yaw",
  "R_shoulder_pitch", "R_shoulder_roll", "R_shoulder_yaw", "R_elbow", "R_wrist_roll", "R_wrist_pitch", "R_wrist_yaw",
];

/**
 * JOINT_SDK_NAMES
 * Official Unitree SDK joint names (29-DOF G1).
 */
export const JOINT_SDK_NAMES = [
  "L_LEG_HIP_PITCH", "L_LEG_HIP_ROLL", "L_LEG_HIP_YAW", "L_LEG_KNEE", "L_LEG_ANKLE_PITCH", "L_LEG_ANKLE_ROLL",
  "R_LEG_HIP_PITCH", "R_LEG_HIP_ROLL", "R_LEG_HIP_YAW", "R_LEG_KNEE", "R_LEG_ANKLE_PITCH", "R_LEG_ANKLE_ROLL",
  "WAIST_YAW", "WAIST_ROLL", "WAIST_PITCH",
  "L_SHOULDER_PITCH", "L_SHOULDER_ROLL", "L_SHOULDER_YAW", "L_ELBOW", "L_WRIST_ROLL", "L_WRIST_PITCH", "L_WRIST_YAW",
  "R_SHOULDER_PITCH", "R_SHOULDER_ROLL", "R_SHOULDER_YAW", "R_ELBOW", "R_WRIST_ROLL", "R_WRIST_PITCH", "R_WRIST_YAW",
];

/**
 * JOINT_LIMITS
 * Mechanical joint limits in radians (min/max per index 0-28).
 * Source: Unitree G1 joint serial number and limits table.
 */
export const JOINT_LIMITS = [
  { min: -2.5307, max: 2.8798 },   // 0  L_LEG_HIP_PITCH
  { min: -0.5236, max: 2.9671 },   // 1  L_LEG_HIP_ROLL
  { min: -2.7576, max: 2.7576 },   // 2  L_LEG_HIP_YAW
  { min: -0.087267, max: 2.8798 }, // 3  L_LEG_KNEE
  { min: -0.87267, max: 0.5236 },  // 4  L_LEG_ANKLE_PITCH
  { min: -0.2618, max: 0.2618 },   // 5  L_LEG_ANKLE_ROLL
  { min: -2.5307, max: 2.8798 },   // 6  R_LEG_HIP_PITCH
  { min: -2.9671, max: 0.5236 },   // 7  R_LEG_HIP_ROLL
  { min: -2.7576, max: 2.7576 },   // 8  R_LEG_HIP_YAW
  { min: -0.087267, max: 2.8798 }, // 9  R_LEG_KNEE
  { min: -0.87267, max: 0.5236 },  // 10 R_LEG_ANKLE_PITCH
  { min: -0.2618, max: 0.2618 },   // 11 R_LEG_ANKLE_ROLL
  { min: -2.618, max: 2.618 },     // 12 WAIST_YAW
  { min: -0.52, max: 0.52 },       // 13 WAIST_ROLL
  { min: -0.52, max: 0.52 },       // 14 WAIST_PITCH
  { min: -3.0892, max: 2.6704 },   // 15 L_SHOULDER_PITCH
  { min: -1.5882, max: 2.2515 },   // 16 L_SHOULDER_ROLL
  { min: -2.618, max: 2.618 },     // 17 L_SHOULDER_YAW
  { min: -1.0472, max: 2.0944 },   // 18 L_ELBOW
  { min: -1.9722, max: 1.9722 },   // 19 L_WRIST_ROLL
  { min: -1.6144, max: 1.6144 },   // 20 L_WRIST_PITCH
  { min: -1.6144, max: 1.6144 },   // 21 L_WRIST_YAW
  { min: -3.0892, max: 2.6704 },   // 22 R_SHOULDER_PITCH
  { min: -2.2515, max: 1.5882 },   // 23 R_SHOULDER_ROLL
  { min: -2.618, max: 2.618 },     // 24 R_SHOULDER_YAW
  { min: -1.0472, max: 2.0944 },   // 25 R_ELBOW
  { min: -1.9722, max: 1.9722 },   // 26 R_WRIST_ROLL
  { min: -1.6144, max: 1.6144 },   // 27 R_WRIST_PITCH
  { min: -1.6144, max: 1.6144 },   // 28 R_WRIST_YAW
];

/**
 * getJointLimit(index)
 * Returns { min, max } in radians for a motor index, or null.
 */
export function getJointLimit(index) {
  if (!Number.isInteger(index) || index < 0 || index >= JOINT_LIMITS.length) return null;
  return JOINT_LIMITS[index];
}

/**
 * formatJointLimit(index, digits = 3)
 * Human-readable limit range, e.g. "-1.588 ~ 2.252 rad".
 */
export function formatJointLimit(index, digits = 3) {
  const limit = getJointLimit(index);
  if (!limit) return "--";
  return `${limit.min.toFixed(digits)} ~ ${limit.max.toFixed(digits)} rad`;
}

/**
 * isJointWithinLimit(index, value)
 * True when position is inside mechanical limits (inclusive).
 */
export function isJointWithinLimit(index, value) {
  const limit = getJointLimit(index);
  if (!limit || value == null || Number.isNaN(value)) return true;
  return value >= limit.min && value <= limit.max;
}

/**
 * jointLimitSpan(index)
 * Returns { min, max, span } for heatmaps and chart domains.
 */
export function jointLimitSpan(index) {
  const limit = getJointLimit(index);
  if (!limit) return { min: 0, max: 1, span: 1 };
  const span = limit.max - limit.min || 1;
  return { min: limit.min, max: limit.max, span };
}

const FK_VIRTUAL_LABELS = {
  pelvis: "Pelvis",
  waist: "Waist",
  torso: "Torso",
  neck: "Neck",
  head: "Head",
  l_hip: "L hip",
  l_shoulder: "L shoulder",
  l_ankle: "L ankle",
  l_wrist: "L wrist",
  l_foot: "L foot",
  l_hand: "L hand",
  r_hip: "R hip",
  r_shoulder: "R shoulder",
  r_ankle: "R ankle",
  r_wrist: "R wrist",
  r_foot: "R foot",
  r_hand: "R hand",
};

/**
 * fkMotorIndex(name)
 * Returns the motor index (0-28) for a joint name, or null.
 */
export function fkMotorIndex(name) {
  return JOINT_INDEX[name] ?? null;
}

/**
 * fkDisplayLabel(name)
 * Returns a nice label for UI (e.g. "15 · L_shoulder_pitch" or "Pelvis").
 */
export function fkDisplayLabel(name) {
  const idx = fkMotorIndex(name);
  if (idx !== null) return `${idx} · ${JOINT_NAMES[idx]}`;
  return FK_VIRTUAL_LABELS[name] ?? name.replace(/_/g, " ");
}

export const JOINT_INDEX = {
  l_hip_pitch: 0, l_hip_roll: 1, l_hip_yaw: 2, l_knee: 3,
  l_ankle_pitch: 4, l_ankle_roll: 5,
  r_hip_pitch: 6, r_hip_roll: 7, r_hip_yaw: 8, r_knee: 9,
  r_ankle_pitch: 10, r_ankle_roll: 11,
  waist_yaw: 12, waist_roll: 13, waist_pitch: 14,
  l_shoulder_pitch: 15, l_shoulder_roll: 16, l_shoulder_yaw: 17, l_elbow: 18,
  l_wrist_roll: 19, l_wrist_pitch: 20, l_wrist_yaw: 21,
  r_shoulder_pitch: 22, r_shoulder_roll: 23, r_shoulder_yaw: 24, r_elbow: 25,
  r_wrist_roll: 26, r_wrist_pitch: 27, r_wrist_yaw: 28,
};

/**
 * BONES
 *
 * Hierarchical bone connections for drawing the skeleton frame ("khung xương").
 * Derived directly from the g1_29dof.urdf kinematic tree.
 * Each entry [parent, child] uses names emitted by G1Model via actual joint/link transforms.
 *
 * Goal: every bone passes through mechanical joint centers; spheres sit at motor axes.
 * Uses joint frames (not arbitrary) so overlay is exact with the rendered URDF.
 *
 * Hierarchy (clean, follows parent→child, no cross links):
 *   pelvis → waist_yaw → waist_roll → torso → neck → head
 *   pelvis → *_hip_* → ... → ankle → foot
 *   torso → *_shoulder_* → ... → hand
 *
 * === BONE LENGTH VERIFICATION (from URDF joint <origin> at rest pose) ===
 * These are straight-line distances between consecutive joint origins.
 * The emitted positions (from actual URDF joints) should match these closely.
 *
 * Pelvis -> L hip_pitch joint: xyz="0 0.064452 -0.1027" → dist ≈ 0.121 m
 * L hip_pitch -> L hip_roll joint: xyz="0 0.052 -0.030465" → dist ≈ 0.060 m
 * L hip_roll -> L hip_yaw joint: xyz="0.025001 0 -0.12412" → dist ≈ 0.127 m
 * L hip_yaw -> L knee joint: xyz="-0.078273 0.0021489 -0.17734" → dist ≈ 0.195 m
 * L knee -> L ankle_pitch joint: xyz="0 -9.4445E-05 -0.30001" → dist ≈ 0.300 m
 * L ankle_pitch -> L ankle_roll joint: xyz="0 0 -0.017558" → dist ≈ 0.018 m
 *
 * Similar for right side (mirrored).
 *
 * Waist:
 * pelvis -> waist_yaw_joint: "0 0 0" → 0 (coincident)
 * waist_yaw -> waist_roll: " -0.0039635 0 0.035" → ~0.035 m vertical
 * waist_roll -> waist_pitch (torso): "0 0 0.019" → ~0.019 m
 *
 * Shoulder pitch from torso: "0.0039563 0.10022 0.23778" (with rpy tilt)
 * Shoulder pitch position is raised slightly in post-processing (G1Model + fk) to avoid overlap with roll.
 * Subsequent arm segments from URDF shoulder_roll, yaw, elbow, wrist joints.
 *
 * Head:
 * torso -> head_joint: "0.0039635 0 -0.054" then head visual extends ~+0.45 in link local Z
 * → We apply extra offset for visual head marker (see G1Model).
 */
export const BONES = [
  // Waist / Torso
  ["pelvis", "waist_yaw"],
  ["waist_yaw", "waist_roll"],
  ["waist_roll", "torso"],
  ["torso", "neck"],
  ["neck", "head"],

  // Left arm (torso → shoulder pitch/roll/yaw → elbow → wrist roll/pitch/yaw → hand)
  ["torso", "l_shoulder_pitch"],
  ["l_shoulder_pitch", "l_shoulder_roll"],
  ["l_shoulder_roll", "l_shoulder_yaw"],
  ["l_shoulder_yaw", "l_elbow"],
  ["l_elbow", "l_wrist_roll"],
  ["l_wrist_roll", "l_wrist_pitch"],
  ["l_wrist_pitch", "l_wrist_yaw"],
  ["l_wrist_yaw", "l_hand"],

  // Right arm
  ["torso", "r_shoulder_pitch"],
  ["r_shoulder_pitch", "r_shoulder_roll"],
  ["r_shoulder_roll", "r_shoulder_yaw"],
  ["r_shoulder_yaw", "r_elbow"],
  ["r_elbow", "r_wrist_roll"],
  ["r_wrist_roll", "r_wrist_pitch"],
  ["r_wrist_pitch", "r_wrist_yaw"],
  ["r_wrist_yaw", "r_hand"],

  // Left leg (pelvis → hip pitch/roll/yaw → knee → ankle pitch/roll)
  ["pelvis", "l_hip_pitch"],
  ["l_hip_pitch", "l_hip_roll"],
  ["l_hip_roll", "l_hip_yaw"],
  ["l_hip_yaw", "l_knee"],
  ["l_knee", "l_ankle_pitch"],
  ["l_ankle_pitch", "l_ankle_roll"],
  ["l_ankle_roll", "l_foot"],   // added foot for better leg visualization

  // Right leg
  ["pelvis", "r_hip_pitch"],
  ["r_hip_pitch", "r_hip_roll"],
  ["r_hip_roll", "r_hip_yaw"],
  ["r_hip_yaw", "r_knee"],
  ["r_knee", "r_ankle_pitch"],
  ["r_ankle_pitch", "r_ankle_roll"],
  ["r_ankle_roll", "r_foot"],   // added foot
];