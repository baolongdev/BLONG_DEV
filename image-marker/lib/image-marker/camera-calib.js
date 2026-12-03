/**
 * Camera calibration helpers: fit FOV/fx from known distance,
 * import/export OpenCV-style matrices, normalize payloads.
 */

import { DEFAULT_CAMERA_CALIB } from "./constants"
import {
  fovFromFx,
  fxFromFov,
  normalizeDistCoeffs,
  resolveCameraCalib,
} from "./math"

/**
 * Scale focal length so measured distance matches true distance.
 * PnP distance scales ~linearly with fx for a given image size of the marker.
 *
 * f_new = f_old * (Z_true / Z_meas)
 *
 * @param {object} args
 * @param {number} args.frameW
 * @param {number} args.frameH
 * @param {object} args.calib current cameraCalib
 * @param {number[]} args.measuredTvec [tx,ty,tz] meters from last detect
 * @param {number} args.trueDistanceM measured with tape (camera → marker)
 * @param {"distance"|"z"} [args.metric="distance"] use ‖t‖ or |tz|
 * @returns {{ cameraCalib: object, meta: object }}
 */
export function fitCalibFromKnownDistance({
  frameW,
  frameH,
  calib,
  measuredTvec,
  trueDistanceM,
  metric = "distance",
}) {
  const trueD = Number(trueDistanceM)
  if (!Number.isFinite(trueD) || trueD <= 0.01) {
    throw new Error("Khoảng cách thật phải > 0.01 m")
  }
  if (!measuredTvec || measuredTvec.length < 3) {
    throw new Error("Chưa có detection — Start tracking và nhìn thấy marker trước")
  }
  const [tx, ty, tz] = measuredTvec.map(Number)
  const measured =
    metric === "z"
      ? Math.abs(tz)
      : Math.hypot(tx, ty, tz)
  if (!Number.isFinite(measured) || measured < 0.01) {
    throw new Error("Khoảng cách đo được không hợp lệ")
  }

  const w = frameW > 0 ? frameW : Number(calib.calibWidth) || 1280
  const h = frameH > 0 ? frameH : Number(calib.calibHeight) || 720
  const resolved = resolveCameraCalib(w, h, calib)
  const scale = trueD / measured
  const fxNew = resolved.meta.fx * scale
  const fyNew = resolved.meta.fy * scale
  const fovNew = fovFromFx(w, fxNew)

  const next = {
    ...DEFAULT_CAMERA_CALIB,
    ...calib,
    mode: "intrinsics",
    calibWidth: w,
    calibHeight: h,
    fx: round(fxNew, 3),
    fy: round(fyNew, 3),
    cx: round(resolved.meta.cx, 3),
    cy: round(resolved.meta.cy, 3),
    fovDeg: round(fovNew ?? calib.fovDeg ?? 60, 2),
    distCoeffs: normalizeDistCoeffs(calib.distCoeffs),
  }

  return {
    cameraCalib: next,
    meta: {
      measuredM: measured,
      trueDistanceM: trueD,
      scale,
      metric,
      before: {
        fx: resolved.meta.fx,
        fy: resolved.meta.fy,
        fovDeg: resolved.meta.fovDeg,
      },
      after: {
        fx: next.fx,
        fy: next.fy,
        fovDeg: next.fovDeg,
      },
    },
  }
}

/**
 * Fit horizontal FOV only (keeps mode=fov), same scale rule.
 */
export function fitFovFromKnownDistance(args) {
  const { cameraCalib, meta } = fitCalibFromKnownDistance(args)
  const next = {
    ...cameraCalib,
    mode: "fov",
    fovDeg: meta.after.fovDeg,
    // keep principal ratios from previous if present
    cxRatio:
      args.calib?.cxRatio != null
        ? args.calib.cxRatio
        : DEFAULT_CAMERA_CALIB.cxRatio,
    cyRatio:
      args.calib?.cyRatio != null
        ? args.calib.cyRatio
        : DEFAULT_CAMERA_CALIB.cyRatio,
  }
  return { cameraCalib: next, meta: { ...meta, mode: "fov" } }
}

/**
 * Parse user paste / JSON file into cameraCalib.
 * Accepts several common shapes:
 * - App format: { mode, fovDeg, fx, fy, cx, cy, calibWidth, calibHeight, distCoeffs }
 * - Flat: { fx, fy, cx, cy, width, height, k1..k3 or dist / distCoeffs }
 * - OpenCV JSON: { camera_matrix: { data: [9] }, dist_coeffs|distortion_coefficients: { data }, image_width, image_height }
 * - Raw 3x3 nested array for K
 */
export function parseCameraCalibInput(raw) {
  let obj = raw
  if (typeof raw === "string") {
    const text = raw.trim()
    if (!text) throw new Error("Chuỗi calib rỗng")
    // Try JSON first
    try {
      obj = JSON.parse(text)
    } catch {
      // Try whitespace / comma separated 9 numbers (row-major K) + optional dist
      const nums = text
        .split(/[\s,;]+/)
        .map(Number)
        .filter((n) => Number.isFinite(n))
      if (nums.length >= 9) {
        obj = {
          fx: nums[0],
          fy: nums[4],
          cx: nums[2],
          cy: nums[5],
          distCoeffs: nums.slice(9, 14),
        }
      } else {
        throw new Error("Không parse được JSON / ma trận K")
      }
    }
  }

  if (!obj || typeof obj !== "object") {
    throw new Error("Calib phải là object JSON")
  }

  // OpenCV nested matrix
  const Kdata =
    flattenMatrixData(obj.camera_matrix) ||
    flattenMatrixData(obj.cameraMatrix) ||
    flattenMatrixData(obj.K) ||
    (Array.isArray(obj.camera_matrix) ? obj.camera_matrix.flat(2) : null) ||
    (Array.isArray(obj.K) ? obj.K.flat(2) : null)

  let fx = num(obj.fx)
  let fy = num(obj.fy)
  let cx = num(obj.cx)
  let cy = num(obj.cy)

  if (Kdata && Kdata.length >= 9) {
    fx = Kdata[0]
    fy = Kdata[4]
    cx = Kdata[2]
    cy = Kdata[5]
  }

  const distSrc =
    obj.distCoeffs ||
    obj.dist ||
    obj.D ||
    flattenMatrixData(obj.distortion_coefficients) ||
    flattenMatrixData(obj.dist_coeffs) ||
    flattenMatrixData(obj.distortionCoefficients)

  const width =
    num(obj.calibWidth) ||
    num(obj.image_width) ||
    num(obj.imageWidth) ||
    num(obj.width) ||
    DEFAULT_CAMERA_CALIB.calibWidth
  const height =
    num(obj.calibHeight) ||
    num(obj.image_height) ||
    num(obj.imageHeight) ||
    num(obj.height) ||
    DEFAULT_CAMERA_CALIB.calibHeight

  const hasIntrinsics =
    Number.isFinite(fx) &&
    fx > 0 &&
    Number.isFinite(fy) &&
    fy > 0 &&
    Number.isFinite(cx) &&
    Number.isFinite(cy)

  if (hasIntrinsics) {
    const fovDeg =
      num(obj.fovDeg) || fovFromFx(width, fx) || DEFAULT_CAMERA_CALIB.fovDeg
    return {
      ...DEFAULT_CAMERA_CALIB,
      mode: "intrinsics",
      fx: round(fx, 4),
      fy: round(fy, 4),
      cx: round(cx, 4),
      cy: round(cy, 4),
      calibWidth: width,
      calibHeight: height,
      fovDeg: round(fovDeg, 2),
      distCoeffs: normalizeDistCoeffs(distSrc),
      cxRatio: cx / width,
      cyRatio: cy / height,
    }
  }

  // FOV-only import
  if (num(obj.fovDeg) > 0) {
    return {
      ...DEFAULT_CAMERA_CALIB,
      mode: obj.mode === "intrinsics" ? "intrinsics" : "fov",
      fovDeg: num(obj.fovDeg),
      cxRatio: clamp01(num(obj.cxRatio) ?? 0.5),
      cyRatio: clamp01(num(obj.cyRatio) ?? 0.5),
      distCoeffs: normalizeDistCoeffs(distSrc ?? obj.distCoeffs),
      calibWidth: width,
      calibHeight: height,
    }
  }

  throw new Error(
    "Thiếu fx/fy/cx/cy hoặc camera_matrix / fovDeg trong dữ liệu import"
  )
}

/** Export app-friendly JSON (+ OpenCV-ish fields). */
export function exportCameraCalib(calib, frameSize) {
  const w = frameSize?.w > 0 ? frameSize.w : calib.calibWidth
  const h = frameSize?.h > 0 ? frameSize.h : calib.calibHeight
  const { K, dist, meta } = resolveCameraCalib(w, h, calib)
  return {
    mode: calib.mode || "fov",
    fovDeg: meta.fovDeg,
    calibWidth: w,
    calibHeight: h,
    fx: meta.fx,
    fy: meta.fy,
    cx: meta.cx,
    cy: meta.cy,
    distCoeffs: dist,
    camera_matrix: {
      rows: 3,
      cols: 3,
      data: K,
    },
    distortion_coefficients: {
      rows: dist.length,
      cols: 1,
      data: dist,
    },
    image_width: w,
    image_height: h,
  }
}

export function cloneCameraCalib(calib = DEFAULT_CAMERA_CALIB) {
  return {
    ...DEFAULT_CAMERA_CALIB,
    ...calib,
    distCoeffs: normalizeDistCoeffs(calib.distCoeffs),
  }
}

/** Build intrinsics at a given FOV + frame size (centered principal). */
export function intrinsicsFromFov(width, height, fovDeg) {
  const fx = fxFromFov(width, fovDeg) ?? width
  return {
    mode: "intrinsics",
    fovDeg,
    calibWidth: width,
    calibHeight: height,
    fx: round(fx, 3),
    fy: round(fx, 3),
    cx: round(width / 2, 3),
    cy: round(height / 2, 3),
    cxRatio: 0.5,
    cyRatio: 0.5,
    distCoeffs: [0, 0, 0, 0, 0],
  }
}

function flattenMatrixData(m) {
  if (!m) return null
  if (Array.isArray(m)) return m.flat(Infinity).map(Number)
  if (Array.isArray(m.data)) return m.data.map(Number)
  return null
}

function num(v) {
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function round(v, d) {
  const p = 10 ** d
  return Math.round(v * p) / p
}

function clamp01(v) {
  if (!Number.isFinite(v)) return 0.5
  return Math.min(0.99, Math.max(0.01, v))
}
