"use client"

import { useCallback, useEffect, useRef, useState } from "react"

/** Read a RealSense D435i from the backend MJPEG stream. */
export function useRealSense({
  backendUrl = "http://localhost:8080",
} = {}) {
  const canvasRef = useRef(null)
  const rafRef = useRef(0)
  const abortRef = useRef(null)
  const [active, setActive] = useState(false)
  const [error, setError] = useState(null)
  const [starting, setStarting] = useState(false)
  const [calibration, setCalibration] = useState(null)
  const [fps, setFps] = useState(0)
  const [frameSize, setFrameSize] = useState({ w: 0, h: 0 })

  const stop = useCallback(() => {
    cancelAnimationFrame(rafRef.current)
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
    setActive(false)
    setFps(0)
  }, [])

  const start = useCallback(() => {
    setError(null)
    setStarting(true)
    stop()

    try {
      if (typeof window === "undefined") {
        setError("RealSense chỉ hoạt động trong browser")
        setStarting(false)
        return
      }

      fetch(`${backendUrl}/api/sensors/d435i?meta=1`)
        .then((r) => r.json())
        .then((data) => {
          setCalibration({
            width: data.width,
            height: data.height,
            fovX: data.color_fov?.horizontal_fov_deg || data.horizontal_fov_deg,
            fovY: data.color_fov?.vertical_fov_deg || data.vertical_fov_deg,
          })
        })
        .catch(() => {})

      const abort = new AbortController()
      abortRef.current = abort

      fetch(`${backendUrl}/api/sensors/d435i/color/mjpeg`, {
        signal: abort.signal,
      })
        .then(async (response) => {
          if (!response.ok) throw new Error(`HTTP ${response.status}`)

          const reader = response.body.getReader()
          const img = new Image()
          let frameCount = 0
          let lastFpsTime = performance.now()
          let buffer = new Uint8Array(0)

          setActive(true)
          setStarting(false)
          console.info("[realsense] MJPEG stream connected")

          const renderLoop = () => {
            if (abort.signal.aborted) return
            const canvas = canvasRef.current
            if (canvas && img.complete && img.naturalWidth > 0) {
              const w = img.naturalWidth
              const h = img.naturalHeight
              if (canvas.width !== w || canvas.height !== h) {
                canvas.width = w
                canvas.height = h
                setFrameSize({ w, h })
              }
              const ctx = canvas.getContext("2d")
              if (ctx) ctx.drawImage(img, 0, 0, w, h)
            }
            frameCount++
            const now = performance.now()
            if (now - lastFpsTime >= 1000) {
              setFps(frameCount)
              frameCount = 0
              lastFpsTime = now
            }
            rafRef.current = requestAnimationFrame(renderLoop)
          }
          rafRef.current = requestAnimationFrame(renderLoop)

          // Extract complete JPEG frames from the multipart byte stream.
          while (true) {
            const { done, value } = await reader.read()
            if (done) break

            const merged = new Uint8Array(buffer.length + value.length)
            merged.set(buffer)
            merged.set(value, buffer.length)
            buffer = merged

            let searchOffset = 0
            while (searchOffset < buffer.length - 1) {
              let jpgStart = -1
              for (let i = searchOffset; i < buffer.length - 1; i++) {
                if (buffer[i] === 0xff && buffer[i + 1] === 0xd8) {
                  jpgStart = i
                  break
                }
              }
              if (jpgStart === -1) {
                buffer = new Uint8Array(0)
                break
              }

              let jpgEnd = -1
              for (let i = jpgStart + 2; i < buffer.length - 1; i++) {
                if (buffer[i] === 0xff && buffer[i + 1] === 0xd9) {
                  jpgEnd = i + 2
                  break
                }
              }
              if (jpgEnd === -1) {
                buffer = buffer.slice(jpgStart)
                break
              }

              const jpegData = buffer.slice(jpgStart, jpgEnd)
              buffer = buffer.slice(jpgEnd)
              searchOffset = 0

              const blob = new Blob([jpegData], { type: "image/jpeg" })
              const url = URL.createObjectURL(blob)
              const prevUrl = img.src
              img.onload = () => {
                URL.revokeObjectURL(url)
                if (prevUrl && prevUrl.startsWith("blob:")) {
                  try { URL.revokeObjectURL(prevUrl) } catch {}
                }
              }
              img.src = url
            }
          }
        })
        .catch((err) => {
          if (err.name === "AbortError") return
          console.error("[realsense] stream error:", err)
          setError(
            `Không kết nối được D435i backend tại ${backendUrl}. ` +
            "Cần chạy web_dashboard backend trước."
          )
          setStarting(false)
          setActive(false)
        })
    } catch (err) {
      setError(err.message || "Lỗi kết nối RealSense")
      setStarting(false)
    }
  }, [backendUrl, stop])

  useEffect(() => () => stop(), [stop])

  return {
    canvasRef,
    active,
    error,
    starting,
    calibration,
    fps,
    frameSize,
    start,
    stop,
  }
}
