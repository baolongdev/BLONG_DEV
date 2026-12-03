/**
 * OpenCV.js ArUco / AprilTag bindings + generate/detect helpers.
 */

/**
 * @param {any} cv
 * @returns {{ dictionary: any, dictType: number, family: string, dictName: string }}
 */
export function createAprilTagDictionary(cv) {
  if (!cv) throw new Error("OpenCV not loaded")

  const resolved = resolveDictType(cv)
  if (resolved == null) {
    throw new Error(
      "DICT_APRILTAG_36h11 not found. OpenCV build missing AprilTag dictionary."
    )
  }

  const { dictType, dictName } = resolved

  const getters = [
    () => cv.getPredefinedDictionary?.(dictType),
    () => cv.aruco?.getPredefinedDictionary?.(dictType),
    () => cv.aruco_Dictionary?.get?.(dictType),
    () => cv.aruco_Dictionary?.getPredefinedDictionary?.(dictType),
    () => (cv.aruco_Dictionary ? new cv.aruco_Dictionary(dictType) : null),
    () => (cv.Dictionary ? new cv.Dictionary(dictType) : null),
  ]

  let dictionary = null
  for (const g of getters) {
    try {
      const d = g()
      if (d) {
        dictionary = d
        break
      }
    } catch {
      /* next */
    }
  }

  if (!dictionary) {
    throw new Error("Could not construct AprilTag dictionary")
  }

  return {
    dictionary,
    dictType,
    family: "tag36h11",
    dictName,
  }
}

/**
 * @param {any} cv
 * @param {any} dictionary
 * @param {object} [opts]
 */
export function createAprilTagDetector(cv, dictionary, opts = {}) {
  const params = createDetectorParameters(cv, opts)

  try {
    if (typeof cv.aruco_ArucoDetector === "function") {
      const det =
        params != null
          ? new cv.aruco_ArucoDetector(dictionary, params)
          : new cv.aruco_ArucoDetector(dictionary)
      return { kind: "ArucoDetector", detector: det, params, dictionary }
    }
  } catch {
    /* fall through */
  }

  try {
    if (typeof cv.ArucoDetector === "function") {
      const det =
        params != null
          ? new cv.ArucoDetector(dictionary, params)
          : new cv.ArucoDetector(dictionary)
      return { kind: "ArucoDetector", detector: det, params, dictionary }
    }
  } catch {
    /* fall through */
  }

  if (typeof cv.detectMarkers === "function" || typeof cv.aruco?.detectMarkers === "function") {
    return {
      kind: "legacy",
      detector: null,
      params,
      dictionary,
      detectFn: cv.detectMarkers?.bind(cv) || cv.aruco.detectMarkers.bind(cv.aruco),
    }
  }

  throw new Error("No AprilTag detector API in this OpenCV.js build")
}

/**
 * Generate AprilTag PNG data URL.
 */
export function generateAprilTagDataUrl(
  cv,
  dictionary,
  tagId,
  sidePixels = 640,
  borderBits = 2
) {
  let lastErr = null
  const attemptFns = [
    (img) =>
      cv.generateImageMarker(dictionary, tagId, sidePixels, img, borderBits),
    (img) =>
      cv.aruco?.generateImageMarker?.(
        dictionary,
        tagId,
        sidePixels,
        img,
        borderBits
      ),
    (img) =>
      dictionary.generateImageMarker?.(tagId, sidePixels, img, borderBits),
    (img) => cv.drawMarker?.(dictionary, tagId, sidePixels, img, borderBits),
    (img) =>
      cv.aruco?.drawMarker?.(dictionary, tagId, sidePixels, img, borderBits),
    (img) => cv.generateImageMarker?.(dictionary, tagId, sidePixels, img),
  ]

  for (const fn of attemptFns) {
    const img = new cv.Mat()
    try {
      const ret = fn(img)
      if (ret === undefined || ret === true || ret === img || !img.empty()) {
        if (!img.empty() && img.rows > 0) {
          return matToDataUrl(cv, img)
        }
      }
    } catch (e) {
      lastErr = e
    }
    try {
      img.delete()
    } catch {
      /* ignore */
    }
  }

  throw new Error(
    `generateImageMarker failed id=${tagId}: ${lastErr?.message || lastErr}`
  )
}

/**
 * Composite printable sheet cell: AprilTag + big human label (outside tag).
 * Helps avoid sticking wrong face.
 */
export function composeLabeledTagDataUrl(
  tagDataUrl,
  { faceLabel, faceLabelVi, tagId, family, sizeM }
) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => {
      const pad = 24
      const labelH = 72
      const w = img.width + pad * 2
      const h = img.height + pad * 2 + labelH
      const canvas = document.createElement("canvas")
      canvas.width = w
      canvas.height = h
      const ctx = canvas.getContext("2d")
      ctx.fillStyle = "#ffffff"
      ctx.fillRect(0, 0, w, h)
      ctx.drawImage(img, pad, pad)
      ctx.fillStyle = "#0a0a0a"
      ctx.font = "700 28px system-ui, sans-serif"
      ctx.textAlign = "center"
      ctx.fillText(`ID ${tagId}  ·  ${faceLabel}`, w / 2, img.height + pad + 32)
      ctx.font = "500 14px system-ui, sans-serif"
      ctx.fillStyle = "#525252"
      ctx.fillText(
        `${faceLabelVi || ""}  ·  ${family}  ·  ${sizeM} m`,
        w / 2,
        img.height + pad + 54
      )
      resolve(canvas.toDataURL("image/png"))
    }
    img.onerror = () => reject(new Error("compose label failed"))
    img.src = tagDataUrl
  })
}

/**
 * Detect tags in gray Mat.
 * @returns {{ cornersList: number[][][], ids: number[], areas: number[] }}
 */
export function detectAprilTags(cv, handle, grayMat) {
  const corners = new cv.MatVector()
  const ids = new cv.Mat()
  const rejected = new cv.MatVector()

  try {
    if (handle.kind === "ArucoDetector" && handle.detector) {
      try {
        handle.detector.detectMarkers(grayMat, corners, ids, rejected)
      } catch {
        handle.detector.detectMarkers(grayMat, corners, ids)
      }
    } else if (handle.kind === "legacy" && handle.detectFn) {
      try {
        handle.detectFn(grayMat, handle.dictionary, corners, ids, handle.params)
      } catch {
        handle.detectFn(grayMat, handle.dictionary, corners, ids)
      }
    } else {
      throw new Error("Invalid detector handle")
    }

    const outIds = []
    const cornersList = []
    const areas = []

    if (!ids.empty() && ids.rows > 0) {
      for (let i = 0; i < ids.rows; i++) {
        // ids may be CV_32S column or row
        let tagId
        if (ids.type() === cv.CV_32S) {
          tagId = ids.intAt ? ids.intAt(i, 0) : ids.data32S[i]
        } else {
          tagId = ids.data32S[i]
        }
        outIds.push(tagId)

        const cmat = corners.get(i)
        const pts = readCornerMat(cmat)
        cornersList.push(pts)
        areas.push(quadArea(pts))
      }
    }

    return { cornersList, ids: outIds, areas }
  } finally {
    corners.delete()
    ids.delete()
    rejected.delete()
  }
}

/**
 * Round-trip: generate tag → detect on image → must equal expected id.
 * @returns {{ ok: boolean, detectedId: number | null, message: string }}
 */
export function verifyTagRoundTrip(cv, handle, dataUrl, expectedId) {
  return new Promise((resolve) => {
    const img = new Image()
    img.onload = () => {
      const canvas = document.createElement("canvas")
      canvas.width = img.naturalWidth || img.width
      canvas.height = img.naturalHeight || img.height
      const ctx = canvas.getContext("2d")
      ctx.drawImage(img, 0, 0)
      const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height)
      const src = cv.matFromImageData(imageData)
      const gray = new cv.Mat()
      try {
        cv.cvtColor(src, gray, cv.COLOR_RGBA2GRAY)
        const { ids } = detectAprilTags(cv, handle, gray)
        const detectedId = ids.length ? ids[0] : null
        const ok = detectedId === expectedId
        resolve({
          ok,
          detectedId,
          message: ok
            ? `OK · re-detect ID ${detectedId}`
            : `FAIL · expected ${expectedId}, got ${detectedId ?? "none"}`,
        })
      } catch (e) {
        resolve({
          ok: false,
          detectedId: null,
          message: e?.message || String(e),
        })
      } finally {
        src.delete()
        gray.delete()
      }
    }
    img.onerror = () =>
      resolve({ ok: false, detectedId: null, message: "image load failed" })
    img.src = dataUrl
  })
}

function matToDataUrl(cv, img) {
  let rgba = new cv.Mat()
  try {
    if (img.channels() === 1) cv.cvtColor(img, rgba, cv.COLOR_GRAY2RGBA)
    else if (img.channels() === 3) cv.cvtColor(img, rgba, cv.COLOR_RGB2RGBA)
    else if (img.channels() === 4) img.copyTo(rgba)
    else cv.cvtColor(img, rgba, cv.COLOR_GRAY2RGBA)

    const canvas = document.createElement("canvas")
    canvas.width = rgba.cols
    canvas.height = rgba.rows
    cv.imshow(canvas, rgba)
    return canvas.toDataURL("image/png")
  } finally {
    img.delete()
    rgba.delete()
  }
}

function readCornerMat(cmat) {
  const pts = []
  const data = cmat.data32F
  // Support 1x4 CV_32FC2 or 4x1 CV_32FC2
  for (let k = 0; k < 4; k++) {
    pts.push([data[k * 2], data[k * 2 + 1]])
  }
  return pts
}

function quadArea(pts) {
  // Shoelace
  let a = 0
  for (let i = 0; i < 4; i++) {
    const [x1, y1] = pts[i]
    const [x2, y2] = pts[(i + 1) % 4]
    a += x1 * y2 - x2 * y1
  }
  return Math.abs(a) / 2
}

function resolveDictType(cv) {
  const named = [
    ["DICT_APRILTAG_36h11", cv.DICT_APRILTAG_36h11],
    ["DICT_APRILTAG_36h11", cv.aruco?.DICT_APRILTAG_36h11],
    [
      "DICT_APRILTAG_36h11",
      cv.aruco_PredefinedDictionaryType?.DICT_APRILTAG_36h11,
    ],
  ]
  for (const [dictName, v] of named) {
    if (typeof v === "number") return { dictType: v, dictName }
  }
  for (const key of Object.keys(cv)) {
    if (key.includes("APRILTAG_36h11") || key === "DICT_APRILTAG_36h11") {
      const v = cv[key]
      if (typeof v === "number") return { dictType: v, dictName: key }
    }
  }
  return null
}

function createDetectorParameters(cv, opts) {
  let params = null
  try {
    if (typeof cv.aruco_DetectorParameters === "function") {
      params = new cv.aruco_DetectorParameters()
    } else if (typeof cv.DetectorParameters === "function") {
      params = new cv.DetectorParameters()
    } else if (cv.aruco?.DetectorParameters) {
      params = new cv.aruco.DetectorParameters()
    }
  } catch {
    params = null
  }

  if (!params || !opts) return params

  const assign = (key, value) => {
    if (value == null) return
    try {
      params[key] = value
    } catch {
      /* ignore */
    }
  }

  assign("adaptiveThreshWinSizeMin", opts.adaptiveThreshWinSizeMin)
  assign("adaptiveThreshWinSizeMax", opts.adaptiveThreshWinSizeMax)
  assign("adaptiveThreshWinSizeStep", opts.adaptiveThreshWinSizeStep)
  assign("adaptiveThreshConstant", opts.adaptiveThreshConstant)
  assign("minMarkerPerimeterRate", opts.minMarkerPerimeterRate)
  assign("maxMarkerPerimeterRate", opts.maxMarkerPerimeterRate)
  assign("polygonalApproxAccuracyRate", opts.polygonalApproxAccuracyRate)
  assign("minCornerDistanceRate", opts.minCornerDistanceRate)
  assign("minDistanceToBorder", opts.minDistanceToBorder)
  assign("cornerRefinementMethod", opts.cornerRefinementMethod)
  assign("cornerRefinementWinSize", opts.cornerRefinementWinSize)
  assign("cornerRefinementMaxIterations", opts.cornerRefinementMaxIterations)
  assign("cornerRefinementMinAccuracy", opts.cornerRefinementMinAccuracy)
  assign("errorCorrectionRate", opts.errorCorrectionRate)

  return params
}

export function debugOpenCvArucoKeys(cv) {
  return Object.keys(cv)
    .filter((k) => /aruco|april|dict_|marker|dictionary|detector/i.test(k))
    .sort()
}
