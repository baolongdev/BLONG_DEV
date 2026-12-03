"use client";

/**
 * usePathPlan.js — chọn một điểm trên bản đồ, hỏi backend đường đi tới đó.
 *
 * A* chạy Ở BACKEND trên grid full-resolution (0.05 m/ô) chứ không phải trên
 * grid đã coarsen mà Map2D đang vẽ: grid trên đường truyền bị hạ độ phân giải
 * theo vùng đã quét, và block-downsample có thể bịt kín một khe cửa hẹp — đường
 * tính ra sẽ đi qua chỗ robot không lách được. Vì vậy frontend chỉ gửi toạ độ
 * world (mét) và nhận về danh sách waypoint, không tự tính gì.
 *
 * plan_to() KHÔNG bao giờ ném lỗi: bấm vào tường, bấm ra ngoài bản đồ, chưa có
 * pose… đều là kết quả bình thường của một cú bấm chuột nên trả 200 kèm
 * ok=false + error là câu tiếng Việt hiển thị được luôn.
 */
import { useState, useEffect, useRef, useCallback } from "react";
import { apiRequest } from "@/lib/apiClient";
import { apiErrorMessage } from "@/lib/apiError";

const PLAN_URL = "/api/sensors/livox/plan";
// Backend tự tính lại đường mỗi REPLAN_PERIOD_S=1.5s trong lúc đang đi (xem
// _follow_step() ở drivers/locomotion.py) — không poll lại ở đây thì đường vẽ
// trên Map2D đứng yên suốt hành trình dù robot đã đi được một đoạn, vì
// usePathPlan chỉ tự cập nhật `plan` qua planTo()/lúc mount, không có gì kéo
// dữ liệu MỚI về khi backend tự đổi path một mình.
const FOLLOW_POLL_MS = 1000;

export default function usePathPlan({ enabled = true, following = false } = {}) {
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState(null);
  const [planning, setPlanning] = useState(false);
  const mountedRef = useRef(true);
  // Bấm liên tiếp thì lần bấm SAU mới là ý người dùng. Không có seq thì một
  // response chậm của lần bấm trước về sau có thể ghi đè đường mới hơn.
  const seqRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  // Đường đang có hiệu lực sống ở backend, nên tải lại sau khi reload trang.
  useEffect(() => {
    if (!enabled) return;
    (async () => {
      try {
        const data = await apiRequest(PLAN_URL, { cache: "no-store" });
        if (!mountedRef.current || seqRef.current !== 0) return;
        if (data.path?.length) setPlan(data);
      } catch { /* backend chưa lên — bỏ qua */ }
    })();
  }, [enabled]);

  // Đang đi (following=true): poll lại path — backend tự tính lại đường
  // định kỳ, chỉ đọc GET nên KHÔNG dùng seqRef (không phải lệnh của người
  // dùng, không được huỷ một cú planTo() đang bay tranh chấp với nó).
  useEffect(() => {
    if (!enabled || !following) return undefined;
    let active = true;
    let timer = null;
    const tick = async () => {
      try {
        const data = await apiRequest(PLAN_URL, { cache: "no-store" });
        if (active) {
          if (data.path?.length) setPlan(data);
        }
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (active) timer = setTimeout(tick, FOLLOW_POLL_MS); }
    };
    tick();
    return () => { active = false; clearTimeout(timer); };
  }, [enabled, following]);

  const planTo = useCallback(async (x, y, yaw = null) => {
    const seq = ++seqRef.current;
    setPlanning(true);
    setError(null);
    try {
      const data = await apiRequest(PLAN_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // yaw: hướng robot phải quay về SAU KHI tới đích — Map2D.jsx gửi khi
        // người dùng bấm-rồi-rê chuột chọn hướng (xem handleMouseUp ở đó).
        // Bỏ qua hoàn toàn khi null, KHÔNG gửi `yaw: null` — giữ payload
        // giống hệt trước cho mọi caller chưa biết tới tham số này (Script
        // runner's goto, route picking).
        body: JSON.stringify(yaw != null ? { x, y, yaw } : { x, y }),
      });
      if (!mountedRef.current || seq !== seqRef.current) return null;
      setPlan(data);
      return data;
    } catch (e) {
      if (mountedRef.current && seq === seqRef.current) {
        setError(apiErrorMessage(e, "không tính được đường"));
      }
      return null;
    } finally {
      if (mountedRef.current && seq === seqRef.current) setPlanning(false);
    }
  }, []);

  const clear = useCallback(async () => {
    seqRef.current += 1;   // vô hiệu hoá response đang bay
    setPlan(null);
    setError(null);
    try {
      await apiRequest(PLAN_URL, { method: "DELETE" });
    } catch { /* xoá ở UI là đủ với người dùng */ }
  }, []);

  return { plan, error, planning, planTo, clear };
}
