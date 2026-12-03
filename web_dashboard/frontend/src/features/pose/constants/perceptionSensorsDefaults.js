/**
 * Fallback perception specs (mirror backend/perception_sensors.py).
 * Used when API unavailable (offline / dev without Flask).
 */

/**
 * Far-plane frustum D435i (mét).
 * - FACTOR: far = 0.9 × bán kính hiển thị LiDAR — camera "ngắn" hơn LiDAR một
 *   chút cho dễ phân biệt; số này hiện ở panel Debug FOV ("Far Plane").
 * - MAX_M: clamp 3.0m — tầm đo depth hiệu dụng của D435i (~0.3–3m tin cậy);
 *   slider LiDAR kéo tới 4m nhưng frustum camera không phóng theo quá mức đó.
 */
export const D435I_FAR_FACTOR = 0.9;
export const D435I_FAR_MAX_M = 3.0;
/** Far-plane camera theo bán kính hiển thị (mét). */
export const d435iFarM = (rangeM) =>
  Math.min(Math.max(0.5, Number(rangeM) || 2) * D435I_FAR_FACTOR, D435I_FAR_MAX_M);

export const PERCEPTION_COLORS = {
  mid360: "#22c55e",
  d435i: "#3b82f6", // Depth frustum (rộng 87×58)
  d435iRgb: "#f59e0b", // RGB frustum (hẹp 69×42)
  merged: "#a855f7",
};

export const DEFAULT_PERCEPTION_BUNDLE = {
  robot: "Unitree G1",
  livox_mid360: {
    name: "LIVOX-MID360",
    type: "lidar",
    fov: {
      horizontal_fov_deg: 360,
      vertical_fov_deg: 59,
      // Datasheet Livox: -7°..+52° trong frame cảm biến. Trên G1 cảm biến gắn
      // úp ngược nên trong frame mid360_link tầm quét lật thành -52°..+7°.
      vertical_range_deg: [-52, 7],
    },
    point_cloud: { max_range_m: 40, points_per_second: 200000 },
    mount: {
      parent_link: "torso_link",
      child_link: "mid360_link",
      xyz: [0.0002835, 0.00003, 0.40618],
      rpy: [0, 0.04014257279586953, 0],
    },
    visualization_angles: [
      { deg: 59, label: "Vertical FOV" },
      { deg: 92.3, label: "Head main FOV" },
      { deg: 7, label: "Head center narrow" },
      { deg: 52, label: "Head side FOV" },
    ],
  },
  d435i: {
    name: "Intel RealSense D435i",
    type: "depth_camera",
    fov: { horizontal_fov_deg: 87, vertical_fov_deg: 58, diagonal_fov_deg: 95 },
    color_fov: { horizontal_fov_deg: 69, vertical_fov_deg: 42, diagonal_fov_deg: 77 },
    optical: {
      tilt_from_horizontal_deg: 47.6,
      tilt_from_vertical_deg: 42.4,
      min_range_m: 0.2,
      max_range_m: 10,
      depth_optical_offset: [0, 0, 0],
      color_optical_offset: [0, -0.015, 0],
    },
    hardware: {
      camera_count: 3,
      imu: true,
      depth_source:
        "Depth = stereo matching từ IR Left + IR Right (Global Shutter) + IR projector — không phải một camera đơn",
      components: [
        { key: "ir_left", label: "IR Left Camera", count: 1, kind: "ir_camera", shutter: "global", role: "Stereo IR trái — dùng tính depth" },
        { key: "ir_projector", label: "IR Projector", count: 1, kind: "emitter", role: "Chiếu họa tiết IR tăng chất lượng đo sâu" },
        { key: "ir_right", label: "IR Right Camera", count: 1, kind: "ir_camera", shutter: "global", role: "Stereo IR phải — dùng tính depth" },
        { key: "rgb", label: "RGB Camera", count: 1, kind: "color_camera", role: "Ảnh màu (căn chỉnh được với depth)" },
        { key: "imu", label: "IMU (6DoF)", count: 1, kind: "imu", role: "Gia tốc kế + con quay hồi chuyển" },
      ],
    },
    depth_stream: {
      format: "Z16",
      width: 848,
      height: 480,
      fps: 30,
      min_depth_m: 0.2,
      max_depth_m: 10,
      preview_endpoint: "/api/sensors/d435i/depth",
    },
    color_stream: {
      format: "BGR8",
      width: 1280,
      height: 720,
      fps: 30,
      preview_endpoint: "/api/sensors/d435i/color",
    },
    mount: {
      parent_link: "torso_link",
      child_link: "d435_link",
      xyz: [0.0576235, 0.01753, 0.41987],
      rpy: [0, 0.8307767239493009, 0],
    },
  },
  merged_fov: {
    description: "Combined FOV of LIVOX-MID360 + Intel D435i",
    horizontal_fov_deg: 360,
    vertical_fov_deg: 59,
  },
};