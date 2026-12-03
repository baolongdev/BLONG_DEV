/**
 * Cài đặt hiển thị cho panel "Lớp hiển thị" ở trang Mapping — đồng bộ qua
 * backend state (section "mappingVisual", dùng ở MappingViewer3D.jsx), KHÔNG
 * chung với POSE_VISUAL_DEFAULTS của trang Pose: hai trang có thể muốn giá
 * trị khác nhau (ví dụ Mapping cần point cloud mờ hơn để nhìn xuyên qua
 * costmap).
 */
export const MAPPING_VISUAL_DEFAULTS = {
  // 2026-08-26: bật/tắt 6 lớp chính của panel (trước đây là useState riêng,
  // KHÔNG lưu gì cả — mất hết mỗi lần F5). Gộp vào đây để dùng chung máy
  // load/save đã có của khối "visual" (đồng bộ realtime lên backend qua
  // stateService). Mặc định tắt hết theo yêu cầu người dùng.
  showLivox: false,
  showFov: false,
  showGrid: true,
  showRobot: true,
  showSkeleton: false,
  showCostmap3d: false,
  livoxOpacity: 0.9,
  depthOpacity: 0.9,
  fovOpacity: 0.45,
  fovShowLabels: false,
  fovShowFloorRings: true,
  // 2026-08-26: TẮT MẶC ĐỊNH theo yêu cầu người dùng — cùng "mặc định tắt hết"
  // với các lớp hiển thị khác ở MappingViewer3D.jsx (showLivox/showGrid/
  // showRobot/showCostmap3d).
  robotEdges: true,
  bodyColor: "#f5f5f5",
  skeletonBoneGlow: false,
  skeletonJointRadius: 0.0065,
  skeletonShowLabels: false,
  // Trục XYZ tại mỗi khớp — ĐỘC LẬP với Skeleton (giống trang Pose): cần
  // G1Model emitQuaternions=true mới có dữ liệu quat để vẽ, xem MappingViewer3D.jsx.
  showJointAxes: false,
  jointAxisScale: 0.08,
  gridCellSize: 0.5,
  gridFadeDistance: 30,
  costmapOpacity: 0.75,
};
