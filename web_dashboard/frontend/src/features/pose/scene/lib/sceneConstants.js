/**
 * sceneConstants.js
 *
 * 3D scene constants (camera, target, etc).
 */
/**
 * Native URDF / scene frame:
 *   +X forward, +Y left, +Z up (robot đứng thẳng theo trục Z).
 * Sàn = mặt phẳng XY tại z=0.
 */
export const SCENE_UP = [0, 0, 1];
export const SCENE_TARGET = [0, 0, 0.75];
export const DEFAULT_CAMERA_POS = [2.2, 2.0, 1.0];

export const SCENE_BG = "#f7f7f8"; // clean near-white

export const STUDIO = {
  bg: "#f7f7f8",           // clean near-white background
  backdrop: "#ececec",     // slightly darker for depth
  gridMinor: "#d8d8da",    // very light minor grid
  gridMajor: "#b0b0b0",    // subtle major grid
};

/** Per-joint local frames: X / Y / Z (Unitree URDF convention). */
export const JOINT_AXIS_COLORS = {
  x: "#D81B7A", // đậm từ #FF69B4
  y: "#0FA88C", // đậm từ #7FFFD4
  z: "#1565A0", // đậm từ #3498DB
  origin: "#475569",
};