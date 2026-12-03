"use client";

import { useCallback, useEffect, useState } from "react";
import { RotateCw, Play, Square, AlertCircle, Camera } from "lucide-react";
import CameraViewer from "@/components/CameraViewer";
import BboxControls from "@/components/BboxControls";
import DeviceInfo from "@/components/DeviceInfo";
import {
  getCameras,
  KIND_LABELS,
  DEFAULT_CARTON_BBOX_CM,
  type CameraGroup,
  type CameraKind,
  type CartonBboxCm,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

type ConnStatus = "checking" | "online" | "offline";

/**
 * RealSense V4L2: IR → RGB (AprilTag/OpenCV) → Depth.
 * Mở IR trước tránh TRY_FMT khi OpenCV chiếm RGB.
 */
const IR_FIRST_MS = 0;
const RGB_AFTER_IR_MS = 400;
const DEPTH_START_DELAY_MS = 2500;

export default function HomePage() {
  const [groups, setGroups] = useState<CameraGroup[]>([]);
  const [groupId, setGroupId] = useState<string>("");
  const [playing, setPlaying] = useState(false);
  const [activeKinds, setActiveKinds] = useState<Set<CameraKind>>(new Set());
  const [status, setStatus] = useState<ConnStatus>("checking");
  const [bootError, setBootError] = useState<string | null>(null);
  /** Bbox thùng ID0 — chỉnh trên panel (cm) */
  const [cartonBbox, setCartonBbox] = useState<CartonBboxCm>(
    DEFAULT_CARTON_BBOX_CM
  );

  const load = useCallback(async () => {
    setStatus("checking");
    setBootError(null);
    try {
      const cams = await getCameras();
      setGroups(cams);
      setGroupId((cur) =>
        cur && cams.some((g) => g.id === cur) ? cur : (cams[0]?.id ?? "")
      );
      setStatus("online");
    } catch (e) {
      setStatus("offline");
      setBootError(
        e instanceof Error
          ? e.message
          : "Không kết nối được backend. Chạy backend ở cổng 5050."
      );
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const group = groups.find((g) => g.id === groupId) ?? null;

  // Start theo đợt: IR → RGB (AprilTag) → Depth
  useEffect(() => {
    if (!playing || !group) {
      setActiveKinds(new Set());
      return;
    }
    const kinds = group.streams.map((s) => s.kind);
    const timers: ReturnType<typeof setTimeout>[] = [];
    const has = (k: CameraKind) => kinds.includes(k);

    // Wave 1: IR (hoặc mọi kênh non-depth nếu không có IR)
    if (has("ir")) {
      timers.push(
        setTimeout(() => setActiveKinds(new Set<CameraKind>(["ir"])), IR_FIRST_MS)
      );
      // Wave 2: IR + RGB
      if (has("rgb")) {
        timers.push(
          setTimeout(() => {
            setActiveKinds(new Set<CameraKind>(["ir", "rgb"]));
          }, RGB_AFTER_IR_MS)
        );
      }
    } else {
      const nonDepth = kinds.filter((k) => k !== "depth");
      setActiveKinds(new Set(nonDepth));
    }

    // Wave 3: + depth
    if (has("depth")) {
      const delay = has("ir") ? DEPTH_START_DELAY_MS : has("rgb") ? 400 : 0;
      timers.push(
        setTimeout(() => setActiveKinds(new Set(kinds)), delay)
      );
    }

    return () => timers.forEach(clearTimeout);
  }, [playing, group]);

  const restart = useCallback(() => {
    setPlaying(false);
    requestAnimationFrame(() => setPlaying(true));
  }, []);

  const gridCols =
    (group?.streams.length ?? 0) >= 3
      ? "md:grid-cols-2 2xl:grid-cols-3"
      : (group?.streams.length ?? 0) === 2
        ? "md:grid-cols-2"
        : "";

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-8 sm:px-6">
      <header className="mb-8 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">
            Camera Viewer
          </h1>
          <p className="text-muted-foreground mt-1 text-sm">
            Orin NX · D435i — RGB+AprilTag · Depth · IR
          </p>
        </div>
        <Badge
          variant={
            status === "online"
              ? "success"
              : status === "offline"
                ? "destructive"
                : "secondary"
          }
          className="gap-1.5"
        >
          <span
            className={
              "size-1.5 rounded-full " +
              (status === "online"
                ? "bg-success"
                : status === "offline"
                  ? "bg-destructive-foreground"
                  : "bg-muted-foreground animate-pulse")
            }
          />
          {status === "online"
            ? "Backend online"
            : status === "offline"
              ? "Backend offline"
              : "Đang kiểm tra…"}
        </Badge>
      </header>

      {bootError ? (
        <Alert variant="destructive" className="mb-6">
          <AlertCircle />
          <AlertTitle>Không kết nối được backend</AlertTitle>
          <AlertDescription>
            {bootError} — chạy <code className="font-mono">npm run dev</code> ở
            thư mục gốc project.
          </AlertDescription>
        </Alert>
      ) : null}

      {status === "online" && groups.length === 0 ? (
        <Alert className="mb-6">
          <AlertCircle />
          <AlertTitle>Không tìm thấy camera</AlertTitle>
          <AlertDescription>
            Không có camera stream được trên thiết bị (/dev/video*).
          </AlertDescription>
        </Alert>
      ) : null}

      {/* Toolbar */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {!playing ? (
          <Button
            disabled={!group || status !== "online"}
            onClick={() => setPlaying(true)}
          >
            <Play /> Start
          </Button>
        ) : (
          <Button variant="destructive" onClick={() => setPlaying(false)}>
            <Square /> Stop
          </Button>
        )}

        <Select
          value={groupId}
          onValueChange={(v) => {
            setGroupId(v);
            if (playing) restart();
          }}
          disabled={groups.length === 0}
        >
          <SelectTrigger className="w-80">
            <Camera className="size-4" />
            <SelectValue placeholder="Chọn camera" />
          </SelectTrigger>
          <SelectContent>
            {groups.map((g) => (
              <SelectItem key={g.id} value={g.id}>
                {g.product} — {g.streams.length} kênh
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Button variant="outline" onClick={load}>
          <RotateCw /> Reload
        </Button>

        {group ? (
          <span className="text-muted-foreground ml-1 text-xs">
            {group.streams.map((s) => KIND_LABELS[s.kind]).join(" · ")}
          </span>
        ) : null}
      </div>

      {/* Panel chỉnh bbox thùng (cm) — áp dụng lên RGB AprilTag */}
      <div className="mb-4 max-w-2xl">
        <BboxControls value={cartonBbox} onChange={setCartonBbox} />
      </div>

      {/* Grid viewers — mỗi stream của camera 1 khung */}
      {group ? (
        <div className={`grid gap-4 ${gridCols}`}>
          {group.streams.map((s) => (
            <CameraViewer
              key={s.device}
              device={s.device}
              kind={s.kind}
              label={KIND_LABELS[s.kind]}
              bbox={s.kind === "rgb" ? cartonBbox : undefined}
              playing={playing && activeKinds.has(s.kind)}
              pending={playing && !activeKinds.has(s.kind)}
            />
          ))}
        </div>
      ) : null}

      <div className="mt-6 max-w-md">
        <DeviceInfo />
      </div>
    </div>
  );
}
