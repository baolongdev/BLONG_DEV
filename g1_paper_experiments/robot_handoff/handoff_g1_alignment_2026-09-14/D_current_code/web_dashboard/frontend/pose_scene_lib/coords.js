/**
 * coords.js
 *
 * (Simplified - ROS remap removed)
 *
 * Native URDF coordinates are used directly in the scene:
 *   +X forward, +Y left, +Z up — robot đứng thẳng theo trục Z.
 *   Sàn studio = mặt phẳng XY tại z=0 (xem sceneConstants.SCENE_UP).
 *
 * ALIGNMENT PHILOSOPHY:
 * - The "correct" skeleton uses raw URDF joint/link centers.
 * - Do NOT move/adjust skeleton point positions to "fit" the mesh.
 * - Instead, shift only the visual meshes (MESH_VISUAL_OFFSET in G1Model) so the rendered body
 *   aligns to the correct skeleton.
 *
 * Lift/centering applied directly (no pre-remap group).
 */

export const ROBOT_BASE_HEIGHT = 0.793; // meters, nominal (thường bị ghi đè bởi tính toán thực tế ở G1Model)
// Nếu muốn chỉnh nhanh fallback, chỉnh ở đây. Nhưng chủ yếu dùng MESH_HEIGHT_BIAS trong G1Model.jsx

/**
 * ROBOT_VISUAL_OFFSET (currently reset)
 * Fine-tune offset in **scene space**. Set to non-zero + restore wrapper group in G1Model if needed.
 * Currently [0,0,0] → no extra offset for mesh or skeleton.
 */
export const ROBOT_VISUAL_OFFSET = [0, 0, 0];

/**
 * MODEL_MESH_OFFSET (legacy, reset)
 * Visual-only mesh shifts to align STL with correct skeleton (raw joint centers)
 * are done with MESH_VISUAL_OFFSET in G1Model.jsx .
 * Skeleton positions should stay at exact URDF kinematics; move mesh instead.
 */
export const MODEL_MESH_OFFSET = [0, 0, 0];

/**
 * The following tweak values are kept for reference / possible future mesh shifts,
 * but are NO LONGER applied to skeleton positions.
 * Skeleton = raw URDF centers. Use MESH_VISUAL_OFFSET (in G1Model) to align visuals.
 */
export const NECK_BIAS = 0.35;
export const SHOULDER_PITCH_RAISE = 0.015;
export const WAIST_YAW_OFFSET = [0, 0, 0.01];
export const WAIST_ROLL_OFFSET = [0, 0, 0.005];


/**
 * fkToScene (now identity - ROS remap removed)
 * FK outputs in native URDF frame, used directly.
 */
export function fkToScene(p) {
  return p; // [x, y, z] unchanged
}

/**
 * sceneToFk (identity for now)
 */
export function sceneToFk(p) {
  return p;
}