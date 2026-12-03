"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useOpenCV } from "@/hooks/use-opencv"
import {
  DEFAULT_CAMERA_CALIB,
  DEFAULT_TRACKER_OPTIONS,
  ImageMarkerTracker,
  loadCameraCalibFromStorage,
  loadImage,
  loadMarkersFromStorage,
  saveCameraCalibToStorage,
  saveMarkersToStorage,
} from "@/lib/image-marker"

import { LiveTracker } from "./live-tracker"
import { MarkerLibrary } from "./marker-library"
import { SettingsPanel } from "./settings-panel"
import { StatusPills } from "./status-pills"

export function ImageMarkerApp() {
  const {
    cv,
    status: opencvStatus,
    error: opencvError,
    hint: opencvHint,
    reload: reloadOpenCV,
  } = useOpenCV()

  /** @type {React.MutableRefObject<ImageMarkerTracker | null>} */
  const trackerRef = useRef(null)

  const [markers, setMarkers] = useState([])
  const [registeredMeta, setRegisteredMeta] = useState([])
  const [options, setOptions] = useState(() => ({
    ...DEFAULT_TRACKER_OPTIONS,
    cameraCalib: {
      ...DEFAULT_CAMERA_CALIB,
      distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
    },
  }))
  const [showAxes, setShowAxes] = useState(true)
  const [trackingId, setTrackingId] = useState(null)
  const [lastTvec, setLastTvec] = useState(null)
  const [cameraActive, setCameraActive] = useState(false)
  const [liveFrameSize, setLiveFrameSize] = useState({ w: 0, h: 0 })
  const [hydrated, setHydrated] = useState(false)
  const [trackerEpoch, setTrackerEpoch] = useState(0)
  const [trackerError, setTrackerError] = useState(null)

  useEffect(() => {
    setMarkers(loadMarkersFromStorage())
    const calib = loadCameraCalibFromStorage()
    setOptions((prev) => ({
      ...prev,
      fovDeg: calib.fovDeg ?? prev.fovDeg,
      cameraCalib: calib,
    }))
    setHydrated(true)
  }, [])

  useEffect(() => {
    if (!hydrated) return
    saveMarkersToStorage(markers)
  }, [markers, hydrated])

  useEffect(() => {
    if (!hydrated) return
    saveCameraCalibToStorage(options.cameraCalib)
  }, [options.cameraCalib, hydrated])

  useEffect(() => {
    if (!cv || !hydrated) return
    setTrackerError(null)
    try {
      // Hydrate calib from storage before constructing so PnP uses saved K
      const tracker = new ImageMarkerTracker(cv, options)
      trackerRef.current = tracker
      setTrackerEpoch((n) => n + 1)
    } catch (err) {
      trackerRef.current = null
      setTrackerError(err?.message || String(err))
    }
    return () => {
      trackerRef.current?.dispose()
      trackerRef.current = null
    }
    // Only recreate when OpenCV module is ready (after storage hydrate).
    // Settings / calib updates go through setOptions + Apply.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cv, hydrated])

  /**
   * @param {typeof markers | undefined} [overrideMarkers]
   *        Optional list so demo gen→register works without waiting for state.
   */
  const registerAll = useCallback(
    async (overrideMarkers) => {
      const tracker = trackerRef.current
      if (!tracker) throw new Error("Tracker not ready")
      tracker.clearMarkers()
      tracker.setOptions(options)
      const meta = []
      const source =
        Array.isArray(overrideMarkers) && overrideMarkers.length
          ? overrideMarkers
          : markers
      // Single-marker mode: at most one template
      const list = source.slice(0, 1)

      for (const m of list) {
        const img = await loadImage(m.dataUrl)
        meta.push(
          tracker.registerMarker({
            id: m.id,
            name: m.name,
            image: img,
            widthM: m.widthM,
            heightM: m.heightM,
          })
        )
      }
      setRegisteredMeta(meta)
      setMarkers(() => {
        const only = list[0]
        if (!only) return []
        const hit = meta.find((x) => x.id === only.id)
        return [
          {
            ...only,
            keypointCount: hit?.keypointCount ?? only.keypointCount,
          },
        ]
      })
      return meta
    },
    [markers, options]
  )

  // Auto re-register markers loaded from storage or changed by user
  const autoRegisteredEpochRef = useRef(0)
  useEffect(() => {
    if (!hydrated || trackerEpoch === 0) return
    if (!markers.length || !trackerRef.current) return
    // Only re-register once per tracker epoch to avoid loops
    if (autoRegisteredEpochRef.current === trackerEpoch) return
    autoRegisteredEpochRef.current = trackerEpoch
    registerAll().catch((err) => {
      toast.error(err?.message || "Auto re-register failed")
    })
  }, [hydrated, trackerEpoch, markers.length, registerAll])

  const applySettings = useCallback(() => {
    trackerRef.current?.setOptions(options)
    saveCameraCalibToStorage(options.cameraCalib)
    toast.success("Settings + camera calib applied")
  }, [options])

  /** Apply only camera calib (from Fit / Import / Apply calib). */
  const applyCalib = useCallback((cameraCalib) => {
    const calib = cameraCalib || options.cameraCalib
    setOptions((prev) => ({
      ...prev,
      fovDeg: calib.fovDeg ?? prev.fovDeg,
      cameraCalib: {
        ...calib,
        distCoeffs: [...(calib.distCoeffs || [0, 0, 0, 0, 0])],
      },
    }))
    trackerRef.current?.setOptions({
      fovDeg: calib.fovDeg,
      cameraCalib: calib,
    })
    saveCameraCalibToStorage(calib)
  }, [options.cameraCalib])

  // Keep tracker PnP in sync when calib edits (no need to re-register markers)
  useEffect(() => {
    if (!hydrated || !trackerRef.current) return
    trackerRef.current.setOptions({
      fovDeg: options.cameraCalib?.fovDeg ?? options.fovDeg,
      cameraCalib: options.cameraCalib,
    })
  }, [options.cameraCalib, options.fovDeg, hydrated, trackerEpoch])

  const resetCalib = useCallback(() => {
    const calib = {
      ...DEFAULT_CAMERA_CALIB,
      distCoeffs: [...DEFAULT_CAMERA_CALIB.distCoeffs],
    }
    setOptions((prev) => ({
      ...prev,
      fovDeg: calib.fovDeg,
      cameraCalib: calib,
    }))
    trackerRef.current?.setOptions({ fovDeg: calib.fovDeg, cameraCalib: calib })
    saveCameraCalibToStorage(calib)
    toast.success("Camera calib reset to defaults")
  }, [])

  const markerSizeM = markers[0]?.widthM ?? registeredMeta[0]?.widthM ?? null

  const mergeOptionsPatch = useCallback((p) => {
    setOptions((prev) => ({
      ...prev,
      ...p,
      cameraCalib: p.cameraCalib
        ? {
            ...prev.cameraCalib,
            ...p.cameraCalib,
            distCoeffs:
              p.cameraCalib.distCoeffs != null
                ? [...p.cameraCalib.distCoeffs]
                : [...(prev.cameraCalib?.distCoeffs || [0, 0, 0, 0, 0])],
          }
        : prev.cameraCalib,
    }))
  }, [])

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-5 py-6 md:flex-row md:items-end md:justify-between md:px-8">
          <div className="flex flex-col gap-1">
            <p className="mono-label">Vision · Unitree</p>
            <h1 className="text-2xl font-medium tracking-tight md:text-3xl">
              Image Marker
            </h1>
            <p className="max-w-md text-sm text-muted-foreground">
              Nhận diện thùng bằng 1 ảnh ORB — không AprilTag, không cần 6 mặt.
            </p>
          </div>
          <StatusPills
            opencvStatus={opencvStatus}
            cameraActive={cameraActive}
            markerCount={registeredMeta.length || markers.length}
            tracking={trackingId}
          />
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 py-8 md:px-8">
        {(opencvError || opencvStatus === "loading" || trackerError) && (
          <div className="mb-8 border border-border p-4">
            {opencvStatus === "loading" && (
              <p className="text-sm">{opencvHint}</p>
            )}
            {opencvError && (
              <div className="flex flex-col gap-2">
                <p className="text-sm">{opencvError}</p>
                <Button size="sm" variant="outline" onClick={reloadOpenCV}>
                  Retry
                </Button>
              </div>
            )}
            {trackerError && (
              <p className="mt-2 text-sm">{trackerError}</p>
            )}
          </div>
        )}

        <Tabs defaultValue="library" className="w-full">
          <TabsList>
            <TabsTrigger value="library">Library</TabsTrigger>
            <TabsTrigger value="live">Live</TabsTrigger>
            <TabsTrigger value="calib">Calib</TabsTrigger>
            <TabsTrigger value="settings">Settings</TabsTrigger>
          </TabsList>

          <TabsContent value="library" className="mt-8">
            <MarkerLibrary
              markers={markers}
              onChange={setMarkers}
              onRegisterAll={registerAll}
              opencvReady={opencvStatus === "ready"}
              readyToSeed={hydrated}
            />
          </TabsContent>

          <TabsContent value="live" className="mt-8">
            <LiveTracker
              key={trackerEpoch}
              tracker={trackerRef.current}
              registeredCount={registeredMeta.length}
              showAxes={showAxes}
              onShowAxesChange={setShowAxes}
              onDetection={(d) => {
                setTrackingId(d?.id ?? null)
                setLastTvec(d?.tvec ?? null)
              }}
              onCameraActiveChange={setCameraActive}
              onFrameSizeChange={setLiveFrameSize}
            />
          </TabsContent>

          <TabsContent value="calib" className="mt-8 max-w-lg">
            <SettingsPanel
              section="calib"
              options={options}
              onChange={mergeOptionsPatch}
              onApply={applySettings}
              onApplyCalib={applyCalib}
              onResetCalib={resetCalib}
              frameSize={liveFrameSize}
              lastTvec={lastTvec}
              markerSizeM={markerSizeM}
            />
          </TabsContent>

          <TabsContent value="settings" className="mt-8 max-w-lg">
            <SettingsPanel
              section="tracker"
              options={options}
              onChange={mergeOptionsPatch}
              onApply={applySettings}
              onApplyCalib={applyCalib}
              onResetCalib={resetCalib}
              frameSize={liveFrameSize}
              lastTvec={lastTvec}
              markerSizeM={markerSizeM}
            />
          </TabsContent>
        </Tabs>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl px-5 py-5 text-xs text-muted-foreground md:px-8">
          Upload ảnh thùng → Live → Start tracking
        </div>
      </footer>
    </div>
  )
}
