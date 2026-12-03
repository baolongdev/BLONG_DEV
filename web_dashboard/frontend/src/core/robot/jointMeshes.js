/**
 * jointMeshes.js
 *
 * Maps motor index (0–28) → G1 visual mesh under /models/g1/meshes.
 * Names follow g1_29dof.urdf visual geometry.
 */

export const MESH_BASE = "/models/g1/meshes";

/** STL filename per joint index (same order as JOINT_NAMES). */
export const JOINT_MESH_FILES = [
  // Legs L 0–5
  "left_hip_pitch_link.STL",
  "left_hip_roll_link.STL",
  "left_hip_yaw_link.STL",
  "left_knee_link.STL",
  "left_ankle_pitch_link.STL",
  "left_ankle_roll_link.STL",
  // Legs R 6–11
  "right_hip_pitch_link.STL",
  "right_hip_roll_link.STL",
  "right_hip_yaw_link.STL",
  "right_knee_link.STL",
  "right_ankle_pitch_link.STL",
  "right_ankle_roll_link.STL",
  // Waist 12–14 (pitch drives torso mesh in URDF)
  "waist_yaw_link.STL",
  "waist_roll_link.STL",
  "torso_link.STL",
  // Arm L 15–21
  "left_shoulder_pitch_link.STL",
  "left_shoulder_roll_link.STL",
  "left_shoulder_yaw_link.STL",
  "left_elbow_link.STL",
  "left_wrist_roll_link.STL",
  "left_wrist_pitch_link.STL",
  "left_wrist_yaw_link.STL",
  // Arm R 22–28
  "right_shoulder_pitch_link.STL",
  "right_shoulder_roll_link.STL",
  "right_shoulder_yaw_link.STL",
  "right_elbow_link.STL",
  "right_wrist_roll_link.STL",
  "right_wrist_pitch_link.STL",
  "right_wrist_yaw_link.STL",
];

/**
 * jointMeshUrl(index)
 * Public URL for the joint STL, or null if out of range.
 */
export function jointMeshUrl(index) {
  const file = JOINT_MESH_FILES[index];
  if (!file) return null;
  return `${MESH_BASE}/${file}`;
}
