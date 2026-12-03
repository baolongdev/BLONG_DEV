"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { VideoOff, Loader2, TriangleAlert } from "lucide-react";
import {
  localStreamSrc,
  type CameraKind,
  type CartonBboxCm,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";

const MAX_RETRIES = 3;
const RETRY_MS = 800;

type Props = {
  /** Thiết bị camera local, vd /dev/video4 */
  device: string;
  /** Nhãn hiển thị: RGB / Depth / IR */
  label?: string;
  /** Loại stream — RGB bật AprilTag overlay */
  kind?: CameraKind;
  /** Bbox thùng (cm) — chỉ dùng cho RGB */
  bbox?: CartonBboxCm;
  playing: boolean;
  /** Sắp start (chờ đợt sau — ràng buộc thứ tự RealSense) */
  pending?: boolean;
  onError?: (message: string) => void;
  onPlaying?: () => void;
};

export default function CameraViewer({
  device,
  label,
  kind,
  bbox,
  playing,
  pending,
  onError,
  onPlaying,
}: Props) {
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [imgError, setImgError] = useState<string | null>(null);
  const retriesRef = useRef(0);
  const retryTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const buildSrc = useCallback(
    () => localStreamSrc(device, Date.now(), { kind, bbox }),
    [device, kind, bbox]
  );

  useEffect(() => {
    if (retryTimer.current) {
      clearTimeout(retryTimer.current);
      retryTimer.current = null;
    }
    retriesRef.current = 0;

    if (!device || !playing) {
      setSrc(null);
      setLoading(false);
      setImgError(null);
      return;
    }
    setLoading(true);
    setImgError(null);
    setSrc(buildSrc());
  }, [device, playing, buildSrc]);

  const handleLoad = useCallback(() => {
    setLoading(false);
    setImgError(null);
    retriesRef.current = 0;
    onPlaying?.();
  }, [onPlaying]);

  const handleError = useCallback(() => {
    // Retry tạm thời (device busy / claim race / USB)
    if (playing && retriesRef.current < MAX_RETRIES) {
      retriesRef.current += 1;
      setLoading(true);
      setImgError(null);
      retryTimer.current = setTimeout(() => {
        setSrc(buildSrc());
      }, RETRY_MS * retriesRef.current);
      return;
    }
    setLoading(false);
    const msg = `Không stream được ${device}. Kiểm tra backend và camera.`;
    setImgError(msg);
    onError?.(msg);
  }, [onError, device, playing, buildSrc]);

  useEffect(
    () => () => {
      if (retryTimer.current) clearTimeout(retryTimer.current);
    },
    []
  );

  const live = playing && !imgError && !loading;

  return (
    <div className="bg-card relative aspect-video w-full overflow-hidden rounded-xl border shadow-sm">
      {playing && src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={src}
          src={src}
          alt={`Camera ${label ?? device}`}
          className="size-full object-contain"
          onLoad={handleLoad}
          onError={handleError}
        />
      ) : null}

      {/* HUD */}
      <div className="absolute top-3 left-3 flex items-center gap-2">
        <Badge variant={live ? "destructive" : "secondary"} className="gap-1.5">
          <span
            className={
              "size-1.5 rounded-full " +
              (live
                ? "bg-destructive-foreground animate-pulse"
                : "bg-muted-foreground")
            }
          />
          {live ? "LIVE" : "IDLE"}
        </Badge>
        {label ? <Badge variant="secondary">{label}</Badge> : null}
        {kind === "rgb" ? (
          <Badge variant="secondary" className="font-mono text-[10px]">
            tag + bbox + XYZ
          </Badge>
        ) : null}
      </div>
      <div className="absolute bottom-3 left-3">
        <Badge variant="secondary" className="font-mono text-[11px]">
          {device}
        </Badge>
      </div>

      {/* Overlays */}
      {!playing && !pending && (
        <div className="text-muted-foreground absolute inset-0 flex flex-col items-center justify-center gap-3">
          <VideoOff className="size-8" strokeWidth={1.5} />
          <p className="text-sm">Nhấn Start để xem camera</p>
        </div>
      )}

      {(pending || (playing && loading && !imgError)) && (
        <div className="text-muted-foreground absolute inset-0 flex flex-col items-center justify-center gap-3">
          <Loader2 className="size-6 animate-spin" />
          <p className="text-sm">
            {pending ? "Chờ khởi động…" : `Đang mở ${device}…`}
          </p>
        </div>
      )}

      {playing && imgError && (
        <div className="bg-card absolute inset-0 flex flex-col items-center justify-center gap-3 px-6 text-center">
          <TriangleAlert
            className="text-destructive size-7"
            strokeWidth={1.5}
          />
          <p className="text-destructive text-sm font-medium">Lỗi stream</p>
          <p className="text-muted-foreground max-w-sm text-sm">{imgError}</p>
        </div>
      )}
    </div>
  );
}
