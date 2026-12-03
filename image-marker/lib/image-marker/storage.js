import {
  CALIB_STORAGE_KEY,
  DEFAULT_CAMERA_CALIB,
  STORAGE_KEY,
} from "./constants"
import { normalizeDistCoeffs } from "./math"

/**
 * @typedef {{ id: string, name: string, dataUrl: string, widthM: number, heightM: number }} StoredMarker
 */

/** @returns {StoredMarker[]} */
export function loadMarkersFromStorage() {
  if (typeof window === "undefined") return []
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter(
      (m) => m && typeof m.id === "string" && typeof m.dataUrl === "string"
    )
  } catch {
    return []
  }
}

/** @param {StoredMarker[]} markers */
export function saveMarkersToStorage(markers) {
  if (typeof window === "undefined") return
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(markers))
  } catch (err) {
    console.warn("[image-marker] save markers failed:", err)
  }
}

export function clearMarkersStorage() {
  if (typeof window === "undefined") return
  localStorage.removeItem(STORAGE_KEY)
}

/**
 * @returns {typeof DEFAULT_CAMERA_CALIB}
 */
export function loadCameraCalibFromStorage() {
  if (typeof window === "undefined") {
    return {
      ...DEFAULT_CAMERA_CALIB,
      distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
    }
  }
  try {
    const raw = localStorage.getItem(CALIB_STORAGE_KEY)
    if (!raw) {
      return {
        ...DEFAULT_CAMERA_CALIB,
        distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
      }
    }
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== "object") {
      return {
        ...DEFAULT_CAMERA_CALIB,
        distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
      }
    }
    return {
      ...DEFAULT_CAMERA_CALIB,
      ...parsed,
      mode: parsed.mode === "intrinsics" ? "intrinsics" : "fov",
      distCoeffs: normalizeDistCoeffs(
        parsed.distCoeffs ?? DEFAULT_CAMERA_CALIB.distCoeffs
      ),
    }
  } catch {
    return {
      ...DEFAULT_CAMERA_CALIB,
      distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
    }
  }
}

/** @param {Partial<typeof DEFAULT_CAMERA_CALIB>} calib */
export function saveCameraCalibToStorage(calib) {
  if (typeof window === "undefined") return
  try {
    const payload = {
      ...DEFAULT_CAMERA_CALIB,
      ...calib,
      distCoeffs: normalizeDistCoeffs(
        calib?.distCoeffs ?? DEFAULT_CAMERA_CALIB.distCoeffs
      ),
    }
    localStorage.setItem(CALIB_STORAGE_KEY, JSON.stringify(payload))
  } catch (err) {
    console.warn("[image-marker] save camera calib failed:", err)
  }
}

export function clearCameraCalibStorage() {
  if (typeof window === "undefined") return
  localStorage.removeItem(CALIB_STORAGE_KEY)
}
