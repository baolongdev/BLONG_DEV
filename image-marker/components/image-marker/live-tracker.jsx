"use client"

import { useCallback, useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { useCamera } from "@/hooks/use-camera"
import { useRealSense } from "@/hooks/use-realsense"
import {
  BOX_DEPTH_MAX_CM,
  BOX_DEPTH_STEP_CM,
  DEFAULT_TRACKER_OPTIONS,
  formatMeters,
} from "@/lib/image-marker"

const REALSENSE_BACKEND_URL =
  typeof window !== "undefined"
    ? `http://${window.location.hostname}:8080`
    : "http://localhost:8080"

/**
 * Live camera + Image Marker (ORB) tracking.
 * Supports two sources: browser webcam (useCamera) or RealSense D435i (useRealSense).
 */
export function LiveTracker({
  tracker,
  registeredCount,
  showAxes,
  onShowAxesChange,
  onDetection,
  onCameraActiveChange,
  onFrameSizeChange,
}) {
  const [source, setSource] = useState("webcam")

  const webcam = useCamera()
  const realsense = useRealSense({ backendUrl: REALSENSE_BACKEND_URL })

  const active = source === "realsense" ? realsense.active : webcam.active
  const error = source === "realsense" ? realsense.error : webcam.error
  const starting = source === "realsense" ? realsense.starting : webcam.starting

  const canvasRef = useRef(null)
  const rafRef = useRef(0)
  const [fps, setFps] = useState(0)
  const [lastDet, setLastDet] = useState(null)
  const [running, setRunning] = useState(false)
  const [videoSize, setVideoSize] = useState({ w: 0, h: 0 })
  const [boxDepthM, setBoxDepthM] = useState(
    DEFAULT_TRACKER_OPTIONS.boxDepthM
  )

  useEffect(() => {
    tracker?.setOptions({ boxDepthM })
  }, [boxDepthM, tracker])

  useEffect(() => {
    onCameraActiveChange?.(active)
  }, [active, onCameraActiveChange])

  useEffect(() => {
    onFrameSizeChange?.(videoSize)
  }, [videoSize, onFrameSizeChange])

  // Stop tracking if camera stops
  useEffect(() => {
    if (!active) {
      setRunning(false)
      setLastDet(null)
      setFps(0)
      setVideoSize({ w: 0, h: 0 })
    }
  }, [active])

  const webcamLoop = useCallback(() => {
    const video = webcam.videoRef.current
    const canvas = canvasRef.current
    if (!video || !canvas) {
      rafRef.current = requestAnimationFrame(webcamLoop)
      return
    }

    const w = video.videoWidth
    const h = video.videoHeight
    if (w < 2 || h < 2 || video.readyState < 2) {
      rafRef.current = requestAnimationFrame(webcamLoop)
      return
    }

    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w
      canvas.height = h
      setVideoSize({ w, h })
    }

    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    if (!ctx) {
      rafRef.current = requestAnimationFrame(webcamLoop)
      return
    }

    const t0 = performance.now()
    ctx.drawImage(video, 0, 0, w, h)

    let det = null
    if (running && tracker) {
      try {
        det = tracker.detect(canvas, {})
      } catch (err) {
        console.warn("[track]", err)
        det = null
      }
      if (det) {
        tracker.drawDetection(ctx, det, { showAxes })
      }
    }

    setLastDet(det)
    onDetection?.(det)
    const dt = performance.now() - t0
    setFps(dt > 0 ? Math.round(1000 / dt) : 0)

    rafRef.current = requestAnimationFrame(webcamLoop)
  }, [onDetection, running, showAxes, tracker, webcam.videoRef])

  const realsenseLoop = useCallback(() => {
    const srcCanvas = realsense.canvasRef.current
    const canvas = canvasRef.current
    if (!srcCanvas || !canvas) {
      rafRef.current = requestAnimationFrame(realsenseLoop)
      return
    }

    const w = srcCanvas.width
    const h = srcCanvas.height
    if (w < 2 || h < 2) {
      rafRef.current = requestAnimationFrame(realsenseLoop)
      return
    }

    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w
      canvas.height = h
      setVideoSize({ w, h })
    }

    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    if (!ctx) {
      rafRef.current = requestAnimationFrame(realsenseLoop)
      return
    }

    const t0 = performance.now()

    ctx.drawImage(srcCanvas, 0, 0, w, h)

    let det = null
    if (running && tracker) {
      try {
        det = tracker.detect(canvas, {})
      } catch (err) {
        console.warn("[track]", err)
        det = null
      }
      if (det) {
        tracker.drawDetection(ctx, det, { showAxes })
      }
    }

    setLastDet(det)
    onDetection?.(det)
    const dt = performance.now() - t0
    setFps(dt > 0 ? Math.round(1000 / dt) : 0)

    rafRef.current = requestAnimationFrame(realsenseLoop)
  }, [onDetection, running, showAxes, tracker, realsense.canvasRef])

  useEffect(() => {
    if (!active) {
      cancelAnimationFrame(rafRef.current)
      const canvas = canvasRef.current
      if (canvas) {
        const ctx = canvas.getContext("2d")
        ctx?.clearRect(0, 0, canvas.width, canvas.height)
      }
      return
    }

    const loopFn = source === "realsense" ? realsenseLoop : webcamLoop
    rafRef.current = requestAnimationFrame(loopFn)
    return () => cancelAnimationFrame(rafRef.current)
  }, [active, source, webcamLoop, realsenseLoop])

  const handleStart = () => {
    if (source === "realsense") {
      realsense.start()
    } else {
      webcam.start(webcam.deviceId || undefined)
    }
  }

  const handleStop = () => {
    setRunning(false)
    if (source === "realsense") {
      realsense.stop()
    } else {
      webcam.stop()
    }
  }

  const handleSourceChange = (newSource) => {
    setRunning(false)
    if (source === "realsense") {
      realsense.stop()
    } else {
      webcam.stop()
    }
    setSource(newSource)
  }

  const rows = [
    {
      k: "Source",
      v: source === "realsense" ? "RealSense D435i" : "Webcam",
    },
    {
      k: "Video",
      v: videoSize.w ? `${videoSize.w}×${videoSize.h}` : "—",
    },
    { k: "FPS", v: active ? (source === "realsense" ? realsense.fps : fps) || "—" : "—" },
    {
      k: "Marker",
      v: lastDet?.id
        ? `${lastDet.id}${lastDet.stable ? " ✓" : ""}`
        : "—",
    },
    {
      k: "Inliers",
      v: lastDet?.inliers != null ? String(lastDet.inliers) : "—",
    },
    {
      k: "Matches",
      v: lastDet?.matches != null ? String(lastDet.matches) : "—",
    },
    {
      k: "Stable",
      v:
        lastDet?.confidence != null
          ? `${lastDet.stable ? "yes" : "no"} · ${(lastDet.confidence * 100).toFixed(0)}%`
          : "—",
    },
    { k: "Distance", v: formatMeters(lastDet?.distanceM) },
    {
      k: "Roll",
      v: lastDet?.euler ? `${lastDet.euler.rollDeg.toFixed(1)}°` : "—",
    },
    {
      k: "Pitch",
      v: lastDet?.euler ? `${lastDet.euler.pitchDeg.toFixed(1)}°` : "—",
    },
    {
      k: "Yaw",
      v: lastDet?.euler ? `${lastDet.euler.yawDeg.toFixed(1)}°` : "—",
    },
  ]

  const canTrack = active && Boolean(tracker) && registeredCount > 0

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_280px]">
      <section className="flex flex-col gap-3">
        <div>
          <p className="mono-label">Live · Image Marker</p>
          <h2 className="mt-1 text-lg font-medium tracking-tight">Camera</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            1) Camera → 2) Tracking (detect bbox pattern).
          </p>
        </div>

        <div className="relative aspect-video w-full overflow-hidden border border-border bg-neutral-100">
          {source === "webcam" && (
            <video
              ref={webcam.videoRef}
              className="pointer-events-none absolute inset-0 size-full object-contain opacity-0"
              playsInline
              muted
              autoPlay
            />
          )}
          {source === "realsense" && (
            <canvas
              ref={realsense.canvasRef}
              className="pointer-events-none absolute inset-0 size-full opacity-0"
            />
          )}
          <canvas
            ref={canvasRef}
            className="absolute inset-0 size-full object-contain"
          />

          {!active && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-background/80">
              <p className="mono-label">Camera off</p>
              <p className="max-w-xs text-center text-sm text-muted-foreground">
                Chọn nguồn camera, bấm <b>Start</b>.
                {source === "webcam" && " Cho phép quyền Camera nếu trình duyệt hỏi."}
                {source === "realsense" && " Cần chạy python3 scripts/realsense-server.py trước."}
              </p>
            </div>
          )}

          {active && starting && (
            <div className="absolute inset-0 flex items-center justify-center bg-background/50">
              <p className="text-sm">Đang mở camera…</p>
            </div>
          )}

          {active && (
            <div className="absolute left-3 top-3 flex flex-col gap-1">
              <span className="border border-border bg-background/95 px-2 py-1 font-mono text-[10px] uppercase tracking-widest">
                {running
                  ? lastDet
                    ? `Lock · ${lastDet.id}`
                    : "Scanning…"
                  : "Preview"}
              </span>
              {videoSize.w > 0 && (
                <span className="border border-border bg-background/90 px-2 py-0.5 font-mono text-[9px] text-muted-foreground">
                  {videoSize.w}×{videoSize.h}
                </span>
              )}
              {source === "realsense" && realsense.connected && (
                <span className="border border-green-500 bg-green-500/10 px-2 py-0.5 font-mono text-[9px] text-green-600">
                  D435i connected
                </span>
              )}
            </div>
          )}
        </div>

        {error && (
          <div className="border border-border bg-muted/40 px-3 py-2 text-sm">
            <p className="mono-label mb-1">Camera error</p>
            <p>{error}</p>
          </div>
        )}
      </section>

      <aside className="flex flex-col gap-8">
        <section className="flex flex-col gap-4">
          <p className="mono-label">Controls</p>

          <div className="flex flex-col gap-1.5">
            <Label className="mono-label">Source</Label>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant={source === "webcam" ? "default" : "outline"}
                onClick={() => handleSourceChange("webcam")}
                disabled={active}
              >
                Webcam
              </Button>
              <Button
                size="sm"
                variant={source === "realsense" ? "default" : "outline"}
                onClick={() => handleSourceChange("realsense")}
                disabled={active}
              >
                D435i
              </Button>
            </div>
          </div>

          {source === "webcam" && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="cam-device" className="mono-label">
                Device
              </Label>
              <select
                id="cam-device"
                className="mono-select"
                value={webcam.deviceId}
                onChange={(e) => webcam.setDeviceId(e.target.value)}
              >
                <option value="">Default</option>
                {webcam.devices.map((d) => (
                  <option key={d.deviceId} value={d.deviceId}>
                    {d.label || `Camera ${d.deviceId.slice(0, 8)}`}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="self-start text-[11px] uppercase tracking-wider text-muted-foreground underline-offset-2 hover:underline"
                onClick={() => webcam.refreshDevices()}
              >
                Refresh devices
              </button>
            </div>
          )}

          {source === "realsense" && (
            <div className="flex flex-col gap-1.5">
              <Label className="mono-label">Server</Label>
              <p className="font-mono text-[11px] text-muted-foreground break-all">
                {REALSENSE_BACKEND_URL}/api/sensors/d435i/color/mjpeg
              </p>
              {realsense.calibration && (
                <div className="border border-border p-2 font-mono text-[10px] text-muted-foreground">
                  <p>fx={realsense.calibration.fx?.toFixed(1)} fy={realsense.calibration.fy?.toFixed(1)}</p>
                  <p>cx={realsense.calibration.cx?.toFixed(1)} cy={realsense.calibration.cy?.toFixed(1)}</p>
                  <p>FOV: {realsense.calibration.fovX?.toFixed(1)}°×{realsense.calibration.fovY?.toFixed(1)}°</p>
                </div>
              )}
            </div>
          )}

          {!active ? (
            <Button disabled={starting} onClick={handleStart}>
              {starting ? "Starting…" : `Start ${source === "realsense" ? "D435i" : "camera"}`}
            </Button>
          ) : (
            <Button variant="outline" onClick={handleStop}>
              Stop camera
            </Button>
          )}

          <Button
            variant={running ? "secondary" : "default"}
            disabled={!canTrack}
            onClick={() => setRunning((v) => !v)}
          >
            {running ? "Stop tracking" : "Start tracking"}
          </Button>

          {!tracker && (
            <p className="text-xs text-muted-foreground">
              Tracker chưa sẵn sàng — chờ OpenCV load xong.
            </p>
          )}
          {active && !running && (
            <p className="text-xs text-muted-foreground">
              Camera đang preview. Bấm <b>Start tracking</b> để nhận diện thùng.
            </p>
          )}

          <div className="flex items-center justify-between gap-3 border-t border-border pt-4">
            <Label htmlFor="show-axes" className="text-sm">
              Axes
            </Label>
            <Switch
              id="show-axes"
              checked={showAxes}
              onCheckedChange={onShowAxesChange}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="box-depth" className="mono-label">
              Box depth (cm)
            </Label>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="xs"
                variant="outline"
                className="min-w-8 rounded-none px-0"
                onClick={() =>
                  setBoxDepthM((v) =>
                    Math.max(0, Math.round((v * 100 - BOX_DEPTH_STEP_CM) * 10) / 1000)
                  )
                }
                aria-label="Giảm độ sâu box"
              >
                −
              </Button>
              <input
                id="box-depth"
                type="number"
                min={0}
                max={BOX_DEPTH_MAX_CM}
                step={BOX_DEPTH_STEP_CM}
                value={Math.round(boxDepthM * 1000) / 10}
                onChange={(e) => {
                  const cm = Number(e.target.value)
                  if (Number.isNaN(cm)) return
                  setBoxDepthM(
                    Math.min(BOX_DEPTH_MAX_CM, Math.max(0, cm)) / 100
                  )
                }}
                className="h-7 w-full min-w-0 rounded-none border border-input bg-transparent px-1.5 text-center font-mono text-xs outline-none focus-visible:border-ring"
              />
              <Button
                type="button"
                size="xs"
                variant="outline"
                className="min-w-8 rounded-none px-0"
                onClick={() =>
                  setBoxDepthM((v) =>
                    Math.min(
                      BOX_DEPTH_MAX_CM / 100,
                      Math.round((v * 100 + BOX_DEPTH_STEP_CM) * 10) / 1000
                    )
                  )
                }
                aria-label="Tăng độ sâu box"
              >
                +
              </Button>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Extrude bbox detect vào sau tag thành box 3D. 0 = tắt.
            </p>
          </div>
        </section>

        <section className="flex flex-col gap-3">
          <p className="mono-label">Detection</p>
          <dl className="flex flex-col border border-border">
            {rows.map((row, i) => (
              <div
                key={row.k}
                className={`flex items-center justify-between gap-3 px-3 py-2.5 text-sm ${
                  i > 0 ? "border-t border-border" : ""
                }`}
              >
                <dt className="text-muted-foreground">{row.k}</dt>
                <dd className="font-mono text-xs">{row.v}</dd>
              </div>
            ))}
          </dl>
          {lastDet?.tvec && (
            <p className="font-mono text-[11px] text-muted-foreground">
              <span className="text-muted-foreground">t = [</span>
              <span style={{ color: "#ef4444" }} title="tx (X) m">
                {lastDet.tvec[0]?.toFixed(3)}
              </span>
              <span className="text-muted-foreground">, </span>
              <span style={{ color: "#22c55e" }} title="ty (Y) m">
                {lastDet.tvec[1]?.toFixed(3)}
              </span>
              <span className="text-muted-foreground">, </span>
              <span style={{ color: "#3b82f6" }} title="tz (Z) m">
                {lastDet.tvec[2]?.toFixed(3)}
              </span>
              <span className="text-muted-foreground">] m</span>
              <span className="ml-2 text-[10px] tracking-wide">
                <span style={{ color: "#ef4444" }}>X</span>
                <span className="text-muted-foreground">·</span>
                <span style={{ color: "#22c55e" }}>Y</span>
                <span className="text-muted-foreground">·</span>
                <span style={{ color: "#3b82f6" }}>Z</span>
              </span>
            </p>
          )}
        </section>
      </aside>
    </div>
  )
}
