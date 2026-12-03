import { useCallback, useEffect, useRef, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

// Worker sau tối ưu có thể trả pose/contour nhanh hơn 300 ms. 150 ms giữ tải
// HTTP nhỏ (response chỉ là JSON ngắn) nhưng giảm độ trễ hiển thị trung bình
// từ khoảng 150 ms xuống 75 ms; nhanh hơn nữa không có ích với pipeline hiện
// tại và chỉ làm tăng request.
const POLL_MS = 150;

/**
 * useFoundationPosePose — poll /api/perception/foundationpose/pose.
 *
 * Trả [pose, refetchNow]. pose: nguyên {running, position_m, quaternion_xyzw,
 * yolo_confidence, detector, tracking_state, yolo_bbox_norm, yolo_contour_norm}
 * (camera_T_object, hệ OPTICAL — xem docstring
 * backend/drivers/foundationpose_dds.py) hoặc null lúc chưa có lần poll nào.
 * Dùng cho CameraPanel.jsx vẽ trục pose 2D chồng lên RGB/Depth — KHÔNG cần
 * đổi trục/ghép FK như FoundationPoseObject3D.jsx (vẽ trong world 3D), vì ảnh
 * 2D vốn đã ở đúng hệ optical của camera.
 *
 * (2026-08-19) refetchNow() — gọi ngay sau khi bấm Start/Reset (xem
 * CameraPanel.jsx's handleFpCommand) để không phải CHỜ tới nhịp poll kế tiếp
 * (tối đa POLL_MS) mới thấy service đã track. Không tự sửa lỗi "phải reload
 * trang" nào ở phía service (đã kiểm chứng qua curl trực tiếp: backend + vòng
 * poll này tự hội tụ về running=true trong <1s không cần reload) — CHỈ bớt
 * độ trễ hiển thị lúc vừa bấm nút, không phải fix một bug hội tụ chậm.
 */
export default function useFoundationPosePose(enabled = true) {
  const [pose, setPose] = useState(null);
  const mountedRef = useRef(true);
  const tickRef = useRef(null);
  const timerRef = useRef(null);

  useEffect(() => {
    mountedRef.current = true;
    if (!enabled) return undefined;

    let alive = true;

    const tick = async () => {
      try {
        const res = await fetch(`${resolveApiBase()}/api/perception/foundationpose/pose`, { cache: "no-store" });
        if (alive && mountedRef.current && res.ok) setPose(await res.json());
      } catch {
        /* mất một nhịp — poll tiếp theo bù, không cần báo lỗi riêng ở đây */
      } finally {
        if (alive) timerRef.current = setTimeout(tick, POLL_MS);
      }
    };
    tickRef.current = tick;

    tick();
    return () => {
      alive = false;
      mountedRef.current = false;
      clearTimeout(timerRef.current);
    };
  }, [enabled]);

  const refetchNow = useCallback(() => {
    clearTimeout(timerRef.current);
    tickRef.current?.();
  }, []);

  return [pose, refetchNow];
}
