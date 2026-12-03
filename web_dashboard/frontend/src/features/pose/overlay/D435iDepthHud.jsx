"use client";

import { Camera, ChevronDown, ChevronUp, Maximize2, Power, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useI18n } from "@/core/i18n";
import { fmt } from "@/lib/format";
import { resolveApiBase } from "@/lib/resolveApiBase";
import {
  DEFAULT_POSE_CAMERA_ID,
} from "@/features/pose/constants/cameraDefaults";
import { PERCEPTION_COLORS } from "@/features/pose/constants/perceptionSensorsDefaults";
import useCameraList from "@/features/pose/hooks/useCameraList";
import useD435iStream from "@/features/pose/hooks/useD435iStream";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

// "depth" — ĐÃ BỎ (2026-08-14, không dùng tới nữa, backend
// /api/sensors/d435i/depth* đã tắt hẳn, xem drivers/d435i_depth/__init__.py).
const STREAMS = [
  { id: "color", label: "RGB" },
];

function StatusDot({ live, teleimager, simulated, mode, simulatedLabel = "Simulated" }) {
  const color = live ? "#22c55e" : teleimager ? "#3b82f6" : simulated ? "#f59e0b" : "#94a3b8";
  const label = live
    ? "Live"
    : mode === "opencv"
      ? "V4L2"
      : teleimager
        ? "Teleimager"
        : simulated
          ? simulatedLabel
          : "Offline";
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <span className="size-1.5 rounded-full" style={{ background: color }} />
      {label}
    </span>
  );
}

/**
 * D435iDepthHud — RGB + depth preview góc phải trên canvas Pose 3D.
 */
async function postCameraPower(on) {
  try {
    await fetch(`${resolveApiBase()}/api/sensors/cameras/power`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on }),
    });
  } catch {
    /* backend offline — bỏ qua */
  }
}

export default function D435iDepthHud({
  enabled = true,
  className,
  stream: streamProp, // controlled-optional: PoseViewer3D sync tab ↔ frustum
  onStreamChange,
}) {
  const { t } = useI18n();
  const [collapsed, setCollapsed] = useState(false);
  const [streamState, setStreamState] = useState("color");
  // Chặn "depth" lọt vào (SensorFov3D vẫn có thể gọi onSelectSensor("depth")
  // khi bấm frustum Depth trong scene 3D — frustum đó vẫn hiện như spec tĩnh
  // nhưng stream ảnh thật đã tắt, xem STREAMS ở trên) — rớt về "color".
  const rawStream = streamProp ?? streamState;
  const stream = rawStream === "depth" ? "color" : rawStream;
  const setStream = (v) => {
    setStreamState(v);
    onStreamChange?.(v);
  };
  const [cameraId, setCameraId] = useState(DEFAULT_POSE_CAMERA_ID);
  const [fullscreen, setFullscreen] = useState(false);
  const [power, setPower] = useState(true);
  const { cameras, loading: camerasLoading } = useCameraList(enabled && power);
  // Ảnh đi qua MJPEG (dưới); hook này chỉ poll metadata (fps/mode/dims) ~2Hz.
  const { frame, loading, error } = useD435iStream(
    stream,
    enabled && power,
    stream === "color" ? cameraId : null,
    { metaOnly: true, pollMs: 500 },
  );

  // Backend state là nguồn sự thật duy nhất — nạp lúc mount rồi realtime qua
  // stateService.on("camera") (mọi tab/trang cùng đồng bộ).
  useEffect(() => {
    let alive = true;
    let unsubscribe = null;
    import("@/core/state/stateService").then(({ stateService }) => {
      stateService.init().then((state) => {
        if (!alive) return;
        if (state?.camera) {
          if (state.camera.activeId) setCameraId(state.camera.activeId);
          if (state.camera.power !== undefined) {
            setPower(state.camera.power);
            if (state.camera.power === false) postCameraPower(false);
          }
        }
        unsubscribe = stateService.on("camera", (camera) => {
          if (!alive || !camera) return;
          if (camera.activeId) setCameraId(camera.activeId);
          if (camera.power !== undefined) setPower(camera.power);
        });
      }).catch(() => {});
    }).catch(() => {});
    return () => {
      alive = false;
      if (unsubscribe) unsubscribe();
    };
  }, []);

  const handlePowerToggle = useCallback(async () => {
    setPower((prev) => {
      const next = !prev;
      postCameraPower(next);
      import("@/core/state/stateService").then(({ stateService }) => {
        stateService.save({ camera: { power: next } }).catch(() => {});
      }).catch(() => {});
      return next;
    });
  }, []);

  const streamCameraQs =
    stream === "color" && cameraId ? `?camera=${encodeURIComponent(cameraId)}` : "";
  const mjpegUrl = `${resolveApiBase()}/api/sensors/d435i/${stream}/mjpeg${streamCameraQs}`;
  // key ổn định theo stream+camera → chỉ mở lại kết nối khi đổi, không reload mỗi frame.
  const mjpegKey = `${stream}-${cameraId}`;

  useEffect(() => {
    if (!cameras.length) return;
    const known = cameras.some((c) => c.id === cameraId);
    if (!known) {
      const fallback = cameras.find((c) => c.id === DEFAULT_POSE_CAMERA_ID)?.id || cameras[0].id;
      setCameraId(fallback);
    }
  }, [cameras, cameraId]);

  useEffect(() => {
    if (!fullscreen) return undefined;
    const onKey = (e) => e.key === "Escape" && setFullscreen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const handleCameraChange = useCallback(async (nextId) => {
    setCameraId(nextId);
    try {
      await fetch(`${resolveApiBase()}/api/sensors/cameras/active`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ camera_id: nextId }),
      });
    } catch {
      /* stream hook vẫn gửi ?camera= */
    }
    import("@/core/state/stateService").then(({ stateService }) => {
      stateService.save({ camera: { activeId: nextId } }).catch(() => {});
    }).catch(() => {});
  }, []);

  if (!enabled) return null;

  const isTeleimager = frame?.mode === "teleimager" || frame?.mode === "opencv";
  const isLive = frame?.connected && (frame?.mode === "live" || frame?.mode === "realsense");
  const isSim = frame?.mode === "simulated";
  const isDepth = stream === "depth";
  const activeCamera = cameras.find((c) => c.id === cameraId);
  const cameraLabel = frame?.camera_label || activeCamera?.label || "Camera";
  const title = isDepth ? "D435i Depth" : cameraLabel;
  const aspect = frame
    ? `${frame.width}/${frame.height}`
    : isDepth
      ? "848/480"
      : "16/9";

  return (
    <>
    <div
      className={cn(
        "pointer-events-auto absolute right-3 top-3 z-30 w-[240px] overflow-hidden rounded-lg border bg-background/95 shadow-lg backdrop-blur-sm",
        className,
      )}
      style={{ borderColor: `${PERCEPTION_COLORS.d435i}55` }}
      onMouseEnter={(e) => e.stopPropagation()}
    >
      <div
        className="flex items-center justify-between gap-2 border-b px-2.5 py-1.5"
        style={{ borderColor: `${PERCEPTION_COLORS.d435i}33` }}
      >
        <div className="flex min-w-0 items-center gap-1.5">
          <Camera className="size-3.5 shrink-0" style={{ color: PERCEPTION_COLORS.d435i }} />
          <span className="truncate text-xs font-semibold">{title}</span>
        </div>
        <div className="flex items-center gap-1">
          <StatusDot
            live={isLive}
            teleimager={isTeleimager}
            simulated={isSim}
            mode={frame?.mode}
            simulatedLabel={t("pose.simulated")}
          />
          <Tooltip>
            <TooltipTrigger asChild>
              <button type="button"
                className="rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                onClick={handlePowerToggle}
                aria-label={power ? t("pose.cameraOff") : t("pose.cameraOn")}>
                <Power className="size-3.5" style={{ color: power ? "#22c55e" : "#94a3b8" }} />
              </button>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">{power ? t("pose.cameraOff") : t("pose.cameraOn")}</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <button type="button"
                className="rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                onClick={() => setCollapsed((v) => !v)}
                aria-label={collapsed ? t("common.expand") : t("common.collapse")}>
                {collapsed ? <ChevronDown className="size-3.5" /> : <ChevronUp className="size-3.5" />}
              </button>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">{collapsed ? t("common.expand") : t("common.collapse")}</TooltipContent>
          </Tooltip>
        </div>
      </div>

      {!collapsed && (
        <div className="space-y-1.5 p-2">
          {!isDepth && cameras.length > 1 && (
            <div className="flex flex-col gap-0.5">
              <span className="text-xs font-medium text-muted-foreground">Camera</span>
              <Select
                value={cameraId}
                disabled={camerasLoading}
                onValueChange={handleCameraChange}
              >
                <SelectTrigger size="sm" className="h-7 w-full text-xs">
                  <SelectValue placeholder={t("pose.selectCamera")} />
                </SelectTrigger>
                <SelectContent position="popper">
                  <SelectGroup>
                    {cameras.map((cam) => (
                      <SelectItem key={cam.id} value={cam.id} className="text-xs">
                        {cam.label}
                        {cam.device_path ? ` (${cam.device_path})` : ""}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </div>
          )}

          <div className="flex gap-1 rounded-md bg-muted/50 p-0.5">
            {STREAMS.map((s) => (
              <Tooltip key={s.id}>
                <TooltipTrigger asChild>
                  <button type="button" aria-label={`${t("pose.cameraOn")} ${s.label}`}
                    className={cn(
                      "flex-1 rounded-sm px-2 py-0.5 text-xs font-medium transition-colors",
                      stream === s.id ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:bg-foreground/10 hover:text-foreground",
                    )}
                    onClick={() => setStream(s.id)}>{s.label}</button>
                </TooltipTrigger>
                <TooltipContent className="text-[11px] leading-snug">{`${t("pose.cameraOn")} ${s.label}`}</TooltipContent>
              </Tooltip>
            ))}
          </div>

          <Tooltip>
            <TooltipTrigger asChild>
              <div
                className={cn(
                  "group relative w-full overflow-hidden rounded-md bg-black/90",
                  power && "cursor-zoom-in",
                )}
                style={{ aspectRatio: aspect, boxShadow: `inset 0 0 0 1px ${PERCEPTION_COLORS.d435i}44` }}
                onClick={() => power && setFullscreen(true)} role="button" tabIndex={0}
                aria-label={power ? t("pose.fullscreen") : t("pose.cameraDisabled")}
              >
            {power ? (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  key={mjpegKey}
                  src={mjpegUrl}
                  alt={title}
                  className="h-full w-full object-cover"
                  draggable={false}
                />
                {loading && !frame && (
                  <div className="absolute inset-0 flex items-center justify-center text-xs text-muted-foreground">
                    {error || t("common.loading")}
                  </div>
                )}
                <Maximize2 className="absolute right-1 top-1 size-3.5 text-white/70 opacity-0 transition-opacity group-hover:opacity-100" />
                {frame && (
                  <div className="absolute bottom-1 left-1 rounded bg-black/55 px-1 py-0.5 font-mono text-xs text-white/90">
                    {frame.width}×{frame.height}
                  </div>
                )}
              </>
            ) : (
              <div className="flex h-full min-h-[100px] flex-col items-center justify-center gap-1 text-xs text-muted-foreground">
                <Power className="size-5 opacity-60" />
                {t("pose.cameraDisabled")}
              </div>
            )}
              </div>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">
              {power ? t("pose.fullscreen") : t("pose.cameraDisabled")}
            </TooltipContent>
          </Tooltip>

          {frame && (
            <div className="grid grid-cols-2 gap-x-2 gap-y-0.5 text-xs">
              <span className="text-muted-foreground">FPS</span>
              <span className="font-mono tabular-nums text-right">{fmt(frame.fps, 1)}</span>
              <span className="text-muted-foreground">FOV</span>
              <span className="font-mono tabular-nums text-right">
                H{frame.horizontal_fov_deg}° V{frame.vertical_fov_deg}°
              </span>
              {isDepth && (
                <>
                  <span className="text-muted-foreground">{t("pose.center")}</span>
                  <span className="font-mono tabular-nums text-right">
                    {fmt(frame.center_depth_m, 2)} m
                  </span>
                  <span className="text-muted-foreground">{t("pose.range")}</span>
                  <span className="font-mono tabular-nums text-right">
                    {fmt(frame.min_depth_m, 1)}–{fmt(frame.max_depth_m, 1)} m
                  </span>
                </>
              )}
            </div>
          )}

          {error && !frame && (
            <p className="text-xs font-medium text-amber-700 dark:text-amber-300">{error}</p>
          )}
          {frame?.device_serial && isLive && (
            <p className="font-mono text-xs text-muted-foreground truncate">
              S/N {frame.device_serial}
            </p>
          )}
          {frame?.note && (isSim || isDepth) && !isTeleimager && (
            <p className="text-xs font-medium leading-snug text-amber-700 dark:text-amber-300">{frame.note}</p>
          )}
        </div>
      )}
    </div>

    {fullscreen && (
      <div
        className="pointer-events-auto fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-6"
        onClick={() => setFullscreen(false)}
        role="button"
        tabIndex={0}
      >
        {/* h-full w-full + object-contain: PHÓNG TO ảnh kín màn hình (giữ tỉ lệ).
            max-h/max-w cũ chỉ chặn to quá — stream 424×240 hiện nguyên cỡ nhỏ. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          key={`fs-${mjpegKey}`}
          src={mjpegUrl}
          alt={title}
          className="h-full w-full object-contain"
          draggable={false}
          onClick={(e) => e.stopPropagation()}
        />
        <div className="absolute left-4 top-4 rounded bg-black/60 px-2 py-1 text-xs text-white/90">
          {title}
          {frame ? ` · ${frame.width}×${frame.height} · ${fmt(frame.fps, 1)} fps` : ""}
        </div>
        <Tooltip>
          <TooltipTrigger asChild>
            <button type="button" aria-label={t("common.close")}
              className="absolute right-4 top-4 flex items-center gap-1 rounded-sm bg-white/10 px-3 py-1 text-sm text-white hover:bg-white/20"
              onClick={() => setFullscreen(false)}>
              <X className="size-4" /> {t("common.close")}
            </button>
          </TooltipTrigger>
          <TooltipContent className="text-[11px] leading-snug">{t("common.close")}</TooltipContent>
        </Tooltip>
      </div>
    )}
    </>
  );
}
