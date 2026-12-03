import { useEffect, useRef, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

const POLL_MS = 80;

const ENDPOINTS = {
  depth: "/api/sensors/d435i/depth",
  color: "/api/sensors/d435i/color",
};

function parseFetchError(msg) {
  if (msg.includes("404")) return "API 404 — khởi động lại backend (python server.py)";
  if (msg.includes("Failed to fetch")) return "Không kết nối backend :8080";
  return msg;
}

/**
 * useD435iStream — poll metadata/frame D435i.
 * options.metaOnly=true → thêm ?meta=1 (server bỏ base64) khi ảnh đi qua MJPEG.
 * options.pollMs → nhịp poll (metadata chỉ cần ~500ms).
 */
export default function useD435iStream(
  stream = "color",
  enabled = true,
  cameraId = null,
  { metaOnly = false, pollMs = POLL_MS } = {},
) {
  const [frame, setFrame] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    if (!enabled) {
      setLoading(false);
      return undefined;
    }

    let cancelled = false;
    const path = ENDPOINTS[stream] || ENDPOINTS.color;
    const params = new URLSearchParams();
    if (stream === "color" && cameraId) params.set("camera", cameraId);
    if (metaOnly) params.set("meta", "1");
    const qs = params.toString() ? `?${params.toString()}` : "";
    const url = `${resolveApiBase()}${path}${qs}`;

    const tick = async () => {
      try {
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (!cancelled && mountedRef.current) {
          setFrame(json);
          setError(null);
        }
      } catch (err) {
        if (!cancelled && mountedRef.current) {
          setError(parseFetchError(String(err?.message || err)));
        }
      } finally {
        if (!cancelled && mountedRef.current) setLoading(false);
      }
    };

    setLoading(true);
    tick();
    const id = setInterval(tick, pollMs);

    return () => {
      cancelled = true;
      mountedRef.current = false;
      clearInterval(id);
    };
  }, [stream, enabled, cameraId, metaOnly, pollMs]);

  const imageSrc =
    frame?.image_jpeg_base64 && frame?.frame_id != null
      ? `data:image/jpeg;base64,${frame.image_jpeg_base64}#${frame.frame_id}`
      : frame?.image_jpeg_base64
        ? `data:image/jpeg;base64,${frame.image_jpeg_base64}#${frame.ts ?? 0}`
        : null;

  return { frame, imageSrc, loading, error };
}