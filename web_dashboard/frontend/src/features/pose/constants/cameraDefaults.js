/**
 * Camera HUD — default active camera id. Trạng thái camera đang chọn/bật-tắt
 * giờ đồng bộ qua backend state (section "camera", xem
 * @/core/state/stateService.js) — KHÔNG còn localStorage.
 */
export const DEFAULT_POSE_CAMERA_ID = "d435i_head";

// Kích thước hộp (m, dùng vẽ khung wireframe FoundationPose lên RGB/Depth ở
// CameraPanel.jsx + box scene 3D ở FoundationPoseObject3D.jsx) — (2026-08-19)
// CHUYỂN sang @/core/robot/boxTargetSize.js (dùng CHUNG với "Kích thước hộp"
// ở ArmIkPage.jsx, xem docstring ở đó) — không còn khai riêng ở đây nữa.