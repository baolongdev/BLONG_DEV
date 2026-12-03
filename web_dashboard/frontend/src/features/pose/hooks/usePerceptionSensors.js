import { useEffect, useState } from "react";
import { DEFAULT_PERCEPTION_BUNDLE } from "@/features/pose/constants/perceptionSensorsDefaults";
import { resolveApiBase } from "@/lib/resolveApiBase";

export default function usePerceptionSensors() {
  const [data, setData] = useState(DEFAULT_PERCEPTION_BUNDLE);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    const url = `${resolveApiBase()}/api/sensors/perception`;

    fetch(url, { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((json) => {
        if (!cancelled) {
          setData(json);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setData(DEFAULT_PERCEPTION_BUNDLE);
          setError(String(err?.message || err));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return { data, loading, error };
}