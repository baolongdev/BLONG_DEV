import { useEffect, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

// Poll danh sách camera — backend quét V4L2 động (hot-plug): cắm/rút camera
// là danh sách + trạng thái available tự cập nhật, không cần reload trang.
const POLL_MS = 5000;

export default function useCameraList(enabled = true) {
  const [cameras, setCameras] = useState([]);
  const [activeCameraId, setActiveCameraId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return undefined;
    }

    let cancelled = false;
    const url = `${resolveApiBase()}/api/sensors/cameras`;

    async function refresh() {
      try {
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (cancelled) return;
        setCameras(json.cameras || []);
        setActiveCameraId(json.active_camera_id || null);
        setError(null);
      } catch (err) {
        if (!cancelled) {
          setError(String(err?.message || err));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [enabled]);

  return { cameras, activeCameraId, loading, error };
}
