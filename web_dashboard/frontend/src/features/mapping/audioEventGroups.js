/**
 * audioEventGroups.js — nhóm sự kiện âm thanh, DÙNG CHUNG giữa AudioPanel.jsx
 * (chọn nguồn âm thanh cho từng sự kiện) và trang /speech (chỉnh câu thoại
 * TTS từng sự kiện) — tách ra đây để 2 nơi không lặp lại/lệch nhau danh sách.
 *
 * Key khớp state_store.py + drivers/audio_events.py + drivers/speech_catalog.py.
 * Nhãn hiển thị lấy qua i18n key mapping.audio.groups.<groupKey> và
 * mapping.audio.events.<eventKey>.
 */
export const ALERT_GROUPS = [
  { key: "navigation", events: [
    "navigationStarted", "planningRoute", "obstacleDetected", "routeReplanning", "pathNotFound",
    "tooCloseToObstacle", "obstacleCleared", "destinationReached", "emergencyStop",
  ] },
  { key: "perception", events: [
    "detectionStarted", "targetAcquired", "targetLost",
    "alignmentMeasuring", "alignmentAdjusting", "alignmentRecalculating", "alignmentVerifying",
    "solvingArmIk", "graspStarted", "graspCompleted", "graspFailed",
  ] },
  { key: "task", events: ["taskStarted", "taskCompleted", "taskFailed"] },
  { key: "system", events: [
    "batteryLow", "batteryCritical", "chargingStarted", "chargingComplete",
    "wifiConnectionLost", "wifiConnectionRestored",
    "cameraConnectionLost", "cameraConnectionRestored",
    "robotConnectionLost", "robotConnectionRestored", "localizationLost",
    "localizationRestored", "motorTempHigh",
  ] },
];
