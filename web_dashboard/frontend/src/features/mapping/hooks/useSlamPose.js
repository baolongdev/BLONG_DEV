"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

const POLL_MS = 250;

/** Chỉ đọc pose SLAM cho scene 3D; không tải hoặc quản lý obstacle markers. */
export default function useSlamPose({ enabled = true, pollMs = POLL_MS } = {}) {
  const [slamPose, setSlamPose] = useState(null);
  const mountedRef = useRef(false);

  const fetchSlamPose = useCallback(async () => {
    const res = await fetch(`${resolveApiBase()}/api/sensors/livox/slam/pose`, {
      cache: "no-store",
    });
    if (!res.ok || res.status === 204) return;
    const buf = await res.arrayBuffer();
    if (!mountedRef.current || buf.byteLength < 28) return;

    const view = new DataView(buf);
    const x = view.getFloat32(0, true);
    const y = view.getFloat32(4, true);
    const z = view.getFloat32(8, true);
    const qw = view.getFloat32(12, true);
    const qx = view.getFloat32(16, true);
    const qy = view.getFloat32(20, true);
    const qz = view.getFloat32(24, true);
    const yaw = Math.atan2(
      2 * (qw * qz + qx * qy),
      1 - 2 * (qy * qy + qz * qz),
    );
    setSlamPose({ x, y, z, yaw, qw, qx, qy, qz });
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    if (!enabled) return () => { mountedRef.current = false; };

    let timer = null;
    let stopped = false;
    const tick = async () => {
      try { await fetchSlamPose(); } catch { /* retry on next tick */ }
      if (!stopped && mountedRef.current) timer = setTimeout(tick, pollMs);
    };
    tick();
    return () => {
      stopped = true;
      mountedRef.current = false;
      if (timer) clearTimeout(timer);
    };
  }, [enabled, pollMs, fetchSlamPose]);

  return { slamPose };
}
