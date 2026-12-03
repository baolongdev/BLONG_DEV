"use client"

import { useMemo, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"
import {
  DEFAULT_CAMERA_CALIB,
  cloneCameraCalib,
  exportCameraCalib,
  fitCalibFromKnownDistance,
  fitFovFromKnownDistance,
  fxFromFov,
  intrinsicsFromFov,
  parseCameraCalibInput,
  resolveCameraCalib,
} from "@/lib/image-marker"

/**
 * Full camera calibration UI: FOV / K / dist, fit-from-distance, import/export.
 */
export function CameraCalibPanel({
  calib: calibProp,
  onChange,
  onApply,
  onReset,
  frameSize,
  lastTvec,
  markerSizeM,
}) {
  const calib = useMemo(
    () => cloneCameraCalib(calibProp || DEFAULT_CAMERA_CALIB),
    [calibProp]
  )

  const [trueDistM, setTrueDistM] = useState("0.30")
  const [metric, setMetric] = useState("distance")
  const [importText, setImportText] = useState("")
  const [fitMode, setFitMode] = useState("intrinsics") // keep mode after fit

  const previewW = frameSize?.w > 0 ? frameSize.w : calib.calibWidth
  const previewH = frameSize?.h > 0 ? frameSize.h : calib.calibHeight
  const resolved = resolveCameraCalib(previewW, previewH, calib)

  const measuredDist =
    lastTvec && lastTvec.length >= 3
      ? metric === "z"
        ? Math.abs(lastTvec[2])
        : Math.hypot(lastTvec[0], lastTvec[1], lastTvec[2])
      : null

  const patch = (partial) => {
    const next = {
      ...calib,
      ...partial,
      distCoeffs:
        partial.distCoeffs != null
          ? [...partial.distCoeffs]
          : [...calib.distCoeffs],
    }
    onChange(next)
  }

  const setDist = (i, v) => {
    const d = [...calib.distCoeffs]
    d[i] = v
    patch({ distCoeffs: d })
  }

  const runFit = () => {
    try {
      const args = {
        frameW: previewW,
        frameH: previewH,
        calib,
        measuredTvec: lastTvec,
        trueDistanceM: Number(trueDistM),
        metric,
      }
      const result =
        fitMode === "fov"
          ? fitFovFromKnownDistance(args)
          : fitCalibFromKnownDistance(args)
      onChange(result.cameraCalib)
      onApply?.(result.cameraCalib)
      toast.success(
        `Calib OK: đo ${result.meta.measuredM.toFixed(3)} m → thật ${result.meta.trueDistanceM.toFixed(3)} m · scale×${result.meta.scale.toFixed(3)} · FOV≈${result.meta.after.fovDeg.toFixed(1)}°`
      )
    } catch (err) {
      toast.error(err?.message || "Fit calib failed")
    }
  }

  const doImport = () => {
    try {
      const next = parseCameraCalibInput(importText)
      onChange(next)
      onApply?.(next)
      toast.success(
        next.mode === "intrinsics"
          ? `Import K: fx=${next.fx.toFixed(1)} @ ${next.calibWidth}×${next.calibHeight}`
          : `Import FOV ${next.fovDeg}°`
      )
    } catch (err) {
      toast.error(err?.message || "Import failed")
    }
  }

  const doExport = async () => {
    const payload = exportCameraCalib(calib, {
      w: previewW,
      h: previewH,
    })
    const text = JSON.stringify(payload, null, 2)
    setImportText(text)
    try {
      await navigator.clipboard?.writeText(text)
      toast.success("Đã copy JSON calib vào clipboard")
    } catch {
      toast.message("JSON đã điền vào ô Import/Export (copy thủ công)")
    }
  }

  const fillFromLive = () => {
    if (!(frameSize?.w > 0)) {
      toast.error("Bật camera (tab Live) để lấy size frame")
      return
    }
    const base = intrinsicsFromFov(frameSize.w, frameSize.h, calib.fovDeg)
    patch({
      ...base,
      distCoeffs: [...calib.distCoeffs],
    })
    toast.success(`K @ live ${frameSize.w}×${frameSize.h}`)
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <p className="mono-label">Camera calibration</p>
        <h2 className="mt-1 text-lg font-medium tracking-tight">
          Chỉnh K / FOV cho đúng khoảng cách
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          PnP dùng ma trận camera → sai FOV/`fx` sẽ làm <b>t</b> / distance sai.
          Cách nhanh: track marker → đo thật bằng thước →{" "}
          <b>Fit theo khoảng cách</b>.
        </p>
      </div>

      {/* ── Quick fit from tape measure ── */}
      <section className="flex flex-col gap-4 border border-border p-5">
        <div>
          <p className="mono-label">1 · Fit nhanh (khuyến nghị)</p>
          <p className="mt-1 text-[13px] text-muted-foreground">
            Marker size trong Library phải đúng (vd. 0.15 m)
            {markerSizeM != null ? ` · hiện ${markerSizeM} m` : ""}. Đặt marker
            vuông góc camera, đo khoảng cách camera→marker bằng thước.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label className="mono-label">Khoảng cách thật (m)</Label>
            <Input
              type="number"
              min="0.05"
              step="0.01"
              value={trueDistM}
              onChange={(e) => setTrueDistM(e.target.value)}
              className="rounded-none font-mono"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label className="mono-label">Metric so khớp</Label>
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                variant={metric === "distance" ? "default" : "outline"}
                onClick={() => setMetric("distance")}
              >
                ‖t‖
              </Button>
              <Button
                type="button"
                size="sm"
                variant={metric === "z" ? "default" : "outline"}
                onClick={() => setMetric("z")}
              >
                |tz|
              </Button>
            </div>
          </div>
        </div>

        <div className="border border-border bg-muted/30 p-3 font-mono text-[11px] leading-relaxed">
          <p>
            Đo được:{" "}
            {measuredDist != null ? (
              <span className="text-foreground">
                {measuredDist.toFixed(3)} m
                {lastTvec && (
                  <>
                    {" "}
                    · t=[
                    <span style={{ color: "#ef4444" }}>
                      {lastTvec[0].toFixed(3)}
                    </span>
                    ,{" "}
                    <span style={{ color: "#22c55e" }}>
                      {lastTvec[1].toFixed(3)}
                    </span>
                    ,{" "}
                    <span style={{ color: "#3b82f6" }}>
                      {lastTvec[2].toFixed(3)}
                    </span>
                    ]
                  </>
                )}
              </span>
            ) : (
              <span className="text-muted-foreground">
                — (tab Live → Start tracking, giữ detect)
              </span>
            )}
          </p>
          <p className="mt-1 text-muted-foreground">
            Frame: {previewW}×{previewH}
            {frameSize?.w > 0 ? " · live" : " · ref"} · marker size{" "}
            {markerSizeM != null ? `${markerSizeM} m` : "—"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="mono-label mr-1">Lưu kết quả dạng</span>
          <Button
            type="button"
            size="sm"
            variant={fitMode === "intrinsics" ? "default" : "outline"}
            onClick={() => setFitMode("intrinsics")}
          >
            K (fx/fy)
          </Button>
          <Button
            type="button"
            size="sm"
            variant={fitMode === "fov" ? "default" : "outline"}
            onClick={() => setFitMode("fov")}
          >
            FOV
          </Button>
          <Button
            type="button"
            onClick={runFit}
            disabled={measuredDist == null}
            className="ml-auto"
          >
            Fit + Apply
          </Button>
        </div>
      </section>

      {/* ── Mode FOV / Intrinsics ── */}
      <section className="flex flex-col gap-4 border border-border p-5">
        <p className="mono-label">2 · Chỉnh tay</p>
        <div className="flex gap-2">
          <Button
            type="button"
            size="sm"
            variant={calib.mode === "fov" ? "default" : "outline"}
            onClick={() => patch({ mode: "fov" })}
          >
            FOV
          </Button>
          <Button
            type="button"
            size="sm"
            variant={calib.mode === "intrinsics" ? "default" : "outline"}
            onClick={() => patch({ mode: "intrinsics" })}
          >
            Intrinsics (K)
          </Button>
        </div>

        {calib.mode === "fov" ? (
          <>
            <NumberSlider
              label="Horizontal FOV (°)"
              value={calib.fovDeg}
              min={20}
              max={120}
              step={0.5}
              onChange={(v) => patch({ fovDeg: Number(v.toFixed(1)) })}
            />
            <NumberSlider
              label="Principal cx ratio"
              value={calib.cxRatio}
              min={0.35}
              max={0.65}
              step={0.001}
              onChange={(v) => patch({ cxRatio: Number(v.toFixed(3)) })}
            />
            <NumberSlider
              label="Principal cy ratio"
              value={calib.cyRatio}
              min={0.35}
              max={0.65}
              step={0.001}
              onChange={(v) => patch({ cyRatio: Number(v.toFixed(3)) })}
            />
            <p className="text-[11px] text-muted-foreground">
              Webcam laptop ~60–75° · wide/robot ~90–110°. Tăng FOV → khoảng
              cách ước lượng giảm.
            </p>
          </>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3">
              <NumField
                label="calib width"
                value={calib.calibWidth}
                step={1}
                min={1}
                onChange={(v) => patch({ calibWidth: v })}
              />
              <NumField
                label="calib height"
                value={calib.calibHeight}
                step={1}
                min={1}
                onChange={(v) => patch({ calibHeight: v })}
              />
              <NumField
                label="fx"
                value={calib.fx}
                step={0.1}
                min={1}
                onChange={(v) => patch({ fx: v })}
              />
              <NumField
                label="fy"
                value={calib.fy}
                step={0.1}
                min={1}
                onChange={(v) => patch({ fy: v })}
              />
              <NumField
                label="cx"
                value={calib.cx}
                step={0.1}
                min={0}
                onChange={(v) => patch({ cx: v })}
              />
              <NumField
                label="cy"
                value={calib.cy}
                step={0.1}
                min={0}
                onChange={(v) => patch({ cy: v })}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  const w = calib.calibWidth || 1280
                  const h = calib.calibHeight || 720
                  const base = intrinsicsFromFov(w, h, calib.fovDeg)
                  patch({
                    ...base,
                    distCoeffs: [...calib.distCoeffs],
                  })
                }}
              >
                Fill K from FOV ({calib.fovDeg}°)
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={fillFromLive}
              >
                Use live frame size
              </Button>
            </div>
          </>
        )}

        <div className="flex flex-col gap-3 border-t border-border pt-4">
          <p className="mono-label">Distortion [k1 k2 p1 p2 k3]</p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {["k1", "k2", "p1", "p2", "k3"].map((name, i) => (
              <NumField
                key={name}
                label={name}
                value={calib.distCoeffs[i] ?? 0}
                step={0.0001}
                onChange={(v) => setDist(i, v)}
              />
            ))}
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="w-fit"
            onClick={() => patch({ distCoeffs: [0, 0, 0, 0, 0] })}
          >
            Zero distortion
          </Button>
        </div>

        <div className="border border-border bg-muted/30 p-3 font-mono text-[11px] leading-relaxed">
          <p className="mono-label mb-2 text-muted-foreground">
            Resolved @ {previewW}×{previewH}
          </p>
          <p>
            fx={resolved.meta.fx?.toFixed(1)} · fy=
            {resolved.meta.fy?.toFixed(1)}
          </p>
          <p>
            cx={resolved.meta.cx?.toFixed(1)} · cy=
            {resolved.meta.cy?.toFixed(1)}
          </p>
          <p>
            FOV≈
            {resolved.meta.fovDeg != null
              ? `${Number(resolved.meta.fovDeg).toFixed(1)}°`
              : "—"}{" "}
            · mode={resolved.meta.mode}
          </p>
          <p className="mt-1 text-muted-foreground">
            dist=[{resolved.dist.map((v) => v.toFixed(4)).join(", ")}]
          </p>
          {calib.mode === "fov" && (
            <p className="mt-1 text-muted-foreground">
              fx≈{fxFromFov(previewW, calib.fovDeg)?.toFixed(1)} (từ FOV)
            </p>
          )}
        </div>
      </section>

      {/* ── Import / export ── */}
      <section className="flex flex-col gap-3 border border-border p-5">
        <p className="mono-label">3 · Import / Export JSON</p>
        <p className="text-[12px] text-muted-foreground">
          Dán JSON OpenCV (<code className="font-mono">camera_matrix.data</code>
          , <code className="font-mono">distortion_coefficients</code>) hoặc
          format app (fx, fy, cx, cy, width, height).
        </p>
        <textarea
          value={importText}
          onChange={(e) => setImportText(e.target.value)}
          rows={8}
          spellCheck={false}
          placeholder={`{\n  "fx": 900,\n  "fy": 900,\n  "cx": 640,\n  "cy": 360,\n  "width": 1280,\n  "height": 720,\n  "distCoeffs": [0,0,0,0,0]\n}`}
          className="w-full resize-y rounded-none border border-border bg-background p-3 font-mono text-[11px] outline-none focus-visible:border-ring"
        />
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={doImport}>
            Import + Apply
          </Button>
          <Button type="button" size="sm" variant="outline" onClick={doExport}>
            Export / Copy
          </Button>
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          onClick={() => {
            onApply?.(calib)
            toast.success("Camera calib applied + saved")
          }}
        >
          Apply calib
        </Button>
        {onReset && (
          <Button type="button" variant="outline" onClick={onReset}>
            Reset defaults
          </Button>
        )}
      </div>

      <div className="border border-border p-4 text-[13px] text-muted-foreground">
        <p className="font-medium text-foreground">Checklist calib đúng</p>
        <ol className="mt-2 list-inside list-decimal space-y-1">
          <li>Library: cỡ marker (m) = cạnh thật in/màn hình.</li>
          <li>Live: Start camera + tracking, marker gần vuông góc.</li>
          <li>Đo thước camera → marker (m), nhập ô trên → Fit + Apply.</li>
          <li>Kiểm tra lại ‖t‖ ≈ khoảng cách thật (± vài %).</li>
          <li>Muốn tinh chỉnh: chỉnh FOV tay (↑ FOV → distance ↓).</li>
        </ol>
      </div>
    </div>
  )
}

function NumField({ label, value, onChange, step = 1, min, max }) {
  return (
    <div className="flex flex-col gap-1">
      <Label className="mono-label">{label}</Label>
      <Input
        type="number"
        step={step}
        min={min}
        max={max}
        value={Number.isFinite(value) ? value : 0}
        onChange={(e) => {
          const n = Number(e.target.value)
          onChange(Number.isFinite(n) ? n : 0)
        }}
        className="rounded-none font-mono text-xs"
      />
    </div>
  )
}

function NumberSlider({ label, value, min, max, step, onChange }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex justify-between gap-2">
        <span className="mono-label">{label}</span>
        <span className="font-mono text-xs">{value}</span>
      </div>
      <Slider
        min={min}
        max={max}
        step={step}
        value={[value]}
        onValueChange={(vals) =>
          onChange(Number(Array.isArray(vals) ? vals[0] : vals))
        }
      />
    </div>
  )
}
