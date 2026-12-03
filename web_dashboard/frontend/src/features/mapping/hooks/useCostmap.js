"use client";

/**
 * useCostmap.js — costmap phân lớp (layered costmap) từ backend.
 *
 * Định dạng nhị phân giống occupancy2d nhưng GIÁ TRỊ Ô khác hẳn, theo quy ước
 * ROS costmap_2d:
 *     254 lethal · 253 inscribed · 1-252 vùng phình · 0 free · 255 unknown
 *
 * Poll chứ không dùng SSE: costmap chỉ để xem trực quan, không cần realtime như
 * occupancy grid, và nó nặng hơn (mỗi ô một byte chi phí thay vì 3 trạng thái).
 * Dùng X-Map-Version để bỏ qua khi bản đồ chưa đổi.
 */
import { useState, useEffect, useRef } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

const URL_PATH = "/api/sensors/livox/costmap";
const POLL_MS = 1500;

export default function useCostmap({ enabled = false } = {}) {
  const [costmap, setCostmap] = useState(null);
  const versionRef = useRef(null);

  useEffect(() => {
    if (!enabled) {
      // Tắt lớp thì bỏ luôn dữ liệu: giữ lại chỉ tốn RAM, và lần bật sau phải
      // tải mới vì bản đồ đã đổi.
      setCostmap(null);
      versionRef.current = null;
      return undefined;
    }
    let alive = true;
    let timer = null;

    const tick = async () => {
      try {
        const res = await fetch(`${resolveApiBase()}${URL_PATH}`, { cache: "no-store" });
        if (res.ok && res.status !== 204) {
          const v = res.headers.get("X-Map-Version");
          // Bản đồ chưa đổi thì khỏi parse lại vài chục KB.
          if (v === null || v !== versionRef.current) {
            const buf = await res.arrayBuffer();
            if (alive && buf.byteLength > 12) {
              const view = new DataView(buf);
              const width = view.getInt32(0, true);
              const height = view.getInt32(4, true);
              const resolution = view.getFloat32(8, true);
              if (width > 0 && height > 0 && buf.byteLength >= 12 + width * height) {
                versionRef.current = v;
                setCostmap({
                  width, height, resolution,
                  data: new Uint8Array(buf, 12, width * height),
                });
              }
            }
          }
        }
      } catch { /* backend chưa lên — vòng sau thử lại */ }
      if (alive) timer = setTimeout(tick, POLL_MS);
    };
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [enabled]);

  return costmap;
}
