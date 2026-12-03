import { useEffect, useRef, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

const POLL_MS = 400;

export default function useD435iDepth(enabled = true) {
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
    const url = `${resolveApiBase()}/api/sensors/d435i/depth`;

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
          const msg = String(err?.message || err);
          setError(
            msg.includes("404")
              ? "API 404 — khởi động lại backend (python server.py)"
              : msg.includes("Failed to fetch")
                ? "Không kết nối backend :8080"
                : msg,
          );
        }
      } finally {
        if (!cancelled && mountedRef.current) setLoading(false);
      }
    };

    tick();
    const id = setInterval(tick, POLL_MS);

    return () => {
      cancelled = true;
      mountedRef.current = false;
      clearInterval(id);
    };
  }, [enabled]);

  const imageSrc = frame?.image_jpeg_base64
    ? `data:image/jpeg;base64,${frame.image_jpeg_base64}`
    : null;

  return { frame, imageSrc, loading, error };
}