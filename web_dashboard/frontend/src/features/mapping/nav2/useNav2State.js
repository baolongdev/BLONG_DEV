/**
 * useNav2State — poll GET /api/navigation/state (Task 6) mỗi 2s.
 *
 * Nhịp nhanh hơn /api/locomotion/status (3s, xem MappingSidebar.jsx) vì lúc
 * commissioning Nav2, trạng thái sẵn sàng (lifecycle/localization/safety/
 * control_state) đổi liên tục và người vận hành cần thấy sớm hơn — panel này
 * KHÔNG có nút chuyển tư thế toàn thân nên nhịp nhanh không rủi ro như FSM.
 *
 * Cùng khuôn `busy` + `active` như /api/locomotion/status: `busy` chặn
 * request chồng nhịp khi mạng chậm, `active` là cờ dọn dẹp khi unmount.
 */
import { useEffect, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

export function useNav2State(pollMs = 2000) {
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let active = true;
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try {
        const r = await fetch(`${resolveApiBase()}/api/navigation/state`, { cache: "no-store" });
        if (active && r.ok) { setState(await r.json()); setError(null); }
      } catch (e) { if (active) setError(e.message || String(e)); }
      finally { busy = false; }
    };
    tick();
    const id = setInterval(tick, pollMs);
    return () => { active = false; clearInterval(id); };
  }, [pollMs]);
  return { state, loading: state === null && !error, error };
}
