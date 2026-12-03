"use client"

import { useCallback, useEffect, useRef, useState } from "react"

/**
 * Robust webcam helper for desktop + laptop (Windows) + mobile.
 */
export function useCamera() {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const [active, setActive] = useState(false)
  const [error, setError] = useState(null)
  const [deviceId, setDeviceId] = useState("")
  const [devices, setDevices] = useState([])
  const [starting, setStarting] = useState(false)

  const refreshDevices = useCallback(async () => {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) {
        setDevices([])
        return
      }
      const list = await navigator.mediaDevices.enumerateDevices()
      setDevices(list.filter((d) => d.kind === "videoinput"))
    } catch {
      setDevices([])
    }
  }, [])

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => {
      try {
        t.stop()
      } catch {
        /* ignore */
      }
    })
    streamRef.current = null
    const video = videoRef.current
    if (video) {
      try {
        video.pause()
      } catch {
        /* ignore */
      }
      video.srcObject = null
    }
    setActive(false)
  }, [])

  /**
   * Try several constraint sets until one works.
   * facingMode:environment often fails on desktop webcams.
   */
  const start = useCallback(
    async (preferredDeviceId) => {
      setError(null)
      setStarting(true)
      stop()

      try {
        if (typeof window === "undefined") {
          setError("Camera only works in the browser")
          return
        }

        if (!window.isSecureContext && location.hostname !== "localhost") {
          setError(
            "Camera cần HTTPS. Chạy `npm run dev` (đã bật HTTPS) hoặc truy cập http://localhost:3000."
          )
          return
        }

        if (!navigator.mediaDevices?.getUserMedia) {
          setError("Trình duyệt không hỗ trợ getUserMedia / camera API")
          return
        }

        const id = preferredDeviceId || deviceId || ""
        const attempts = []

        if (id) {
          attempts.push({
            label: "deviceId exact",
            video: {
              deviceId: { exact: id },
              width: { ideal: 1280 },
              height: { ideal: 720 },
            },
          })
          attempts.push({
            label: "deviceId ideal",
            video: {
              deviceId: { ideal: id },
              width: { ideal: 1280 },
              height: { ideal: 720 },
            },
          })
        }

        // Desktop-friendly defaults first (user / any camera)
        attempts.push({
          label: "default 720p",
          video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        })
        attempts.push({
          label: "user facing",
          video: {
            facingMode: "user",
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        })
        attempts.push({
          label: "environment",
          video: {
            facingMode: "environment",
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        })
        attempts.push({ label: "video true", video: true })

        let lastErr = null
        for (const attempt of attempts) {
          try {
            const stream = await navigator.mediaDevices.getUserMedia({
              audio: false,
              video: attempt.video,
            })
            streamRef.current = stream

            const video = videoRef.current
            if (!video) {
              stream.getTracks().forEach((t) => t.stop())
              throw new Error("Video element chưa sẵn sàng — thử lại")
            }

            video.srcObject = stream
            video.muted = true
            video.playsInline = true
            video.setAttribute("playsinline", "true")
            video.setAttribute("webkit-playsinline", "true")

            // Wait for metadata so videoWidth/Height are valid
            await waitForVideoReady(video)
            try {
              await video.play()
            } catch (playErr) {
              // Autoplay policy: muted + playsInline should work; surface error if not
              console.warn("[camera] play()", playErr)
            }

            setActive(true)
            await refreshDevices()
            console.info("[camera] started via", attempt.label)
            return
          } catch (err) {
            lastErr = err
            console.warn("[camera] attempt failed:", attempt.label, err)
          }
        }

        setActive(false)
        setError(formatCameraError(lastErr))
      } finally {
        setStarting(false)
      }
    },
    [deviceId, refreshDevices, stop]
  )

  useEffect(() => {
    refreshDevices()
    return () => stop()
  }, [refreshDevices, stop])

  return {
    videoRef,
    active,
    error,
    devices,
    deviceId,
    setDeviceId,
    start,
    stop,
    refreshDevices,
    starting,
  }
}

function waitForVideoReady(video, timeoutMs = 8000) {
  if (video.readyState >= 2 && video.videoWidth > 0) {
    return Promise.resolve()
  }
  return new Promise((resolve, reject) => {
    let settled = false

    const t = setTimeout(() => {
      if (settled) return
      settled = true
      cleanup()
      // Resolve anyway — some devices report size late
      if (video.videoWidth > 0) resolve()
      else reject(new Error("Camera stream timeout (no video frames)"))
    }, timeoutMs)

    const onReady = () => {
      if (settled) return
      if (video.videoWidth > 0) {
        settled = true
        cleanup()
        resolve()
      }
    }
    const onError = () => {
      if (settled) return
      settled = true
      cleanup()
      reject(new Error("Video element error"))
    }
    const cleanup = () => {
      clearTimeout(t)
      video.removeEventListener("loadedmetadata", onReady)
      video.removeEventListener("loadeddata", onReady)
      video.removeEventListener("canplay", onReady)
      video.removeEventListener("error", onError)
    }

    video.addEventListener("loadedmetadata", onReady)
    video.addEventListener("loadeddata", onReady)
    video.addEventListener("canplay", onReady)
    video.addEventListener("error", onError)
  })
}

function formatCameraError(err) {
  if (!err) return "Cannot open camera"
  const name = err.name || ""
  const msg = err.message || String(err)

  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Bị chặn quyền camera. Cho phép Camera trong thanh địa chỉ trình duyệt, rồi bấm Start lại."
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "Không tìm thấy webcam. Cắm camera / bật trong Device Manager."
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Camera đang bị app khác giữ (Zoom/Teams/OBS). Tắt app đó rồi thử lại."
  }
  if (name === "OverconstrainedError") {
    return "Thiết bị không hỗ trợ cấu hình camera đã chọn. Chọn Default hoặc camera khác."
  }
  if (name === "SecurityError") {
    return "Trình duyệt chặn camera (cần HTTPS hoặc localhost)."
  }
  return msg || "Cannot open camera"
}
