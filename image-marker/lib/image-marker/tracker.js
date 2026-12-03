import { DEFAULT_TRACKER_OPTIONS } from "./constants"
import {
  markerObjectCorners,
  resolveCameraCalib,
  rotationToEulerDeg,
} from "./math"
import { IdStabilityFilter } from "./id-stability"

/**
 * Image Marker tracker — ORB + Homography + PnP (no AprilTag).
 *
 * Register textured template images with physical size, then detect on frames.
 */
export class ImageMarkerTracker {
  /**
   * @param {any} cv OpenCV.js module
   * @param {Partial<typeof DEFAULT_TRACKER_OPTIONS>} [options]
   */
  constructor(cv, options = {}) {
    this.cv = cv
    const baseCalib = {
      ...DEFAULT_TRACKER_OPTIONS.cameraCalib,
      ...(options.cameraCalib || {}),
      distCoeffs: [
        ...(options.cameraCalib?.distCoeffs ??
          DEFAULT_TRACKER_OPTIONS.cameraCalib.distCoeffs),
      ],
    }
    this.options = {
      ...DEFAULT_TRACKER_OPTIONS,
      ...options,
      cameraCalib: baseCalib,
      fovDeg: baseCalib.fovDeg ?? options.fovDeg ?? DEFAULT_TRACKER_OPTIONS.fovDeg,
    }
    /** @type {Map<string, any>} */
    this.markers = new Map()
    this.orb = new cv.ORB(this.options.nFeatures)
    this.matcher = new cv.BFMatcher(cv.NORM_HAMMING, false)
    this.idFilter = new IdStabilityFilter({
      window: this.options.voteWindow,
      minVotes: this.options.minVotes,
    })
  }

  setOptions(partial) {
    const next = { ...this.options, ...partial }
    // Deep-merge camera calib so partial patches don't wipe distCoeffs/mode
    if (partial.cameraCalib) {
      next.cameraCalib = {
        ...this.options.cameraCalib,
        ...partial.cameraCalib,
        distCoeffs:
          partial.cameraCalib.distCoeffs != null
            ? [...partial.cameraCalib.distCoeffs]
            : [...(this.options.cameraCalib?.distCoeffs || [0, 0, 0, 0, 0])],
      }
      // Keep legacy fovDeg in sync
      if (next.cameraCalib.fovDeg != null) {
        next.fovDeg = next.cameraCalib.fovDeg
      }
    } else if (partial.fovDeg != null && next.cameraCalib) {
      next.cameraCalib = {
        ...next.cameraCalib,
        fovDeg: partial.fovDeg,
      }
    }
    this.options = next
    if (partial.nFeatures != null) {
      this.orb.delete()
      this.orb = new this.cv.ORB(this.options.nFeatures)
    }
    if (partial.voteWindow != null || partial.minVotes != null) {
      this.idFilter = new IdStabilityFilter({
        window: this.options.voteWindow,
        minVotes: this.options.minVotes,
      })
    }
  }

  /**
   * Register a marker from HTMLImageElement, HTMLCanvasElement, or ImageData.
   * @param {{ id: string, name?: string, image: CanvasImageSource | ImageData, widthM: number, heightM: number }} spec
   */
  registerMarker(spec) {
    const { cv } = this
    const { id, name = id, image, widthM, heightM } = spec

    this.unregisterMarker(id)

    const src = this._toMat(image)
    const gray = new cv.Mat()
    if (src.channels() === 1) {
      src.copyTo(gray)
    } else if (src.channels() === 4) {
      cv.cvtColor(src, gray, cv.COLOR_RGBA2GRAY)
    } else {
      cv.cvtColor(src, gray, cv.COLOR_RGB2GRAY)
    }
    src.delete()

    const keypoints = new cv.KeyPointVector()
    const descriptors = new cv.Mat()
    const mask = new cv.Mat()
    this.orb.detectAndCompute(gray, mask, keypoints, descriptors)
    mask.delete()

    if (descriptors.empty() || keypoints.size() < 8) {
      keypoints.delete()
      descriptors.delete()
      gray.delete()
      throw new Error(
        `Marker "${id}" has too few ORB features. Use a high-contrast textured image.`
      )
    }

    const kpXY = []
    for (let i = 0; i < keypoints.size(); i++) {
      const p = keypoints.get(i).pt
      kpXY.push(p.x, p.y)
    }

    // Kích thước thật của tag lấy theo tỉ lệ ảnh (như AprilTag biết size
    // thật): widthM = cạnh ngang do user nhập, heightM suy từ aspect ratio
    // của ảnh template — tránh méo object points khi ảnh không vuông.
    const realWidthM = widthM
    const realHeightM =
      heightM && Math.abs(heightM / widthM - gray.rows / gray.cols) < 0.01
        ? heightM
        : widthM * (gray.rows / gray.cols)

    this.markers.set(id, {
      id,
      name,
      widthM: realWidthM,
      heightM: realHeightM,
      gray,
      keypoints,
      descriptors,
      kpXY,
      cols: gray.cols,
      rows: gray.rows,
    })

    return {
      id,
      name,
      keypointCount: keypoints.size(),
      widthM: realWidthM,
      heightM: realHeightM,
    }
  }

  unregisterMarker(id) {
    const m = this.markers.get(id)
    if (!m) return
    m.gray?.delete()
    m.keypoints?.delete()
    m.descriptors?.delete()
    this.markers.delete(id)
  }

  clearMarkers() {
    for (const id of [...this.markers.keys()]) {
      this.unregisterMarker(id)
    }
  }

  listMarkers() {
    return [...this.markers.values()].map((m) => ({
      id: m.id,
      name: m.name,
      keypointCount: m.keypoints.size(),
      widthM: m.widthM,
      heightM: m.heightM,
    }))
  }

  /**
   * Detect best matching image marker in a frame.
   * @param {HTMLCanvasElement | HTMLVideoElement | ImageData} frame
   * @param {{ forceId?: string | null }} [opts]
   */
  detect(frame, opts = {}) {
    const { cv } = this
    if (this.markers.size === 0) return null

    const src = this._toMat(frame)
    const gray = new cv.Mat()
    if (src.channels() === 1) {
      src.copyTo(gray)
    } else if (src.channels() === 4) {
      cv.cvtColor(src, gray, cv.COLOR_RGBA2GRAY)
    } else {
      cv.cvtColor(src, gray, cv.COLOR_RGB2GRAY)
    }
    src.delete()

    const frameKp = new cv.KeyPointVector()
    const frameDes = new cv.Mat()
    const mask = new cv.Mat()
    this.orb.detectAndCompute(gray, mask, frameKp, frameDes)
    mask.delete()

    if (frameDes.empty() || frameKp.size() < 8) {
      frameKp.delete()
      frameDes.delete()
      gray.delete()
      return null
    }

    const candidates = opts.forceId
      ? [this.markers.get(opts.forceId)].filter(Boolean)
      : [...this.markers.values()]

    /** @type {any[]} */
    const ranked = []
    for (const marker of candidates) {
      const result = this._matchMarker(
        marker,
        frameKp,
        frameDes,
        gray.cols,
        gray.rows
      )
      if (!result) continue
      ranked.push(result)
    }

    ranked.sort((a, b) => b.inliers - a.inliers || b.matches - a.matches)

    frameKp.delete()
    frameDes.delete()
    gray.delete()

    let best = null
    if (ranked.length) {
      const top = ranked[0]
      const second = ranked[1]
      const marginOk =
        !second ||
        top.inliers >= second.inliers * (this.options.scoreMargin || 1.25)
      const scoreOk = top.inliers >= (this.options.minScore || this.options.minInliers)
      if (scoreOk && marginOk) {
        best = top
      }
    }

    // Temporal vote on face id string (hash to number for filter)
    const rawKey = best?.id ?? null
    const rawNum = rawKey != null ? hashId(rawKey) : null
    const vote = this.idFilter.push(rawNum)

    if (vote.tagId == null) return null

    // Map voted hash back to marker id
    let stableId = null
    for (const m of this.markers.values()) {
      if (hashId(m.id) === vote.tagId) {
        stableId = m.id
        break
      }
    }
    if (!stableId) return null

    // Prefer current-frame geometry for voted id
    const stableDet =
      ranked.find((r) => r.id === stableId) ||
      (best?.id === stableId ? best : null)

    if (!stableDet) {
      return {
        id: stableId,
        name: this.markers.get(stableId)?.name || stableId,
        corners: null,
        matches: 0,
        inliers: 0,
        distanceM: null,
        tvec: null,
        rvec: null,
        euler: null,
        axes: null,
        box: null,
        stable: vote.stable,
        confidence: vote.confidence,
        rawId: rawKey,
        lost: true,
      }
    }

    return {
      ...stableDet,
      stable: vote.stable,
      confidence: vote.confidence,
      rawId: rawKey,
    }
  }

  /**
   * Draw detected pattern bbox, stats, and XYZ axes onto a 2D canvas context.
   * @param {CanvasRenderingContext2D} ctx
   * @param {any} detection
   * @param {{ showAxes?: boolean, showCorners?: boolean }} [style]
   */
  drawDetection(ctx, detection, style = {}) {
    if (!detection) return
    const { showAxes = true, showCorners = true } = style

    if (!detection.corners) {
      if (detection.lost) {
        ctx.save()
        ctx.fillStyle = "rgba(0,0,0,0.55)"
        ctx.fillRect(12, 12, 200, 36)
        ctx.fillStyle = "#fff"
        ctx.font = "12px ui-monospace, monospace"
        ctx.fillText(`LOCK ${detection.id} (lost)`, 24, 34)
        ctx.restore()
      }
      return
    }

    // Bbox pattern từ detect tracker
    const outline = detection.corners

    // Green overlay — thicker for visibility on camera feed
    const stroke = "#22c55e"
    const strokeOuter = "rgba(0,0,0,0.45)"
    const fill = "rgba(34, 197, 94, 0.14)"
    const ink = "rgba(6, 46, 20, 0.88)"
    const paper = "#ecfdf5"
    const muted = "#86efac"
    const axisX = "#ef4444"
    const axisY = "#22c55e"
    const axisZ = "#3b82f6"
    const lineW = 4
    const axisW = 3.5

    ctx.save()
    ctx.lineJoin = "round"
    ctx.lineCap = "round"

    const drawPoly = (pts, { fillPoly = false, width = lineW } = {}) => {
      if (!pts?.length) return
      ctx.lineWidth = width + 2.5
      ctx.strokeStyle = strokeOuter
      ctx.beginPath()
      ctx.moveTo(pts[0][0], pts[0][1])
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1])
      ctx.closePath()
      ctx.stroke()
      ctx.lineWidth = width
      ctx.strokeStyle = stroke
      if (fillPoly) {
        ctx.fillStyle = fill
        ctx.fill()
      }
      ctx.stroke()
    }

    // Box 3D bám bbox detect: front = chính outline detect (vẽ bằng drawPoly
    // bên dưới), ở đây chỉ vẽ 4 cạnh depth + mặt sau
    if (detection.box?.front?.length === 4 && detection.box?.back?.length === 4) {
      const { front, back } = detection.box
      const seg = (a, b, width) => {
        ctx.lineWidth = width + 2
        ctx.strokeStyle = strokeOuter
        ctx.beginPath()
        ctx.moveTo(a[0], a[1])
        ctx.lineTo(b[0], b[1])
        ctx.stroke()
        ctx.lineWidth = width
        ctx.strokeStyle = stroke
        ctx.beginPath()
        ctx.moveTo(a[0], a[1])
        ctx.lineTo(b[0], b[1])
        ctx.stroke()
      }
      // Mặt sau (nét đứt mảnh)
      ctx.setLineDash([6, 5])
      for (let i = 0; i < 4; i++) seg(back[i], back[(i + 1) % 4], 2)
      ctx.setLineDash([])
      // 4 cạnh depth nối từ 4 góc detect → mặt sau
      for (let i = 0; i < 4; i++) seg(front[i], back[i], lineW - 1)
    }

    // Detected pattern bbox = mặt trước box (fill nhẹ)
    drawPoly(outline, { fillPoly: true, width: lineW })

    if (showCorners) {
      const labels = ["TL", "TR", "BR", "BL"]
      outline.forEach((c, i) => {
        ctx.fillStyle = stroke
        ctx.strokeStyle = "#052e16"
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.arc(c[0], c[1], 5.5, 0, Math.PI * 2)
        ctx.fill()
        ctx.stroke()
        ctx.fillStyle = "#bbf7d0"
        ctx.font = "600 12px ui-monospace, monospace"
        ctx.fillText(labels[i], c[0] + 7, c[1] - 7)
      })
    }

    const cx = (outline[0][0] + outline[2][0]) / 2
    const cy = (outline[0][1] + outline[2][1]) / 2
    ctx.fillStyle = ink
    ctx.fillRect(cx - 72, cy - 26, 144, 34)
    ctx.strokeStyle = stroke
    ctx.lineWidth = 2
    ctx.strokeRect(cx - 72, cy - 26, 144, 34)
    ctx.fillStyle = paper
    ctx.font = "600 12px system-ui, sans-serif"
    ctx.textAlign = "center"
    const stab =
      detection.stable === false ? " ?" : detection.stable ? " ✓" : ""
    ctx.fillText(`${detection.name || detection.id}${stab}`, cx, cy - 6)
    ctx.font = "10px ui-monospace, monospace"
    ctx.fillStyle = muted
    const dist =
      detection.distanceM != null ? `${detection.distanceM.toFixed(2)} m` : "—"
    const conf =
      detection.confidence != null
        ? ` · ${(detection.confidence * 100).toFixed(0)}%`
        : ""
    ctx.fillText(`${detection.inliers} in · ${dist}${conf}`, cx, cy + 10)

    if (showAxes && detection.axes) {
      const o = detection.axes.origin
      const drawAxis = (p, color) => {
        ctx.lineWidth = axisW + 2
        ctx.strokeStyle = strokeOuter
        ctx.beginPath()
        ctx.moveTo(o[0], o[1])
        ctx.lineTo(p[0], p[1])
        ctx.stroke()
        ctx.strokeStyle = color
        ctx.lineWidth = axisW
        ctx.beginPath()
        ctx.moveTo(o[0], o[1])
        ctx.lineTo(p[0], p[1])
        ctx.stroke()
      }
      drawAxis(detection.axes.x, axisX)
      drawAxis(detection.axes.y, axisY)
      drawAxis(detection.axes.z, axisZ)
    }

    ctx.restore()
  }

  dispose() {
    this.clearMarkers()
    this.orb?.delete()
    this.matcher?.delete()
    this.orb = null
    this.matcher = null
    this.idFilter?.reset()
  }

  // ── internals ──────────────────────────────────────────────

  _toMat(image) {
    const { cv } = this
    if (image instanceof cv.Mat) return image.clone()

    if (typeof ImageData !== "undefined" && image instanceof ImageData) {
      return cv.matFromImageData(image)
    }

    // HTMLCanvasElement | HTMLVideoElement | HTMLImageElement
    const canvas = document.createElement("canvas")
    let w
    let h
    if (image instanceof HTMLVideoElement) {
      w = image.videoWidth
      h = image.videoHeight
    } else if (image instanceof HTMLImageElement) {
      w = image.naturalWidth || image.width
      h = image.naturalHeight || image.height
    } else {
      w = image.width
      h = image.height
    }
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    ctx.drawImage(image, 0, 0, w, h)
    const imageData = ctx.getImageData(0, 0, w, h)
    return cv.matFromImageData(imageData)
  }

  _matchMarker(marker, frameKp, frameDes, frameW, frameH) {
    const { cv } = this
    const knn = new cv.DMatchVectorVector()
    this.matcher.knnMatch(marker.descriptors, frameDes, knn, 2)

    const goodQueryIdx = []
    const goodTrainIdx = []

    for (let i = 0; i < knn.size(); i++) {
      const pair = knn.get(i)
      if (pair.size() < 2) continue
      const m = pair.get(0)
      const n = pair.get(1)
      if (m.distance < this.options.ratioThresh * n.distance) {
        goodQueryIdx.push(m.queryIdx)
        goodTrainIdx.push(m.trainIdx)
      }
    }
    knn.delete()

    if (goodQueryIdx.length < this.options.minMatches) return null

    const srcPts = []
    const dstPts = []
    for (let i = 0; i < goodQueryIdx.length; i++) {
      const qi = goodQueryIdx[i]
      const ti = goodTrainIdx[i]
      srcPts.push(marker.kpXY[qi * 2], marker.kpXY[qi * 2 + 1])
      const tp = frameKp.get(ti).pt
      dstPts.push(tp.x, tp.y)
    }

    const srcMat = cv.matFromArray(srcPts.length / 2, 1, cv.CV_32FC2, srcPts)
    const dstMat = cv.matFromArray(dstPts.length / 2, 1, cv.CV_32FC2, dstPts)
    const mask = new cv.Mat()
    const H = cv.findHomography(
      srcMat,
      dstMat,
      cv.RANSAC,
      this.options.ransacReprojThreshold,
      mask
    )

    let inliers = 0
    // Inlier ORB correspondences → PnP (template px → object m, tâm = gốc,
    // Y xuống như AprilTag/OpenCV)
    const objPnp = []
    const imgPnp = []
    if (!mask.empty()) {
      for (let i = 0; i < mask.rows; i++) {
        if (!mask.ucharAt(i, 0)) continue
        inliers++
        const qi = goodQueryIdx[i]
        objPnp.push(
          (marker.kpXY[qi * 2] / marker.cols - 0.5) * marker.widthM,
          (marker.kpXY[qi * 2 + 1] / marker.rows - 0.5) * marker.heightM,
          0
        )
        imgPnp.push(dstPts[i * 2], dstPts[i * 2 + 1])
      }
    }

    srcMat.delete()
    dstMat.delete()

    if (H.empty() || inliers < this.options.minInliers) {
      mask.delete()
      H.delete()
      return null
    }

    // Warp template corners → frame
    const tplCorners = cv.matFromArray(4, 1, cv.CV_32FC2, [
      0,
      0,
      marker.cols,
      0,
      marker.cols,
      marker.rows,
      0,
      marker.rows,
    ])
    const projected = new cv.Mat()
    cv.perspectiveTransform(tplCorners, projected, H)
    tplCorners.delete()
    H.delete()
    mask.delete()

    const corners = []
    const pdata = projected.data32F
    for (let i = 0; i < 4; i++) {
      corners.push([pdata[i * 2], pdata[i * 2 + 1]])
    }
    projected.delete()

    // Pose via PnP — như AprilTag: 4 góc + size thật + camera matrix.
    // Nhưng thay vì chỉ 4 góc warp từ homography (nhạy nhiễu), dùng TẤT CẢ
    // inlier ORB (object pts lấy từ pixel template × size thật) + RANSAC,
    // rồi refine. Ổn định hơn hẳn cho pattern ảnh.
    const calib = {
      ...(this.options.cameraCalib || {}),
      // legacy: if only top-level fovDeg set, still honor it
      fovDeg: this.options.cameraCalib?.fovDeg ?? this.options.fovDeg,
    }
    const { K, dist } = resolveCameraCalib(frameW, frameH, calib)
    const cameraMatrix = cv.matFromArray(3, 3, cv.CV_64F, K)
    const distCoeffs = cv.matFromArray(dist.length, 1, cv.CV_64F, dist)
    const rvec = new cv.Mat()
    const tvec = new cv.Mat()

    let pnpOk = false
    const nPnp = objPnp.length / 3
    const objectPoints = cv.matFromArray(nPnp, 1, cv.CV_32FC3, objPnp)
    const imagePoints = cv.matFromArray(nPnp, 1, cv.CV_32FC2, imgPnp)
    try {
      if (nPnp >= 6 && typeof cv.solvePnPRansac === "function") {
        const inlierIdx = new cv.Mat()
        pnpOk = cv.solvePnPRansac(
          objectPoints,
          imagePoints,
          cameraMatrix,
          distCoeffs,
          rvec,
          tvec,
          false,
          100, // iterations
          this.options.ransacReprojThreshold * 2,
          0.99,
          inlierIdx,
          cv.SOLVEPNP_ITERATIVE
        )
        inlierIdx.delete()
      }
      if (!pnpOk) {
        // Fallback: 4 góc warp — planar IPPE nếu có (chính xác hơn ITERATIVE
        // cho điểm đồng phẳng), như AprilTag dùng IPPE_SQUARE
        const obj4 = markerObjectCorners(marker.widthM, marker.heightM)
        const obj4Mat = cv.matFromArray(4, 1, cv.CV_32FC3, obj4.flat())
        const img4Mat = cv.matFromArray(4, 1, cv.CV_32FC2, corners.flat())
        pnpOk = cv.solvePnP(
          obj4Mat,
          img4Mat,
          cameraMatrix,
          distCoeffs,
          rvec,
          tvec,
          false,
          cv.SOLVEPNP_IPPE != null ? cv.SOLVEPNP_IPPE : cv.SOLVEPNP_ITERATIVE
        )
        obj4Mat.delete()
        img4Mat.delete()
      } else if (typeof cv.solvePnPRefineLM === "function") {
        cv.solvePnPRefineLM(
          objectPoints,
          imagePoints,
          cameraMatrix,
          distCoeffs,
          rvec,
          tvec
        )
      }
    } catch {
      pnpOk = false
    }
    objectPoints.delete()
    imagePoints.delete()

    let distanceM = null
    let tvecArr = null
    let rvecArr = null
    let euler = null
    let axes = null
    let box = null

    if (pnpOk) {
      tvecArr = [tvec.doubleAt(0, 0), tvec.doubleAt(1, 0), tvec.doubleAt(2, 0)]
      rvecArr = [rvec.doubleAt(0, 0), rvec.doubleAt(1, 0), rvec.doubleAt(2, 0)]
      distanceM = Math.hypot(tvecArr[0], tvecArr[1], tvecArr[2])

      // rvec → rotation matrix → roll/pitch/yaw (như AprilTag pipeline)
      try {
        const R = new cv.Mat()
        cv.Rodrigues(rvec, R)
        euler = rotationToEulerDeg([
          R.doubleAt(0, 0),
          R.doubleAt(0, 1),
          R.doubleAt(0, 2),
          R.doubleAt(1, 0),
          R.doubleAt(1, 1),
          R.doubleAt(1, 2),
          R.doubleAt(2, 0),
          R.doubleAt(2, 1),
          R.doubleAt(2, 2),
        ])
        R.delete()
      } catch {
        euler = null
      }

      const L = this.options.axisLengthM
      const axisObj = cv.matFromArray(4, 1, cv.CV_32FC3, [
        0,
        0,
        0,
        L,
        0,
        0,
        0,
        L,
        0,
        0,
        0,
        L,
      ])
      const axisImg = new cv.Mat()
      cv.projectPoints(axisObj, rvec, tvec, cameraMatrix, distCoeffs, axisImg)
      axes = {
        origin: [axisImg.data32F[0], axisImg.data32F[1]],
        x: [axisImg.data32F[2], axisImg.data32F[3]],
        y: [axisImg.data32F[4], axisImg.data32F[5]],
        z: [axisImg.data32F[6], axisImg.data32F[7]],
      }
      axisObj.delete()
      axisImg.delete()

      // Box 3D bám 4 góc detect, cạnh depth SONG SONG trục Z (vuông góc mặt
      // phẳng tag): project cặp tâm (0,0,0)→(0,0,D) qua pose lấy đúng 1
      // vector depth, cộng vào cả 4 góc detect → 4 cạnh depth song song
      // với trục Z overlay, box dính chặt bbox.
      const D = this.options.boxDepthM
      if (D > 0) {
        const pairObj = cv.matFromArray(2, 1, cv.CV_32FC3, [0, 0, 0, 0, 0, D])
        const pairImg = new cv.Mat()
        try {
          cv.projectPoints(
            pairObj,
            rvec,
            tvec,
            cameraMatrix,
            distCoeffs,
            pairImg
          )
          const dx = pairImg.data32F[2] - pairImg.data32F[0]
          const dy = pairImg.data32F[3] - pairImg.data32F[1]
          box = {
            front: corners.map((c) => [c[0], c[1]]),
            back: corners.map((c) => [c[0] + dx, c[1] + dy]),
            depthM: D,
          }
        } catch {
          box = null
        }
        pairObj.delete()
        pairImg.delete()
      }
    }

    cameraMatrix.delete()
    distCoeffs.delete()
    rvec.delete()
    tvec.delete()

    return {
      id: marker.id,
      name: marker.name,
      corners,
      matches: goodQueryIdx.length,
      inliers,
      distanceM,
      tvec: tvecArr,
      rvec: rvecArr,
      euler,
      axes,
      box,
      widthM: marker.widthM,
      heightM: marker.heightM,
      frameSize: { width: frameW, height: frameH },
    }
  }
}

/**
 * Load image from data URL.
 * @param {string} dataUrl
 * @returns {Promise<HTMLImageElement>}
 */
export function loadImage(dataUrl) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error("Failed to load image"))
    img.src = dataUrl
  })
}

function hashId(str) {
  let h = 2166136261
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}
