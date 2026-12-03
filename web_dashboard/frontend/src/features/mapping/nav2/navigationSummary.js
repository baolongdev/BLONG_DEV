export function summarizeNavigation(state) {
  const control = state?.control_state;
  const goal = state?.goal;
  const streams = state?.streams || {};
  const unavailable = ["global_costmap", "local_costmap", "pose"]
    .filter((name) => streams[name]?.available === false)
    .map((name) => name.replace("global_costmap", "global map")
      .replace("local_costmap", "local map"));
  const tech = [];
  if (control) {
    tech.push(`FSM ${control.fsm_id ?? "?"}`);
    if (control.bridge_state) tech.push(control.bridge_state);
    if (control.fault) tech.push(control.fault);
  } else if (state) tech.push("control ?");
  if (unavailable.length) tech.push(`${unavailable.join("+")} offline`);
  // Goal đã kết thúc êm (succeeded/cancelled) là tin cũ một khi robot đã trở
  // lại rảnh rỗi — hiện nó lẫn vào dòng kỹ thuật chỉ gây rối, không giúp chẩn
  // đoán gì. Các trạng thái lỗi (aborted/failed/blocked/...) vẫn giữ vì đó là
  // lý do trực tiếp của tone "error" bên dưới.
  if (goal?.state && !["idle", "succeeded", "cancelled"].includes(goal.state)) {
    tech.push(`goal ${goal.state}`);
  }

  if (!state) return { tone: "checking", titleKey: "checking", detailKey: "checkingDetail", tech: "" };
  if (!state.nav2_mode_active) return { tone: "off", titleKey: "off", detailKey: "offDetail", tech: tech.join(" · ") };
  if (["queued", "sending", "navigating", "cancelling"].includes(goal?.state)) {
    return { tone: "moving", titleKey: "moving", detailKey: "movingDetail", tech: tech.join(" · ") };
  }
  if (["aborted", "failed", "blocked", "rejected", "timed_out"].includes(goal?.state)) {
    return { tone: "error", titleKey: "goalFailed", detailKey: "goalFailedDetail", tech: tech.join(" · ") };
  }
  // control.fault là text CÒN SÓT LẠI từ lần lỗi trước (backend chỉ xoá khi
  // có 1 RPC thay-đổi-trạng-thái MỚI thành công ghi đè, không tự dọn theo
  // thời gian) — nếu robot đã tự báo `ready: true` (tươi, mỗi lần poll),
  // đừng hiện banner lỗi cho một chuyện đã qua. Vẫn giữ text đó trong dòng
  // kỹ thuật (tech, phía trên) để chẩn đoán khi cần, chỉ không chặn/báo động
  // như đang có lỗi SỐNG.
  if (control?.fault && !control.ready) {
    return { tone: "error", titleKey: "attention", detailKey: "faultDetail", tech: tech.join(" · ") };
  }
  if (!control) return { tone: "warning", titleKey: "connection", detailKey: "connectionDetail", tech: tech.join(" · ") };
  // control.fault vẫn chặn Go THẬT SỰ dù ready=true (POST /goal ở backend và
  // canRun() ở Nav2ControllerPanel.jsx đều gate cứng theo fault, không theo
  // ready) — nếu chỉ dựa "ready" ở đây, banner sẽ báo xanh "Ready to
  // navigate" trong khi nút Go bên cạnh vẫn disabled "Not ready", một trạng
  // thái tự mâu thuẫn. Không dùng lại tone "error" (đó là để dành cho lỗi
  // SỐNG, xem comment ở nhánh fault phía trên) — "warning: robotNotReady" đã
  // đúng ý: chưa chạy được, không phải đang có sự cố khẩn.
  if (!control.ready || control.fsm_id !== 500 || control.owner !== "ai" || control.fault) {
    return { tone: "warning", titleKey: "robotNotReady", detailKey: "robotNotReadyDetail", tech: tech.join(" · ") };
  }
  // Visualization freshness is advisory here. The robot-side safety contract
  // remains authoritative and the managed goal helper rechecks it before
  // accepting motion; a flaky browser DDS stream must not disable Go.
  if (!state.localization_fresh) return { tone: "warning", titleKey: "positionMissing", detailKey: "positionMissingDetail", tech: tech.join(" · ") };
  if ((state.costmaps_available ?? state.lifecycle_active) !== true) return { tone: "warning", titleKey: "mapNotReady", detailKey: "mapNotReadyDetail", tech: tech.join(" · ") };
  return { tone: "ready", titleKey: "ready", detailKey: "readyDetail", tech: tech.join(" · ") };
}
