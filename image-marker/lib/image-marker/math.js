/**
 * Build a pinhole camera matrix from image size + horizontal FOV.
 * @returns {number[]} length-9 row-major 3x3
 */
export function createCameraMatrix(width, height, fovDeg = 60) {
  const f = width / (2 * Math.tan(((fovDeg * Math.PI) / 180) / 2))
  const cx = width / 2
  const cy = height / 2
  return [f, 0, cx, 0, f, cy, 0, 0, 1]
}

/**
 * Horizontal FOV (deg) implied by fx and image width.
 */
export function fovFromFx(width, fx) {
  if (!width || !fx || fx <= 0) return null
  return ((2 * Math.atan(width / (2 * fx))) * 180) / Math.PI
}

/**
 * fx implied by horizontal FOV and image width.
 */
export function fxFromFov(width, fovDeg) {
  if (!width || !fovDeg || fovDeg <= 0) return null
  return width / (2 * Math.tan(((fovDeg * Math.PI) / 180) / 2))
}

/**
 * Resolve full camera matrix for the current frame size.
 *
 * Modes:
 * - `fov`: fx=fy from horizontal FOV; principal point from cxRatio/cyRatio
 * - `intrinsics`: use fx,fy,cx,cy calibrated at calibWidth×calibHeight, scaled to frame
 *
 * @param {number} frameW
 * @param {number} frameH
 * @param {object} [calib] camera calib options (see DEFAULT_CAMERA_CALIB)
 * @returns {{ K: number[], dist: number[], meta: object }}
 */
export function resolveCameraCalib(frameW, frameH, calib = {}) {
  const mode = calib.mode === "intrinsics" ? "intrinsics" : "fov"
  const dist = normalizeDistCoeffs(calib.distCoeffs)

  if (mode === "intrinsics") {
    const refW = Number(calib.calibWidth) || frameW
    const refH = Number(calib.calibHeight) || frameH
    const sx = frameW / refW
    const sy = frameH / refH
    // Prefer anisotropic scale for fx/fy; average for skew-free safety on cx/cy
    let fx = Number(calib.fx)
    let fy = Number(calib.fy)
    let cx = Number(calib.cx)
    let cy = Number(calib.cy)
    if (!Number.isFinite(fx) || fx <= 0) {
      fx = fxFromFov(refW, calib.fovDeg ?? 60) ?? refW
    }
    if (!Number.isFinite(fy) || fy <= 0) fy = fx
    if (!Number.isFinite(cx)) cx = refW / 2
    if (!Number.isFinite(cy)) cy = refH / 2
    fx *= sx
    fy *= sy
    cx *= sx
    cy *= sy
    return {
      K: [fx, 0, cx, 0, fy, cy, 0, 0, 1],
      dist,
      meta: {
        mode,
        fx,
        fy,
        cx,
        cy,
        fovDeg: fovFromFx(frameW, fx),
        frameW,
        frameH,
      },
    }
  }

  // FOV mode
  const fovDeg = Number(calib.fovDeg) > 0 ? Number(calib.fovDeg) : 60
  const cxRatio =
    Number.isFinite(Number(calib.cxRatio)) ? Number(calib.cxRatio) : 0.5
  const cyRatio =
    Number.isFinite(Number(calib.cyRatio)) ? Number(calib.cyRatio) : 0.5
  const fx = fxFromFov(frameW, fovDeg) ?? frameW
  const fy = fx // square pixels assumption
  const cx = frameW * cxRatio
  const cy = frameH * cyRatio
  return {
    K: [fx, 0, cx, 0, fy, cy, 0, 0, 1],
    dist,
    meta: { mode, fx, fy, cx, cy, fovDeg, frameW, frameH },
  }
}

/** @param {unknown} raw */
export function normalizeDistCoeffs(raw) {
  const zeros = [0, 0, 0, 0, 0]
  if (!Array.isArray(raw)) return zeros
  const out = zeros.slice()
  for (let i = 0; i < 5; i++) {
    const v = Number(raw[i])
    out[i] = Number.isFinite(v) ? v : 0
  }
  return out
}

/**
 * Object-space corners of a planar marker centered at origin, Z=0.
 * Convention AprilTag/OpenCV: X phải · Y XUỐNG · Z vuông góc mặt tag.
 * Khớp trực tiếp pixel ảnh template (y tăng xuống) — tag đối diện camera
 * thì R ≈ identity, roll/pitch/yaw ≈ 0.
 * Order: TL, TR, BR, BL.
 */
export function markerObjectCorners(widthM, heightM) {
  const hw = widthM / 2
  const hh = heightM / 2
  return [
    [-hw, -hh, 0], // TL
    [hw, -hh, 0], // TR
    [hw, hh, 0], // BR
    [-hw, hh, 0], // BL
  ]
}

/**
 * Rotation matrix (row-major 9) → Euler roll/pitch/yaw (degrees), ZYX.
 * roll = quanh X, pitch = quanh Y, yaw = quanh Z (hệ camera OpenCV).
 */
export function rotationToEulerDeg(m) {
  const deg = 180 / Math.PI
  const sy = Math.hypot(m[0], m[3])
  if (sy > 1e-6) {
    return {
      rollDeg: Math.atan2(m[7], m[8]) * deg,
      pitchDeg: Math.atan2(-m[6], sy) * deg,
      yawDeg: Math.atan2(m[3], m[0]) * deg,
    }
  }
  // Gimbal lock
  return {
    rollDeg: Math.atan2(-m[5], m[4]) * deg,
    pitchDeg: Math.atan2(-m[6], sy) * deg,
    yawDeg: 0,
  }
}

export function distanceMeters(tvec) {
  if (!tvec || tvec.length < 3) return null
  const [x, y, z] = tvec
  return Math.sqrt(x * x + y * y + z * z)
}

export function formatMeters(v, digits = 3) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${v.toFixed(digits)} m`
}
