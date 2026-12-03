"use client"

import { useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  MARKER_ID,
  MARKER_LABEL,
  MARKER_LABEL_VI,
  DEFAULT_MARKER_SIZE_M,
  generateMarkerDataUrl,
} from "@/lib/image-marker"

/**
 * Image Marker library — one carton photo (no AprilTag).
 * Upload ảnh thùng → tự đăng ký ORB tracker → nhận diện real-time.
 */
export function MarkerLibrary({
  markers,
  onChange,
  onRegisterAll,
  opencvReady,
  readyToSeed = true,
}) {
  const fileRef = useRef(null)
  const [sizeM, setSizeM] = useState(String(DEFAULT_MARKER_SIZE_M))
  const [busy, setBusy] = useState(false)

  const marker = markers.find((m) => m.id === MARKER_ID) || markers[0] || null
  const physicalSize = Number(sizeM) || DEFAULT_MARKER_SIZE_M

  const makeEntry = (dataUrl, w) => ({
    id: MARKER_ID,
    name: `${MARKER_LABEL} · ${MARKER_LABEL_VI}`,
    dataUrl,
    widthM: w,
    heightM: w,
  })

  /** Keep stored size in sync with size input (for correct PnP). */
  const withCurrentSize = (entry) => ({
    ...entry,
    widthM: physicalSize,
    heightM: physicalSize,
  })

  const handleGenerate = async ({ register = false, openDisplay = false } = {}) => {
    const dataUrl = generateMarkerDataUrl(MARKER_ID, 768)
    const entry = makeEntry(dataUrl, physicalSize)
    onChange([entry])
    toast.success("Đã tạo pattern thùng (ORB-rich)")

    if (register || openDisplay) {
      await registerAndMaybeDisplay(entry, openDisplay)
    }
  }

  const handleFile = async (file) => {
    if (!file) return
    const dataUrl = await readFileAsDataUrl(file)
    const entry = makeEntry(dataUrl, physicalSize)
    onChange([entry])
    toast.success("Đã upload ảnh thùng")
    await registerAndMaybeDisplay(entry, false)
  }

  const registerAndMaybeDisplay = async (entry, openDisplay) => {
    if (!opencvReady) {
      toast.error("Chờ OpenCV load xong rồi bấm Đăng ký / Demo")
      return
    }
    const listEntry = withCurrentSize(entry || marker)
    if (!listEntry?.dataUrl) {
      toast.error("Tạo / upload ảnh thùng trước")
      return
    }
    setBusy(true)
    try {
      onChange([listEntry])
      // Pass entry directly — no race with React state
      await onRegisterAll([listEntry])
      toast.success("Đã đăng ký ORB tracker — sang tab Live để detect")
      if (openDisplay) {
        openPatternDisplay(listEntry.dataUrl)
      }
    } catch (err) {
      toast.error(err?.message || "Register failed")
    } finally {
      setBusy(false)
    }
  }

  const handleRegister = async () => {
    if (!markers.length && !marker) {
      toast.error("Tạo / upload ảnh thùng trước")
      return
    }
    await registerAndMaybeDisplay(marker, false)
  }

  const handleDemo = async () => {
    await handleGenerate({ register: true, openDisplay: true })
  }

  const printSheet = () => {
    if (!marker) {
      toast.error("Chưa có ảnh marker")
      return
    }
    openPatternDisplay(marker.dataUrl, { print: true })
  }



  return (
    <div className="flex flex-col gap-10">
      <section className="flex flex-col gap-5">
        <div>
          <p className="mono-label">Image Marker · ORB</p>
          <h2 className="mt-1 text-lg font-medium tracking-tight">
            1 ảnh thùng
          </h2>
          <p className="mt-1 max-w-xl text-sm text-muted-foreground">
            <b>Upload ảnh</b> thùng → tự đăng ký ORB tracker → tab Live → Start
            tracking. Hướng webcam vào ảnh thùng thật → nhận diện.
          </p>
        </div>

        <div className="grid gap-4 border border-border p-5 sm:grid-cols-[1fr_auto] sm:items-end">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="size" className="mono-label">
              Cỡ in / cạnh (m)
            </Label>
            <Input
              id="size"
              type="number"
              min="0.02"
              step="0.01"
              value={sizeM}
              onChange={(e) => setSizeM(e.target.value)}
              className="max-w-[180px] rounded-none"
            />
            <p className="text-[11px] text-muted-foreground">
              Kích thước vật lý vùng pattern trên thùng (để ước lượng khoảng
              cách). Demo trên màn ~15–25 cm → nhập 0.15–0.25.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={handleDemo} disabled={busy || !opencvReady}>
              {busy ? "Đang setup…" : "Demo camera"}
            </Button>
            <Button
              variant="outline"
              onClick={() => handleGenerate()}
              disabled={busy}
            >
              Tạo pattern
            </Button>
            <Button
              variant="outline"
              onClick={() => fileRef.current?.click()}
            >
              Upload ảnh
            </Button>
            <Button
              variant="outline"
              onClick={handleRegister}
              disabled={busy || !opencvReady}
            >
              {busy ? "Đang đăng ký…" : "Đăng ký tracker"}
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                marker
                  ? openPatternDisplay(marker.dataUrl)
                  : toast.error("Chưa có pattern")
              }
              disabled={!marker}
            >
              Hiện full màn
            </Button>
            <Button variant="outline" onClick={printSheet} disabled={!marker}>
              In
            </Button>
            <Button variant="ghost" onClick={() => onChange([])}>
              Xóa
            </Button>
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <p className="mono-label">Preview marker</p>
        <div className="mx-auto w-full max-w-sm border border-border">
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="font-mono text-[10px] uppercase tracking-wider">
              {MARKER_LABEL} · {MARKER_LABEL_VI}
            </span>
            {marker && (
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-[10px] text-muted-foreground hover:text-foreground"
              >
                ×
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="group relative aspect-square w-full bg-muted/30"
          >
            {marker ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={marker.dataUrl}
                alt={marker.name}
                className="size-full object-contain p-3"
              />
            ) : (
              <div className="flex size-full flex-col items-center justify-center gap-2">
                <span className="font-mono text-sm text-foreground/20">
                  CARTON
                </span>
                <span className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  Click upload hoặc Demo camera
                </span>
              </div>
            )}
          </button>
          <div className="flex border-t border-border">
            <button
              type="button"
              onClick={() => handleGenerate()}
              className="flex-1 py-2 text-[10px] uppercase tracking-wider hover:bg-muted"
            >
              Tạo pattern
            </button>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="flex-1 border-l border-border py-2 text-[10px] uppercase tracking-wider hover:bg-muted"
            >
              Upload ảnh
            </button>
          </div>
        </div>

        {marker?.keypointCount != null && (
          <p className="text-center font-mono text-[11px] text-muted-foreground">
            ORB keypoints: {marker.keypointCount}
          </p>
        )}

        <div className="border border-border p-4 text-sm text-muted-foreground">
          <p className="font-medium text-foreground">Quy trình demo nhanh</p>
          <ol className="mt-2 list-inside list-decimal space-y-1 text-[13px]">
            <li>
              Bấm <b>Upload ảnh</b> chọn ảnh thùng cần nhận diện (ảnh sẽ tự
              đăng ký ORB tracker).
            </li>
            <li>
              Tab <b>Live</b> → Start camera → Start tracking → hướng cam vào
              ảnh thùng.
            </li>
            <li>
              Nhập <b>cỡ in (m)</b> đúng kích thước thật trên thùng để{" "}
              <code className="font-mono">t</code> chính xác hơn.
            </li>
          </ol>
        </div>
      </section>

      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => {
          handleFile(e.target.files?.[0])
          e.target.value = ""
        }}
      />
    </div>
  )
}

/**
 * Fullscreen / print window so the user can point a webcam at the pattern.
 * @param {string} dataUrl
 * @param {{ print?: boolean }} [opts]
 */
export function openPatternDisplay(dataUrl, opts = {}) {
  if (!dataUrl) return
  const win = window.open("", "_blank", "noopener,noreferrer")
  if (!win) {
    toast.error("Trình duyệt chặn popup — cho phép popup rồi thử lại")
    return
  }
  const printOnLoad = opts.print ? "onload=()=>print()" : ""
  win.document.write(`<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8"/>
  <title>Image Marker · Pattern</title>
  <style>
    * { box-sizing: border-box; margin: 0; }
    html, body {
      min-height: 100%;
      background: #fff;
      color: #0a0a0a;
      font-family: system-ui, sans-serif;
    }
    body {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 16px;
      padding: 24px;
    }
    .hint {
      font-size: 12px;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: #666;
      text-align: center;
    }
    img {
      width: min(92vmin, 720px);
      height: min(92vmin, 720px);
      object-fit: contain;
      border: 3px solid #0a0a0a;
      image-rendering: auto;
      background: #fff;
    }
    .tip {
      max-width: 36rem;
      font-size: 13px;
      color: #444;
      text-align: center;
      line-height: 1.5;
    }
    @media print {
      .hint, .tip { display: none; }
      img { border: none; width: 140mm; height: 140mm; }
    }
  </style>
</head>
<body ${printOnLoad}>
  <div class="hint">Image Marker · ORB · mũi tên hướng lên · camera quay khung này</div>
  <img src="${dataUrl}" alt="Image Marker pattern" />
  <p class="tip">
    Giữ pattern phẳng, đủ sáng, không lóa. Tab app → Live → Start tracking.
    Đo cạnh vuông thật (m) và nhập lại ở Library để khoảng cách PnP đúng.
  </p>
</body>
</html>`)
  win.document.close()
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result))
    r.onerror = () => reject(new Error("read failed"))
    r.readAsDataURL(file)
  })
}
