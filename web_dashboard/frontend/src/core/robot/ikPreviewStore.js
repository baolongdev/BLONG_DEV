"use client";

/**
 * ikPreviewStore.js — nghiệm "Giải IK theo thùng detect" (JointControl.jsx)
 * để xem trước ở MappingViewer3D.jsx:
 *   - armAngles: đè lên robot mesh đang hiện (thay 14 khớp tay 15-28, GIỮ
 *     NGUYÊN chân/eo/mọi khớp khác theo dữ liệu sống).
 *   - gripTargets/solutions: vẽ điểm gắp mục tiêu + xương tay theo nghiệm +
 *     điểm đạt được (IkPreviewOverlay3D.jsx), toạ độ hệ torso-local Y HỆT
 *     solveBoxGripIk() trả về (armIk.js) — component tự quy đổi sang world
 *     bằng frame torso_link sống.
 * Không đụng gì tới robot thật, chỉ là hình vẽ preview.
 *
 * Store RIÊNG (không dùng chung useRobotStore ở robotStore.js) vì đây là
 * trạng thái UI thuần (ephemeral, không sync backend/SSE, không persist) —
 * robotStore.js's docstring chia rõ 3 loại state và cái này không thuộc loại
 * nào ở đó. Cập nhật CHỈ khi người dùng bấm "Giải IK theo thùng detect"
 * (JointControl.jsx) — KHÔNG phải mỗi khung SSE, nên subscribe store này ở
 * MappingViewer3D.jsx không gây re-render dồn dập (khác bài học đau ở
 * useRobotStore's data.pos 60Hz, xem lịch sử ArmIkPage.jsx).
 */
import { create } from "zustand";

export const useIkPreviewStore = create((set) => ({
  // {[jointId]: angleRad} cho 14 khớp tay (15-28), hoặc null nếu không có
  // preview nào đang hiện.
  armAngles: null,
  // {left, right} — mỗi bên {position, rpy}, hệ torso-local (xem
  // solveBoxGripIk() ở armIk.js) — null nếu không có preview.
  gripTargets: null,
  // {left, right} — kết quả solveArmIk() đầy đủ (q, current.frames,
  // current.position, success, ...) — null nếu không có preview.
  solutions: null,
  setPreview: ({ armAngles, gripTargets, solutions }) => set({ armAngles, gripTargets, solutions }),
  clear: () => set({ armAngles: null, gripTargets: null, solutions: null }),
}));
