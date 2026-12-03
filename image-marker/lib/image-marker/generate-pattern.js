/**
 * High-texture B/W pattern for Image Marker (ORB — not AprilTag).
 * Dense unique corners + asymmetric layout for robust pose / orientation.
 */

import { MARKER_ID, MARKER_LABEL } from "./constants"

const INK = "#0a0a0a"
const PAPER = "#ffffff"

/**
 * @param {string} [markerId=MARKER_ID]
 * @param {number} [size=768]
 * @returns {string} data URL (PNG)
 */
export function generateMarkerDataUrl(markerId = MARKER_ID, size = 768) {
  const canvas = document.createElement("canvas")
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext("2d")
  if (!ctx) throw new Error("2D canvas unavailable")

  const label = (markerId === MARKER_ID ? MARKER_LABEL : markerId).toUpperCase()

  ctx.fillStyle = PAPER
  ctx.fillRect(0, 0, size, size)

  // Thick outer frame (finder-like)
  const border = Math.round(size * 0.055)
  ctx.fillStyle = INK
  ctx.fillRect(0, 0, size, size)
  ctx.fillStyle = PAPER
  ctx.fillRect(border, border, size - border * 2, size - border * 2)

  const m = Math.round(size * 0.1)
  const inner = size - m * 2

  drawCheckerTexture(ctx, m, inner, size)
  drawAsymmetricGlyphs(ctx, m, inner, size)
  drawCornerFiducials(ctx, size)
  drawQuietZoneDots(ctx, m, inner, size)

  // Center badge (keep some flat area but high-contrast ring)
  const badgeR = size * 0.13
  ctx.fillStyle = PAPER
  ctx.beginPath()
  ctx.arc(size / 2, size / 2, badgeR, 0, Math.PI * 2)
  ctx.fill()
  ctx.strokeStyle = INK
  ctx.lineWidth = size * 0.018
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(size / 2, size / 2, badgeR * 0.72, 0, Math.PI * 2)
  ctx.stroke()

  ctx.fillStyle = INK
  ctx.font = `800 ${Math.round(size * 0.11)}px system-ui, sans-serif`
  ctx.textAlign = "center"
  ctx.textBaseline = "middle"
  ctx.fillText("IM", size / 2, size / 2 + size * 0.008)

  ctx.font = `700 ${Math.round(size * 0.032)}px system-ui, sans-serif`
  ctx.fillText(label, size / 2, size / 2 + badgeR * 0.95)

  drawUpArrow(ctx, size / 2, m + size * 0.04, size * 0.04)

  // Seed barcode-like strip at bottom (extra horizontal features)
  drawBarcodeStrip(ctx, m, inner, size)

  return canvas.toDataURL("image/png")
}

/** @deprecated single-marker mode — returns one entry */
export async function generateAllFaceMarkers(size = 768) {
  return { [MARKER_ID]: generateMarkerDataUrl(MARKER_ID, size) }
}

/** Dense checker + broken cells → many ORB keypoints */
function drawCheckerTexture(ctx, m, inner, size) {
  const n = 12
  const cell = inner / n
  for (let row = 0; row < n; row++) {
    for (let col = 0; col < n; col++) {
      // Skip center disk region roughly
      const cx = m + (col + 0.5) * cell
      const cy = m + (row + 0.5) * cell
      const dx = cx - size / 2
      const dy = cy - size / 2
      if (dx * dx + dy * dy < (size * 0.14) ** 2) continue

      const on = (row + col) % 2 === 0
      // Deterministic “noise” so pattern is unique, not pure checker
      const salt = ((row * 17 + col * 31) % 7) / 7
      if (on && salt > 0.15) {
        ctx.fillStyle = INK
        const inset = cell * (0.08 + salt * 0.12)
        ctx.fillRect(
          m + col * cell + inset,
          m + row * cell + inset,
          cell - inset * 2,
          cell - inset * 2
        )
      } else if (!on && salt < 0.35) {
        // small black dots in white cells
        ctx.fillStyle = INK
        const r = cell * 0.12
        ctx.beginPath()
        ctx.arc(cx, cy, r, 0, Math.PI * 2)
        ctx.fill()
      }
    }
  }
}

/** Large asymmetric shapes for rotation / scale cues */
function drawAsymmetricGlyphs(ctx, m, inner, size) {
  const step = inner / 8
  ctx.fillStyle = INK
  ctx.strokeStyle = INK

  // TL solid triangle
  ctx.beginPath()
  ctx.moveTo(m + step * 0.5, m + step * 0.5)
  ctx.lineTo(m + step * 2.8, m + step * 0.5)
  ctx.lineTo(m + step * 0.5, m + step * 3)
  ctx.closePath()
  ctx.fill()

  // TR concentric squares
  const trX = m + inner - step * 2.6
  const trY = m + step * 0.5
  for (let i = 0; i < 3; i++) {
    const o = i * step * 0.45
    ctx.lineWidth = size * 0.012
    ctx.strokeRect(trX + o, trY + o, step * 2.2 - o * 2, step * 2.2 - o * 2)
  }

  // BL L-bracket
  const blX = m + step * 0.5
  const blY = m + inner - step * 2.8
  ctx.fillRect(blX, blY, step * 0.55, step * 2.4)
  ctx.fillRect(blX, blY + step * 1.85, step * 2.4, step * 0.55)

  // BR diagonal hatch
  ctx.lineWidth = size * 0.014
  for (let i = 0; i < 5; i++) {
    const o = i * step * 0.35
    ctx.beginPath()
    ctx.moveTo(m + inner - step * 2.6 + o, m + inner - step * 0.4)
    ctx.lineTo(m + inner - step * 0.4, m + inner - step * 2.6 + o)
    ctx.stroke()
  }

  // Mid-right arrow notch
  ctx.beginPath()
  const nx = m + inner - step * 0.3
  const ny = m + inner * 0.45
  ctx.moveTo(nx, ny)
  ctx.lineTo(nx - step * 1.4, ny - step * 0.9)
  ctx.lineTo(nx - step * 1.4, ny + step * 0.9)
  ctx.closePath()
  ctx.fill()
}

function drawCornerFiducials(ctx, size) {
  const s = size * 0.08
  const pad = size * 0.065
  ctx.fillStyle = INK

  // TL double-L
  ctx.fillRect(pad, pad, s, s * 0.26)
  ctx.fillRect(pad, pad, s * 0.26, s)
  ctx.fillRect(pad + s * 0.4, pad + s * 0.4, s * 0.55, s * 0.22)
  ctx.fillRect(pad + s * 0.4, pad + s * 0.4, s * 0.22, s * 0.55)

  // TR solid + ring
  ctx.fillRect(size - pad - s, pad, s, s)
  ctx.fillStyle = PAPER
  ctx.fillRect(
    size - pad - s + s * 0.22,
    pad + s * 0.22,
    s * 0.56,
    s * 0.56
  )
  ctx.fillStyle = INK
  ctx.fillRect(
    size - pad - s + s * 0.38,
    pad + s * 0.38,
    s * 0.24,
    s * 0.24
  )

  // BL three dots
  for (let i = 0; i < 3; i++) {
    ctx.beginPath()
    ctx.arc(pad + s * 0.35, size - pad - s * 0.2 - i * s * 0.38, s * 0.16, 0, Math.PI * 2)
    ctx.fill()
  }

  // BR chevrons
  ctx.lineWidth = size * 0.014
  ctx.strokeStyle = INK
  for (let i = 0; i < 3; i++) {
    const o = i * s * 0.28
    ctx.beginPath()
    ctx.moveTo(size - pad - s + o, size - pad)
    ctx.lineTo(size - pad, size - pad - s + o)
    ctx.stroke()
  }
}

function drawQuietZoneDots(ctx, m, inner, size) {
  ctx.fillStyle = INK
  // Top row of unique binary-ish ticks
  const bits = [1, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1]
  const w = inner / bits.length
  for (let i = 0; i < bits.length; i++) {
    if (!bits[i]) continue
    ctx.fillRect(m + i * w + w * 0.15, m + inner * 0.02, w * 0.7, size * 0.018)
  }
}

function drawBarcodeStrip(ctx, m, inner, size) {
  const y = m + inner * 0.88
  const h = size * 0.045
  const bars = 24
  const bw = inner / bars
  ctx.fillStyle = INK
  for (let i = 0; i < bars; i++) {
    // pseudo-random widths from index
    if ((i * 5 + 3) % 4 === 0) continue
    const thick = ((i * 7) % 3) + 1
    ctx.fillRect(m + i * bw, y, bw * 0.35 * thick, h)
  }
}

function drawUpArrow(ctx, cx, cy, h) {
  ctx.fillStyle = INK
  ctx.beginPath()
  ctx.moveTo(cx, cy - h)
  ctx.lineTo(cx + h * 0.7, cy + h * 0.3)
  ctx.lineTo(cx - h * 0.7, cy + h * 0.3)
  ctx.closePath()
  ctx.fill()
  // stem
  ctx.fillRect(cx - h * 0.18, cy + h * 0.1, h * 0.36, h * 0.7)
}
