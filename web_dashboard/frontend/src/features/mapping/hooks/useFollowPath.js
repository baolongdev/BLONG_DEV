"use client";

/**
 * useFollowPath.js — bắt đầu/dừng đi theo đường đã tính (usePathPlan), đọc
 * trạng thái (turning/driving/reached/blocked) qua /api/locomotion/status.
 *
 * Bộ máy đi theo đường (pure-pursuit, quay-tại-chỗ khi lệch hướng >34° trước
 * khi tiến) đã có sẵn ở backend (drivers/locomotion.py: start_follow()/
 * _follow_loop()) từ trước — hook này chỉ là nơi GỌI nó, chưa từng có nút nào
 * gọi tới. Tránh vật cản mới xuất hiện GIỮA đường đi CHƯA có (chỉ tránh vật
 * cản đã biết lúc lập đường, xem usePathPlan.js) — cố ý để sau, không phải
 * thiếu sót ở đây.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { operatorHeaders } from "@/lib/operatorToken";

const FOLLOW_URL = "/api/locomotion/follow";
// Trạng thái đi phải thấy được ngay (quay/đi/tới đích/bị chặn) — 500ms như
// DriveControl, không cần chậm như Pin/Âm thanh.
const POLL_MS = 500;

export default function useFollowPath() {
  const [status, setStatus] = useState(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    let timer = null;
    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/locomotion/status`, { cache: "no-store" });
        if (mountedRef.current && r.ok) setStatus(await r.json());
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (mountedRef.current) timer = setTimeout(tick, POLL_MS); }
    };
    tick();
    return () => { mountedRef.current = false; clearTimeout(timer); };
  }, []);

  const start = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}${FOLLOW_URL}`, { method: "POST", headers: operatorHeaders() });
      const d = await r.json().catch(() => null);
      if (mountedRef.current && d?.ok === false) return d.error || "không đi được";
    } catch (e) {
      if (mountedRef.current) return e.message || String(e);
    }
    return null;
  }, []);

  const stop = useCallback(async () => {
    try {
      await fetch(`${resolveApiBase()}${FOLLOW_URL}`, { method: "DELETE", headers: operatorHeaders() });
    } catch { /* trạng thái poll sẽ tự phản ánh */ }
  }, []);

  return {
    following: !!status?.following,
    followState: status?.follow_state ?? null,
    followMsg: status?.follow_msg ?? null,
    start,
    stop,
  };
}
