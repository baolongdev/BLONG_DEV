"use client"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"

import { CameraCalibPanel } from "./camera-calib-panel"

/**
 * @param {"all"|"tracker"|"calib"} [section="all"]
 */
export function SettingsPanel({
  options,
  onChange,
  onApply,
  onResetCalib,
  onApplyCalib,
  frameSize,
  lastTvec,
  markerSizeM,
  section = "all",
}) {
  const showTracker = section === "all" || section === "tracker"
  const showCalib = section === "all" || section === "calib"

  return (
    <section className="flex flex-col gap-8">
      {section !== "calib" && (
        <div>
          <p className="mono-label">Settings</p>
          <h2 className="mt-1 text-lg font-medium tracking-tight">
            Image Marker · ORB
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {showTracker && showCalib
              ? "Tracker thresholds + camera calibration."
              : showTracker
                ? "Ngưỡng ORB / matching. Calib camera nằm tab Calib."
                : "Camera calibration."}
          </p>
        </div>
      )}

      {showTracker && (
        <div className="flex flex-col gap-6 border border-border p-5">
          <p className="mono-label">Tracker</p>
          <NumberSlider
            label="ORB features"
            value={options.nFeatures}
            min={500}
            max={3000}
            step={100}
            onChange={(v) => onChange({ nFeatures: v })}
          />
          <NumberSlider
            label="Lowe ratio"
            value={options.ratioThresh}
            min={0.55}
            max={0.9}
            step={0.01}
            onChange={(v) => onChange({ ratioThresh: Number(v.toFixed(2)) })}
          />
          <NumberSlider
            label="Min matches"
            value={options.minMatches}
            min={8}
            max={60}
            step={1}
            onChange={(v) => onChange({ minMatches: v })}
          />
          <NumberSlider
            label="Min inliers"
            value={options.minInliers}
            min={8}
            max={40}
            step={1}
            onChange={(v) => onChange({ minInliers: v })}
          />
          <NumberSlider
            label="Score margin"
            value={options.scoreMargin ?? 1.25}
            min={1.05}
            max={2}
            step={0.05}
            onChange={(v) => onChange({ scoreMargin: Number(v.toFixed(2)) })}
          />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="axis" className="mono-label">
              Axis length (m)
            </Label>
            <Input
              id="axis"
              type="number"
              min="0.02"
              step="0.01"
              value={options.axisLengthM}
              onChange={(e) =>
                onChange({ axisLengthM: Number(e.target.value) || 0.08 })
              }
              className="rounded-none"
            />
          </div>
        </div>
      )}

      {showCalib && (
        <CameraCalibPanel
          calib={options.cameraCalib}
          frameSize={frameSize}
          lastTvec={lastTvec}
          markerSizeM={markerSizeM}
          onChange={(cameraCalib) =>
            onChange({
              cameraCalib,
              fovDeg: cameraCalib.fovDeg,
            })
          }
          onApply={(cameraCalib) => {
            if (onApplyCalib) onApplyCalib(cameraCalib)
            else onApply?.()
          }}
          onReset={onResetCalib}
        />
      )}

      {showTracker && (
        <Button onClick={onApply}>Apply tracker settings</Button>
      )}
    </section>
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
