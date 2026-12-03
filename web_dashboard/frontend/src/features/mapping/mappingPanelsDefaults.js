/**
 * Trạng thái mở/đóng của các panel ở trang Mapping (Map 2D, Điều khiển, Camera,
 * Lớp hiển thị, Âm thanh, Khớp tay, Tay Inspire, Kịch bản) — đồng bộ qua
 * backend state (section "mappingPanels", dùng ở MappingViewer3D.jsx) giống
 * trạng thái hiển thị mappingVisual: bật/tắt gì sẽ tự lưu xuống backend để
 * giữ nguyên khi tải lại trang.
 */
export const MAPPING_PANELS_DEFAULTS = {
  showMap2d: true,
  showDrive: false,
  showCamera: false,
  showLayers: false,
  showAudio: false,
  showJoints: false,
  showHand: false,
  showVacuumHand: false,
  showScript: false,
};
