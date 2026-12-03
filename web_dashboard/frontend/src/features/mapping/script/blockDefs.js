/**
 * blockDefs.js — định nghĩa các loại "khối" (block) trong panel Kịch bản
 * (ScriptPanel.jsx), kiểu kéo-thả/xếp chồng như Scratch. Thứ tự trong cây
 * block chính là thứ tự chạy; khối "Nếu" chứa hai danh sách con Đúng/Sai.
 *
 * Registry dạng bảng tra (map theo blockType) để BỔ SUNG THÊM LOẠI KHỐI MỚI
 * sau này chỉ cần thêm một entry ở đây — không phải sửa ScriptNode.jsx hay
 * useScriptRunner.js's cấu trúc chung.
 */

export const BLOCK_TYPES = {
  vacuumSystemOn: {
    labelKey: "mapping.script.blocks.vacuumSystemOn",
    color: "#6b21a8",
    defaultParams: {},
  },
  vacuumSystemOff: {
    labelKey: "mapping.script.blocks.vacuumSystemOff",
    color: "#6b21a8",
    defaultParams: {},
  },
  start: {
    labelKey: "mapping.script.blocks.start",
    color: "#475569",
    handles: { in: false, out: ["out"] },
    defaultParams: {},
  },
  goto: {
    labelKey: "mapping.script.blocks.goto",
    color: "#1d4ed8", // xanh dương đậm — chữ trắng đạt tương phản tốt
    handles: { in: true, out: ["out"] },
    // NavigateToPose luôn cần một hướng đích; hiển thị đúng giá trị 0° thay vì
    // từng ghi "tự do" trong khi backend âm thầm gửi yaw=0.
    defaultParams: { x: 0, y: 0, yaw: 0 },
  },
  alignBox: {
    labelKey: "mapping.script.blocks.alignBox",
    color: "#047857",
    handles: { in: true, out: ["out"] },
    // Khớp profile tiếp cận riêng của box_alignment: tâm mục tiêu 0.30m,
    // Dung sai vừa đủ cho nhiễu pose; giữ ổn định 3s trước khi hoàn tất.
    // distanceTolerance/lateralTolerance/yawToleranceDeg/settleTime — ngưỡng
    // dừng + thời gian giữ ổn định, default khớp box_alignment.py.
    defaultParams: {
      distance: 0.30,
      distanceTolerance: 0.03,
      lateralTolerance: 0.04,
      yawToleranceDeg: 5,
      settleTime: 3.0,
    },
  },
  footprintProfile: {
    labelKey: "mapping.script.blocks.footprintProfile",
    color: "#0f766e",
    handles: { in: true, out: ["out"] },
    // Explicitly separate "aligned" from "holding". The carrying profile is
    // normally placed after a successful grasp; robot restores bare geometry.
    defaultParams: { profile: "carrying" },
  },
  wait: {
    labelKey: "mapping.script.blocks.wait",
    color: "#b45309", // hổ phách đậm — giữ nhóm Control nhưng dễ đọc hơn
    handles: { in: true, out: ["out"] },
    defaultParams: { seconds: 1 },
  },
  gesture: {
    labelKey: "mapping.script.blocks.gesture",
    color: "#7c3aed", // tím — nhóm "hình dáng/hành vi" như Looks trong Scratch
    handles: { in: true, out: ["out"] },
    defaultParams: { name: "" },
  },
  if: {
    labelKey: "mapping.script.blocks.ifElse",
    color: "#b45309", // cùng nhóm điều khiển như "wait" (if/else cũng là Control trong Scratch)
    handles: { in: true, out: ["true", "false"] },
    defaultParams: { conditionType: "always_true", conditionParams: {} },
  },
  repeat: {
    labelKey: "mapping.script.blocks.repeat",
    color: "#c2410c",
    handles: { in: true, out: ["body", "done"] },
    defaultParams: { times: 3 },
  },
  while: {
    labelKey: "mapping.script.blocks.while",
    color: "#c2410c",
    handles: { in: true, out: ["body", "done"] },
    // maxIterations là chốt an toàn bắt buộc để một điều kiện luôn đúng
    // không giữ robot chạy vô hạn.
    defaultParams: {
      conditionType: "always_true",
      conditionParams: {},
      maxIterations: 100,
    },
  },
  setVariable: {
    labelKey: "mapping.script.blocks.setVariable",
    color: "#b45309",
    handles: { in: true, out: ["out"] },
    defaultParams: { name: "counter", value: 0 },
  },
  changeVariable: {
    labelKey: "mapping.script.blocks.changeVariable",
    color: "#b45309",
    handles: { in: true, out: ["out"] },
    defaultParams: { name: "counter", delta: 1 },
  },
  audio: {
    labelKey: "mapping.script.blocks.audio",
    color: "#be185d", // hồng đậm — nhóm "âm thanh" như Sound trong Scratch
    handles: { in: true, out: ["out"] },
    // name: tên file trong thư viện âm thanh (backend/audio_library/*.wav,
    // xem drivers/audio.py's list_library()) — chạy đợi phát xong (giống
    // "Cử chỉ tay" đợi hết busy) rồi mới sang bước kế tiếp, xem runAudio() ở
    // useScriptRunner.js.
    defaultParams: { name: "" },
  },
  inspireHand: {
    labelKey: "mapping.script.blocks.inspireHand",
    color: "#0f766e", // xanh ngọc — nhóm "tay ngón" (Inspire RH56DFQ, rt/inspire)
    handles: { in: true, out: ["out"] },
    // action: xem INSPIRE_HAND_ACTIONS. side/presetName chỉ áp dụng khi
    // action="preset" (engage/release luôn tác động cả hai tay — driver
    // dùng chung một kết nối DDS cho cả 12 motor, xem drivers/inspire_hand.py).
    defaultParams: { action: "engage", side: "both", presetName: "" },
  },
  armJoints: {
    labelKey: "mapping.script.blocks.armJoints",
    color: "#15803d", // xanh lá đậm — nhóm "khớp vai/khuỷu/cổ tay" (rt/arm_sdk, khác Inspire)
    handles: { in: true, out: ["out"] },
    // action: xem ARM_JOINTS_ACTIONS. poseName/settleS chỉ áp dụng khi
    // action="goto_pose" — poseName: tên tư thế trong poses.json CHUNG với
    // panel Khớp tay/Arm IK (xem GET /api/joints/poses). settleS: sau khi
    // backend báo hết bận (ramp xong), chờ thêm settleS giây cho khớp ổn định
    // hẳn (hết rung/dao động dư) trước khi cho bước kế tiếp (vd. Release)
    // chạy — xem runArmJoints() ở useScriptRunner.js.
    //
    // action="box_grip_ik": y hệt nút "Giải IK theo thùng detect" + "Áp dụng"
    // ở panel Khớp tay (JointControl.jsx) gộp làm MỘT bước — đọc FoundationPose
    // đang track, giải IK, gửi thẳng xuống tay thật qua /api/joints/pose-target.
    // BẮT BUỘC đã Engage từ một khối trước đó trong kịch bản (không tự Engage
    // giúp, giống mọi action khác ở đây) và FoundationPose đang track được vật
    // gì đó — không thì báo lỗi, không đi tiếp mù. settleS DÙNG CHUNG ý nghĩa
    // với goto_pose (chờ khớp hết rung sau khi ramp xong).
    defaultParams: { action: "engage", poseName: "", settleS: 2 },
  },
  detection: {
    labelKey: "mapping.script.blocks.detection",
    color: "#be185d", // hồng — cùng nhóm "cảm nhận" như "audio", đều là I/O cảm biến/loa
    handles: { in: true, out: ["out"] },
    // action: xem DETECTION_ACTIONS. Gọi thẳng foundationpose_dds.send_command()
    // (driver DDS đọc pose vật thể) — xem drivers/script_runner.py's
    // _run_detection(). Dùng để tắt tracking khi không cần bắt vật thể, tránh
    // observe_target() cứ báo "Target lost" giả trong lúc đó (xem audioMute
    // bên dưới nếu muốn im hẳn thay vì chỉ tắt nguồn phát sự kiện).
    defaultParams: { action: "start" },
  },
  audioMute: {
    labelKey: "mapping.script.blocks.audioMute",
    color: "#be185d", // cùng nhóm "âm thanh" như "audio"
    handles: { in: true, out: ["out"] },
    // action: xem AUDIO_MUTE_ACTIONS. Cờ TOÀN CỤC chặn mọi audio event (xem
    // drivers/audio_events.py's set_muted()) — không đụng bảng audioAlerts
    // (file-cho-từng-sự-kiện) của người dùng, không lưu qua restart backend.
    defaultParams: { action: "mute" },
  },
  camera: {
    labelKey: "mapping.script.blocks.camera",
    color: "#0369a1", // xanh da trời đậm — nhóm "cảm biến hình ảnh", tách khỏi
    // nhóm hồng "detection/audio*" (đó là cảm biến vật thể/âm thanh, đây là
    // nguồn hình ảnh RealSense D435i).
    handles: { in: true, out: ["out"] },
    // action: xem CAMERA_ACTIONS. Camera chạy ở TIẾN TRÌNH RIÊNG
    // (camera_process.py) khác backend chính — _run_camera() ở
    // drivers/script_runner.py gọi qua HTTP loopback tới tiến trình đó
    // (giống api/sensors_api.py's proxy) thay vì gọi thẳng hàm Python như
    // mọi block khác ở đây.
    defaultParams: { action: "on" },
  },
  stop: {
    labelKey: "mapping.script.blocks.stop",
    color: "#475569", // xám — cùng nhóm "điều khiển luồng" như "start"
    // Không có handle "out": kịch bản tự kết thúc khi vòng lặp chạy tới đây,
    // không cần nối dây đi đâu — xem drivers/script_runner.py's _run_loop()
    // (node không có cạnh ra tiếp thì current_id = None, kết thúc bình
    // thường, KHÔNG cần runner riêng cho blockType này).
    handles: { in: true, out: [] },
    defaultParams: {},
  },
  livoxProcessing: {
    labelKey: "mapping.script.blocks.livoxProcessing",
    color: "#0369a1", // cùng nhóm xanh da trời "cảm biến hình ảnh" như "camera"
    handles: { in: true, out: ["out"] },
    // action: xem LIVOX_PROCESSING_ACTIONS. Bật/tắt voxel-downsample +
    // density filter của LiDAR point cloud (xem drivers/livox_ros2.py's
    // PROCESSING_ENABLED) — MẶC ĐỊNH TẮT (chỉ range-filter + hiện thẳng lên,
    // đỡ tốn CPU liên tục), bật lên bằng khối này lúc thật sự cần bản đồ
    // mượt hơn (vd trước một đoạn cần nhìn rõ vật cản nhỏ), rồi tắt lại.
    defaultParams: { action: "off" },
  },
};

// Loại khối cho phép thêm từ bảng công cụ (không cho thêm "start" — chỉ có
// ĐÚNG MỘT khối bắt đầu, đã có sẵn khi tạo kịch bản mới).
export const PALETTE_TYPES = [
  "goto", "alignBox", "footprintProfile", "wait", "if", "repeat", "while", "setVariable", "changeVariable",
  "gesture", "audio", "inspireHand", "armJoints", "vacuumSystemOn", "vacuumSystemOff",
  "detection", "audioMute", "livoxProcessing", "stop",
];

export const PALETTE_GROUPS = [
  { key: "vacuumHand", types: ["vacuumSystemOn", "vacuumSystemOff"] },
  { key: "navigation", types: ["goto", "alignBox", "footprintProfile"] },
  { key: "control", types: ["wait", "if", "repeat", "while", "stop"] },
  { key: "variables", types: ["setVariable", "changeVariable"] },
  { key: "actions", types: ["gesture", "inspireHand", "armJoints"] },
  { key: "io", types: ["audio", "detection", "audioMute", "livoxProcessing"] },
];

export const INSPIRE_HAND_ACTIONS = {
  engage: { labelKey: "mapping.script.inspireActions.engage" },
  release: { labelKey: "mapping.script.inspireActions.release" },
  preset: { labelKey: "mapping.script.inspireActions.preset" },
};

export const HAND_SIDES = {
  both: { labelKey: "mapping.script.handSides.both" },
  left: { labelKey: "mapping.script.handSides.left" },
  right: { labelKey: "mapping.script.handSides.right" },
};

export const ARM_JOINTS_ACTIONS = {
  engage: { labelKey: "mapping.script.armActions.engage" },
  release: { labelKey: "mapping.script.armActions.release" },
  goto_pose: { labelKey: "mapping.script.armActions.gotoPose" },
  box_grip_ik: { labelKey: "mapping.script.armActions.boxGripIk" },
};

export const DETECTION_ACTIONS = {
  start: { labelKey: "mapping.script.detectionActions.start" },
  stop: { labelKey: "mapping.script.detectionActions.stop" },
};

export const AUDIO_MUTE_ACTIONS = {
  mute: { labelKey: "mapping.script.audioMuteActions.mute" },
  unmute: { labelKey: "mapping.script.audioMuteActions.unmute" },
};

export const CAMERA_ACTIONS = {
  on: { labelKey: "mapping.script.cameraActions.on" },
  off: { labelKey: "mapping.script.cameraActions.off" },
};

export const LIVOX_PROCESSING_ACTIONS = {
  on: { labelKey: "mapping.script.livoxProcessingActions.on" },
  off: { labelKey: "mapping.script.livoxProcessingActions.off" },
};

export const FOOTPRINT_PROFILES = {
  robot: { labelKey: "mapping.script.footprintProfiles.robot" },
  carrying: { labelKey: "mapping.script.footprintProfiles.carrying" },
};

export const CONDITION_TYPES = {
  always_true: {
    labelKey: "mapping.script.conditions.alwaysTrue",
    defaultParams: {},
  },
  fsm_equals: {
    labelKey: "mapping.script.conditions.fsmEquals",
    defaultParams: { fsmId: null },
  },
  battery_below: {
    labelKey: "mapping.script.conditions.batteryBelow",
    defaultParams: { percent: 20 },
  },
  variable_compare: {
    labelKey: "mapping.script.conditions.variableCompare",
    defaultParams: { name: "counter", operator: "lt", value: 10 },
  },
};

export const COMPARE_OPERATORS = {
  eq: { label: "=" },
  ne: { label: "≠" },
  lt: { label: "<" },
  lte: { label: "≤" },
  gt: { label: ">" },
  gte: { label: "≥" },
};
