"use client";

// Thanh trượt live cho khối "Căn chỉnh robot lấy vật" — hiện thùng đang lệch
// về bên nào và còn cách bao xa trong lúc canh. Dấu của lateral_error_m theo
// alignment_core.cpp: xem comment ở backend/drivers/script_runner.py's
// _on_align_event — ĐÃ KIỂM CHỨNG bằng quan sát thực tế (robot lệch trái,
// UI từng hiện ngược "phải" trước khi sửa dấu ở đó).
//
// Màu trắng/đen-trong-suốt (KHÔNG dùng token --success/--warning của app) là
// CÓ CHỦ ĐÍCH: component này render CHỒNG LÊN màu nền riêng của block alignBox
// (#047857, xem blockDefs.js — mỗi loại block có màu accent riêng, không phải
// --card/--background của app), giống mọi field khác trong ScriptNode.jsx
// (NumberField/TextField/SelectField). Dùng token app sẽ vỡ tương phản trên
// nền xanh đậm này.
const ALIGN_SLIDE_RANGE_M = 0.15;
// distance_error_m/yaw_error_deg thường dao động rộng hơn lateral_error_m
// lúc mới ACQUIRE/đang di chuyển (robot có thể còn cách xa cả mét, hoặc lệch
// góc lớn) — range rộng hơn để thanh không bị kẹp dí
// sát mép suốt phần lớn thời gian canh, chỉ hẹp gần lại lúc thật sự gần hội tụ.
const DISTANCE_SLIDE_RANGE_M = 0.3;
const YAW_SLIDE_RANGE_DEG = 30;

// backend/drivers/box_alignment.py's run_alignment() state strings ->
// i18n key under mapping.script.align.states. GOAL_1/GOAL_2/... all map
// to "moving"; the goal number isn't meaningful to the operator.
const ALIGN_STATE_KEYS = {
  ACQUIRE: "acquiring",
  ACQUIRE_GEOMETRY: "acquiring",
  RETRY_NAV_GOAL: "retrying",
  VERIFY_LATERAL_REVERSAL: "verifying",
  STOPPING_TO_REMEASURE: "verifying",
  REMEASURE: "verifying",
  SETTLE: "settling",
  ALIGNED: "aligned",
};

// Cùng danh sách state với backend/drivers/script_runner.py's
// _CONFIRMED_CENTER_STATES — _within_tolerance() (box_alignment.py) đòi hỏi
// CẢ BA sai số (distance/lateral/yaw) cùng lúc nằm trong ngưỡng trước khi
// state machine chuyển sang các state này, nên "đã hội tụ" là một điều kiện
// CHUNG cho cả 3 thanh — tô xanh đồng thời khi state xác nhận, không tô từng
// thanh riêng theo ngưỡng số (tránh lặp lại 3 hằng số tolerance ở đây, dễ
// lệch khỏi giá trị thật bên backend).
const CONFIRMED_STATES = new Set(["SETTLE", "ALIGNED"]);

function stateLabel(state, t) {
  if (!state) return null;
  const key = state.startsWith("GOAL_") ? "moving" : ALIGN_STATE_KEYS[state];
  return key ? t(`mapping.script.align.states.${key}`) : state;
}

// Một thanh trượt dùng chung cho lateral/distance/yaw — chấm tô xanh khi
// `active` (đã hội tụ thật), vàng khi còn đang canh.
function ErrorBar({ value, range, active }) {
  const v = typeof value === "number" ? value : 0;
  const clamped = Math.max(-range, Math.min(range, v));
  const percent = 50 + (clamped / range) * 50;
  return (
    <div className="relative mx-1.5 h-2 rounded-full bg-white/10">
      <div className="absolute inset-y-0 left-1/2 w-px bg-white/25" />
      <div
        className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-black/60 ${
          active ? "bg-lime-400" : "bg-amber-400"
        }`}
        style={{ left: `${percent}%` }}
      />
    </div>
  );
}

export default function AlignProgressSlide({ progress, t }) {
  // side=null (KHÔNG phải "center") khi backend chưa có hình học nào cả — vd
  // FoundationPose chưa/mất dấu thùng (xem backend/drivers/script_runner.py's
  // _on_align_event) — hiện rõ "đang tìm" thay vì im lặng bỏ trống, để phân
  // biệt với "đã đo được, đang lệch bên nào đó".
  const sideLabel = progress.side
    ? ({
        left: t("mapping.script.align.left"),
        right: t("mapping.script.align.right"),
        center: t("mapping.script.align.centered"),
      }[progress.side] || progress.side)
    : t("mapping.script.align.searching");
  const sideColor = progress.side === "center" ? "text-emerald-200" : "text-amber-200";
  const converged = CONFIRMED_STATES.has(progress.state);
  // Live state (measuring/moving/settling/aligned/...) instead of a static
  // title — so the operator can tell "just one raw sample, not confirmed
  // yet" (acquiring/moving) apart from "held in tolerance long enough to
  // actually count" (settling/aligned), matching what side="center" now
  // requires (see backend/drivers/script_runner.py's _on_align_event).
  const titleLabel = stateLabel(progress.state, t) || t("mapping.script.align.title");
  const hasDistance = typeof progress.distance_error_m === "number";
  const hasYaw = typeof progress.yaw_error_deg === "number";
  return (
    <div className="mt-1.5 rounded-md border border-white/15 bg-black/20 px-2 py-1.5">
      <div className="mb-1 flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 text-[10px] text-white/70">
        <span className="min-w-0 break-words">{titleLabel}</span>
        <span className={`min-w-0 break-words text-right font-semibold [overflow-wrap:anywhere] ${sideColor}`}>
          {sideLabel}{typeof progress.lateral_error_m === "number"
            ? ` · ${Math.abs(progress.lateral_error_m).toFixed(2)}m` : ""}
        </span>
      </div>
      <ErrorBar value={progress.lateral_error_m} range={ALIGN_SLIDE_RANGE_M} active={progress.side === "center"} />

      {hasDistance && (
        <>
          <p className="mb-1 mt-1.5 break-words text-[10px] text-white/70 [overflow-wrap:anywhere]">
            {t("mapping.script.align.distance", { value: progress.distance_error_m.toFixed(2) })}
          </p>
          <ErrorBar value={progress.distance_error_m} range={DISTANCE_SLIDE_RANGE_M} active={converged} />
        </>
      )}

      {hasYaw && (
        <>
          <p className="mb-1 mt-1.5 break-words text-[10px] text-white/70 [overflow-wrap:anywhere]">
            {t("mapping.script.align.yaw", { value: progress.yaw_error_deg.toFixed(1) })}
          </p>
          <ErrorBar value={progress.yaw_error_deg} range={YAW_SLIDE_RANGE_DEG} active={converged} />
        </>
      )}

      {typeof progress.goal_x === "number" && (
        <p className="mt-1 break-words text-[10px] text-white/50 [overflow-wrap:anywhere]">
          goal=({progress.goal_x.toFixed(2)}, {progress.goal_y.toFixed(2)}, {progress.goal_yaw_deg.toFixed(1)}°)
        </p>
      )}
      {Array.isArray(progress.motion_logs) && progress.motion_logs.length > 0 && (
        <div className="mt-1.5 max-h-24 overflow-y-auto rounded border border-white/10 bg-black/25 p-1 font-mono text-[9px] leading-snug text-white/65">
          {progress.motion_logs.map((line, index) => (
            <div key={`${index}-${line}`} className="break-words [overflow-wrap:anywhere]">
              {line}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
