/**
 * Reliable AprilTag tracker (tag36h11).
 *
 * Improvements vs naive detect:
 *  - Spaced IDs (0,10,20,30,40,50)
 *  - Whitelist only carton IDs
 *  - Temporal majority vote (anti-flicker)
 *  - Min area + reprojection error gate
 *  - Round-trip verify on generate
 *  - Multi-tag: pick best by area / error (not random)
 */

import {
  DEFAULT_TRACKER_OPTIONS,
  DEFAULT_BORDER_BITS,
  FACE_TO_TAG_ID,
  TAG_ID_TO_FACE,
  FACE_LABELS,
  FACE_LABELS_VI,
  ALLOWED_TAG_IDS,
  APRILTAG_FAMILY,
} from "./constants"
import { createCameraMatrix, markerObjectCorners } from "./math"
import { IdStabilityFilter } from "./id-stability"
import {
  createAprilTagDictionary,
  createAprilTagDetector,
  detectAprilTags,
  generateAprilTagDataUrl,
  composeLabeledTagDataUrl,
  verifyTagRoundTrip,
  debugOpenCvArucoKeys,
} from "./apriltag-api"

export class AprilTagTracker {
  /**
   * @param {any} cv
   * @param {Partial<typeof DEFAULT_TRACKER_OPTIONS>} [options]
   */
  constructor(cv, options = {}) {
    this.cv = cv
    this.options = { ...DEFAULT_TRACKER_OPTIONS, ...options }

    const { dictionary, family, dictType, dictName } =
      createAprilTagDictionary(cv)
    this.dictionary = dictionary
    this.family = family
    this.dictType = dictType
    this.dictName = dictName
    this.handle = createAprilTagDetector(cv, dictionary, this.options)

    /** @type {Map<string, { tagId: number, name: string, widthM: number }>} */
    this.faceMap = new Map()
    for (const [face, tagId] of Object.entries(FACE_TO_TAG_ID)) {
      this.faceMap.set(face, {
        tagId,
        name: FACE_LABELS[face] || face,
        widthM: this.options.markerLengthM,
      })
    }

    this.idFilter = new IdStabilityFilter({
      window: this.options.voteWindow,
      minVotes: this.options.minVotes,
    })

    /** last multi detections for UI */
    this.lastAll = []
  }

  setOptions(partial) {
    this.options = { ...this.options, ...partial }
    try {
      this.handle = createAprilTagDetector(
        this.cv,
        this.dictionary,
        this.options
      )
    } catch (e) {
      console.warn("[apriltag] detector rebuild failed", e)
    }
    this.idFilter = new IdStabilityFilter({
      window: this.options.voteWindow,
      minVotes: this.options.minVotes,
    })
    for (const [face, meta] of this.faceMap) {
      this.faceMap.set(face, {
        ...meta,
        widthM: this.options.markerLengthM,
      })
    }
  }

  configureFromLibrary(markers) {
    if (!markers?.length) return
    for (const m of markers) {
      const face = m.id
      const tagId = m.tagId != null ? m.tagId : FACE_TO_TAG_ID[face]
      if (tagId == null) continue
      this.faceMap.set(face, {
        tagId,
        name: m.name || FACE_LABELS[face] || face,
        widthM: m.widthM ?? this.options.markerLengthM,
      })
    }
  }

  generateFaceTag(faceId, pixels = 640) {
    const tagId = FACE_TO_TAG_ID[faceId]
    if (tagId == null) throw new Error(`Unknown face: ${faceId}`)
    return generateAprilTagDataUrl(
      this.cv,
      this.dictionary,
      tagId,
      pixels,
      DEFAULT_BORDER_BITS
    )
  }

  /**
   * Generate one face tag + round-trip verify + human label.
   * @returns {Promise<{ marker: object, verification: object }>}
   */
  async generateOneFaceVerified(face, pixels = 640, sizeM) {
    const tagId = FACE_TO_TAG_ID[face]
    if (tagId == null) throw new Error(`Unknown face: ${face}`)

    const rawUrl = this.generateFaceTag(face, pixels)
    const verification = {
      face,
      tagId,
      ...(await verifyTagRoundTrip(this.cv, this.handle, rawUrl, tagId)),
    }

    if (!verification.ok) {
      throw new Error(
        `Tag generate/detect mismatch for ${face}: ${verification.message}. ` +
          `Dictionary may be wrong (${this.dictName}).`
      )
    }

    const side = sizeM ?? this.options.markerLengthM
    const labeled = await composeLabeledTagDataUrl(rawUrl, {
      faceLabel: FACE_LABELS[face],
      faceLabelVi: FACE_LABELS_VI[face],
      tagId,
      family: APRILTAG_FAMILY,
      sizeM: side,
    })

    const marker = {
      id: face,
      name: `${FACE_LABELS[face]} · #${tagId}`,
      dataUrl: labeled,
      rawDataUrl: rawUrl,
      widthM: side,
      heightM: side,
      tagId,
      family: APRILTAG_FAMILY,
      verified: true,
      source: "generate",
    }

    this.configureFromLibrary([marker])
    return { marker, verification }
  }

  /**
   * Generate all tags + optional round-trip verify + human labels.
   * @returns {Promise<{ markers: object[], verifications: object[] }>}
   */
  async generateAllFaceTagsVerified(pixels = 640, sizeM) {
    const verifications = []
    const markers = []

    for (const face of Object.keys(FACE_TO_TAG_ID)) {
      const { marker, verification } = await this.generateOneFaceVerified(
        face,
        pixels,
        sizeM
      )
      markers.push(marker)
      verifications.push(verification)
    }

    this.configureFromLibrary(markers)
    this.idFilter.reset()
    return { markers, verifications }
  }

  listConfigured() {
    return [...this.faceMap.entries()].map(([id, m]) => ({
      id,
      name: m.name,
      tagId: m.tagId,
      widthM: m.widthM,
      family: this.family,
    }))
  }

  /**
   * Detect best stable AprilTag in frame.
   */
  detect(frame, opts = {}) {
    const all = this._detectCandidates(frame)
    this.lastAll = all

    const forceFace =
      opts.forceId && opts.forceId !== "auto" ? opts.forceId : null
    const forceTagId =
      forceFace != null ? this.faceMap.get(forceFace)?.tagId : null

    let candidates = all
    if (forceTagId != null) {
      candidates = all.filter((d) => d.tagId === forceTagId)
    }

    // Pick best raw candidate this frame
    let rawBest = null
    if (candidates.length) {
      rawBest = candidates[0] // already sorted by score
    }

    const vote = this.idFilter.push(rawBest?.tagId ?? null)

    // If we have a stable voted ID, prefer that detection from this frame
    // or last matching meta
    if (vote.tagId != null) {
      const match =
        candidates.find((d) => d.tagId === vote.tagId) ||
        all.find((d) => d.tagId === vote.tagId)

      if (match) {
        return {
          ...match,
          stable: vote.stable,
          confidence: vote.confidence,
          rawId: vote.rawId,
          votes: vote.votes,
        }
      }

      // Stable lock but not in this frame — return weak lock info without corners
      if (vote.stable) {
        const face = TAG_ID_TO_FACE[vote.tagId]
        const meta = this.faceMap.get(face) || {
          tagId: vote.tagId,
          name: FACE_LABELS[face] || `Tag ${vote.tagId}`,
          widthM: this.options.markerLengthM,
        }
        return {
          id: face || `tag_${vote.tagId}`,
          tagId: vote.tagId,
          family: this.family,
          name: meta.name,
          corners: null,
          distanceM: null,
          tvec: null,
          rvec: null,
          axes: null,
          stable: true,
          confidence: vote.confidence,
          rawId: vote.rawId,
          votes: vote.votes,
          lost: true,
        }
      }
    }

    return null
  }

  detectAll(frame) {
    return this._detectCandidates(frame)
  }

  drawDetection(ctx, detection, style = {}) {
    if (!detection) return
    const {
      showAxes = true,
      showCorners = true,
      monochrome = true,
      showAll = true,
    } = style

    // Draw all candidates faintly
    if (showAll && this.lastAll?.length) {
      for (const d of this.lastAll) {
        if (d.tagId === detection.tagId) continue
        if (!d.corners) continue
        this._drawQuad(ctx, d, {
          stroke: "rgba(255,255,255,0.35)",
          fill: "transparent",
          monochrome: true,
          dim: true,
        })
      }
    }

    if (detection.corners) {
      this._drawQuad(ctx, detection, {
        showAxes,
        showCorners,
        monochrome,
        stroke: detection.stable === false ? "#fbbf24" : "#ffffff",
      })
    } else if (detection.lost) {
      ctx.save()
      ctx.fillStyle = "rgba(0,0,0,0.55)"
      ctx.fillRect(12, 12, 220, 40)
      ctx.fillStyle = "#fff"
      ctx.font = "12px ui-monospace, monospace"
      ctx.fillText(
        `LOCK ID ${detection.tagId} (lost view)`,
        24,
        38
      )
      ctx.restore()
    }
  }

  getDebugInfo() {
    return {
      family: this.family,
      dictName: this.dictName,
      dictType: this.dictType,
      detector: this.handle?.kind,
      allowedIds: [...ALLOWED_TAG_IDS],
      keys: debugOpenCvArucoKeys(this.cv).slice(0, 30),
    }
  }

  dispose() {
    try {
      this.dictionary?.delete?.()
    } catch {
      /* ignore */
    }
    try {
      this.handle?.detector?.delete?.()
    } catch {
      /* ignore */
    }
    try {
      this.handle?.params?.delete?.()
    } catch {
      /* ignore */
    }
    this.faceMap.clear()
    this.idFilter.reset()
  }

  // ── internals ──────────────────────────────────────────────

  _detectCandidates(frame) {
    const { cv } = this
    const src = this._toMat(frame)
    const gray = new cv.Mat()
    try {
      if (src.channels() === 1) src.copyTo(gray)
      else if (src.channels() === 4) cv.cvtColor(src, gray, cv.COLOR_RGBA2GRAY)
      else cv.cvtColor(src, gray, cv.COLOR_RGB2GRAY)

      const { cornersList, ids, areas } = detectAprilTags(
        cv,
        this.handle,
        gray
      )

      const results = []
      for (let i = 0; i < ids.length; i++) {
        const tagId = ids[i]
        if (this.options.whitelistOnly && !ALLOWED_TAG_IDS.has(tagId)) {
          continue
        }
        const area = areas[i] || 0
        if (area < this.options.minTagAreaPx) continue

        const face = TAG_ID_TO_FACE[tagId]
        if (!face && this.options.whitelistOnly) continue

        const meta = this.faceMap.get(face) || {
          tagId,
          name: FACE_LABELS[face] || `Tag ${tagId}`,
          widthM: this.options.markerLengthM,
        }

        const corners = cornersList[i]
        const pose = this._estimatePose(
          corners,
          meta.widthM,
          gray.cols,
          gray.rows
        )

        if (
          pose.reprojError != null &&
          pose.reprojError > this.options.maxReprojErrorPx
        ) {
          continue
        }

        // Score: larger + lower reproj error + closer preferred slightly
        const reproj = pose.reprojError ?? 10
        const score = area / (1 + reproj) - (pose.distanceM ?? 0) * 50

        results.push({
          id: face || `tag_${tagId}`,
          tagId,
          family: this.family,
          name: meta.name,
          corners,
          area,
          score,
          matches: 4,
          inliers: 4,
          distanceM: pose.distanceM,
          tvec: pose.tvec,
          rvec: pose.rvec,
          axes: pose.axes,
          reprojError: pose.reprojError,
          frameSize: { width: gray.cols, height: gray.rows },
        })
      }

      results.sort((a, b) => b.score - a.score)
      return results
    } finally {
      src.delete()
      gray.delete()
    }
  }

  _estimatePose(corners, sideM, frameW, frameH) {
    const { cv } = this
    // OpenCV aruco corners: typically clockwise starting at "top-left" of marker
    // in the marker's decoded orientation (not image-space TL).
    const obj = markerObjectCorners(sideM, sideM)
    const objectPoints = cv.matFromArray(4, 1, cv.CV_32FC3, obj.flat())
    const imagePoints = cv.matFromArray(4, 1, cv.CV_32FC2, corners.flat())
    const K = createCameraMatrix(frameW, frameH, this.options.fovDeg)
    const cameraMatrix = cv.matFromArray(3, 3, cv.CV_64F, K)
    const distCoeffs = cv.Mat.zeros(4, 1, cv.CV_64F)
    const rvec = new cv.Mat()
    const tvec = new cv.Mat()

    let ok = false
    try {
      const flag =
        cv.SOLVEPNP_IPPE_SQUARE != null
          ? cv.SOLVEPNP_IPPE_SQUARE
          : cv.SOLVEPNP_ITERATIVE
      ok = cv.solvePnP(
        objectPoints,
        imagePoints,
        cameraMatrix,
        distCoeffs,
        rvec,
        tvec,
        false,
        flag
      )
    } catch {
      try {
        ok = cv.solvePnP(
          objectPoints,
          imagePoints,
          cameraMatrix,
          distCoeffs,
          rvec,
          tvec
        )
      } catch {
        ok = false
      }
    }

    let distanceM = null
    let tvecArr = null
    let rvecArr = null
    let axes = null
    let reprojError = null

    if (ok) {
      tvecArr = [tvec.doubleAt(0, 0), tvec.doubleAt(1, 0), tvec.doubleAt(2, 0)]
      rvecArr = [rvec.doubleAt(0, 0), rvec.doubleAt(1, 0), rvec.doubleAt(2, 0)]
      // Reject poses behind camera
      if (tvecArr[2] <= 0.01) {
        ok = false
      } else {
        distanceM = Math.hypot(tvecArr[0], tvecArr[1], tvecArr[2])
        reprojError = this._reprojError(
          objectPoints,
          imagePoints,
          rvec,
          tvec,
          cameraMatrix,
          distCoeffs
        )

        const L = this.options.axisLengthM
        const axisObj = cv.matFromArray(4, 1, cv.CV_32FC3, [
          0, 0, 0, L, 0, 0, 0, L, 0, 0, 0, L,
        ])
        const axisImg = new cv.Mat()
        try {
          cv.projectPoints(
            axisObj,
            rvec,
            tvec,
            cameraMatrix,
            distCoeffs,
            axisImg
          )
          axes = {
            origin: [axisImg.data32F[0], axisImg.data32F[1]],
            x: [axisImg.data32F[2], axisImg.data32F[3]],
            y: [axisImg.data32F[4], axisImg.data32F[5]],
            z: [axisImg.data32F[6], axisImg.data32F[7]],
          }
        } catch {
          axes = null
        }
        axisObj.delete()
        axisImg.delete()
      }
    }

    objectPoints.delete()
    imagePoints.delete()
    cameraMatrix.delete()
    distCoeffs.delete()
    rvec.delete()
    tvec.delete()

    if (!ok) {
      return {
        distanceM: null,
        tvec: null,
        rvec: null,
        axes: null,
        reprojError: null,
      }
    }

    return { distanceM, tvec: tvecArr, rvec: rvecArr, axes, reprojError }
  }

  _reprojError(objectPoints, imagePoints, rvec, tvec, cameraMatrix, distCoeffs) {
    const { cv } = this
    const projected = new cv.Mat()
    try {
      cv.projectPoints(
        objectPoints,
        rvec,
        tvec,
        cameraMatrix,
        distCoeffs,
        projected
      )
      const pd = projected.data32F
      const id = imagePoints.data32F
      let sum = 0
      for (let i = 0; i < 4; i++) {
        const dx = pd[i * 2] - id[i * 2]
        const dy = pd[i * 2 + 1] - id[i * 2 + 1]
        sum += dx * dx + dy * dy
      }
      return Math.sqrt(sum / 4)
    } catch {
      return null
    } finally {
      projected.delete()
    }
  }

  _drawQuad(ctx, detection, style = {}) {
    const corners = detection.corners
    if (!corners) return
    const {
      showAxes = true,
      showCorners = true,
      monochrome = true,
      stroke = monochrome ? "#ffffff" : "#22d3ee",
      fill = monochrome ? "rgba(255,255,255,0.08)" : "rgba(34,211,238,0.12)",
      dim = false,
    } = style

    const ink = "#0a0a0a"
    const paper = "#ffffff"
    const muted = "#a3a3a3"

    ctx.save()
    ctx.globalAlpha = dim ? 0.45 : 1
    ctx.lineWidth = 2
    ctx.strokeStyle = stroke
    ctx.fillStyle = fill
    ctx.beginPath()
    ctx.moveTo(corners[0][0], corners[0][1])
    for (let i = 1; i < 4; i++) ctx.lineTo(corners[i][0], corners[i][1])
    ctx.closePath()
    ctx.fill()
    ctx.stroke()

    // Corner index 0 marker (orientation)
    ctx.fillStyle = paper
    ctx.beginPath()
    ctx.arc(corners[0][0], corners[0][1], 5, 0, Math.PI * 2)
    ctx.fill()
    ctx.strokeStyle = ink
    ctx.stroke()

    if (showCorners && !dim) {
      for (let i = 1; i < 4; i++) {
        ctx.fillStyle = paper
        ctx.beginPath()
        ctx.arc(corners[i][0], corners[i][1], 3, 0, Math.PI * 2)
        ctx.fill()
      }
    }

    if (!dim) {
      const cx = (corners[0][0] + corners[2][0]) / 2
      const cy = (corners[0][1] + corners[2][1]) / 2
      const conf =
        detection.confidence != null
          ? ` · ${(detection.confidence * 100).toFixed(0)}%`
          : ""
      const stab =
        detection.stable === false
          ? " · ?"
          : detection.stable
            ? " · OK"
            : ""
      const label = `ID ${detection.tagId} · ${detection.name}${stab}`
      ctx.font = "600 13px system-ui, sans-serif"
      const tw = Math.max(ctx.measureText(label).width + 16, 130)
      ctx.fillStyle = ink
      ctx.fillRect(cx - tw / 2, cy - 28, tw, 40)
      ctx.strokeStyle = paper
      ctx.strokeRect(cx - tw / 2, cy - 28, tw, 40)
      ctx.fillStyle = paper
      ctx.textAlign = "center"
      ctx.fillText(label, cx, cy - 6)
      ctx.font = "10px ui-monospace, monospace"
      ctx.fillStyle = muted
      const dist =
        detection.distanceM != null
          ? `${detection.distanceM.toFixed(2)} m`
          : "—"
      const reproj =
        detection.reprojError != null
          ? ` · e=${detection.reprojError.toFixed(1)}px`
          : ""
      ctx.fillText(`${this.family} · ${dist}${reproj}${conf}`, cx, cy + 12)
    }

    if (showAxes && detection.axes && !dim) {
      const o = detection.axes.origin
      const drawAxis = (p, color) => {
        ctx.strokeStyle = color
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.moveTo(o[0], o[1])
        ctx.lineTo(p[0], p[1])
        ctx.stroke()
      }
      drawAxis(detection.axes.x, "#ef4444")
      drawAxis(detection.axes.y, "#22c55e")
      drawAxis(detection.axes.z, "#3b82f6")
    }
    ctx.restore()
  }

  _toMat(image) {
    const { cv } = this
    if (image instanceof cv.Mat) return image.clone()
    if (typeof ImageData !== "undefined" && image instanceof ImageData) {
      return cv.matFromImageData(image)
    }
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
    return cv.matFromImageData(ctx.getImageData(0, 0, w, h))
  }
}

export function loadImage(dataUrl) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error("Failed to load image"))
    img.src = dataUrl
  })
}
