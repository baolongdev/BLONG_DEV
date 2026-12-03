/** Single carton / bin marker slot. */
export const MARKER_ID = "carton"

export const MARKER_LABEL = "Carton"
export const MARKER_LABEL_VI = "Thùng"

/** @deprecated use MARKER_ID — kept for any residual face-based callers */
export const FACE_IDS = [MARKER_ID]

export const FACE_LABELS = {
  [MARKER_ID]: MARKER_LABEL,
}

export const FACE_LABELS_VI = {
  [MARKER_ID]: MARKER_LABEL_VI,
}

export const FACE_NUMBERS = {
  [MARKER_ID]: 1,
}

export const FACE_HINTS = {
  [MARKER_ID]: "Ảnh pattern dán / in trên thùng",
}

export const DEFAULT_MARKER_SIZE_M = 0.15
export const DEFAULT_FOV_DEG = 60
export const DEFAULT_TAG_PIXELS = 512

/**
 * Camera calibration for PnP.
 * - mode "fov": derive fx=fy from horizontal FOV; principal from ratios
 * - mode "intrinsics": fx,fy,cx,cy at calibWidth×calibHeight (scaled to frame)
 * distCoeffs: OpenCV [k1, k2, p1, p2, k3]
 */
export const DEFAULT_CAMERA_CALIB = {
  mode: "fov",
  fovDeg: DEFAULT_FOV_DEG,
  cxRatio: 0.5,
  cyRatio: 0.5,
  /** Reference resolution for manual intrinsics (pixels). */
  calibWidth: 1280,
  calibHeight: 720,
  fx: 1108.5,
  fy: 1108.5,
  cx: 640,
  cy: 360,
  distCoeffs: [0, 0, 0, 0, 0],
}

/**
 * Intel RealSense D435i RGB camera calibration (1280x720).
 * Obtained from device intrinsics via pyrealsense2.
 */
export const D435I_CAMERA_CALIB = {
  mode: "intrinsics",
  fovDeg: 70.4,
  cxRatio: 619.34 / 1280,
  cyRatio: 378.29 / 720,
  calibWidth: 1280,
  calibHeight: 720,
  fx: 907.92,
  fy: 907.79,
  cx: 619.34,
  cy: 378.29,
  distCoeffs: [0, 0, 0, 0, 0],
}

export const DEFAULT_TRACKER_OPTIONS = {
  nFeatures: 1500,
  scaleFactor: 1.2,
  nLevels: 8,
  ratioThresh: 0.75,
  minMatches: 15,
  minInliers: 12,
  ransacReprojThreshold: 3.0,
  /** Best score must beat 2nd by this factor (anti mix-up when multi-marker). */
  scoreMargin: 1.25,
  /** Absolute min inlier score to accept. */
  minScore: 12,
  markerLengthM: DEFAULT_MARKER_SIZE_M,
  /** @deprecated prefer cameraCalib.fovDeg — kept in sync for setOptions */
  fovDeg: DEFAULT_FOV_DEG,
  axisLengthM: 0.08,
  /** Độ sâu box 3D extrude từ bbox detect, đi vào sau tag (m). */
  boxDepthM: 0.15,
  voteWindow: 7,
  minVotes: 4,
  cameraCalib: {
    ...DEFAULT_CAMERA_CALIB,
    distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
  },
}

/** UI chỉnh độ sâu box theo cm. */
export const BOX_DEPTH_STEP_CM = 1
export const BOX_DEPTH_MAX_CM = 200

/** Bump key so old 6-face libraries are not mixed with single-marker mode. */
export const STORAGE_KEY = "image-marker-library-v4"
export const CALIB_STORAGE_KEY = "image-marker-camera-calib-v1"
