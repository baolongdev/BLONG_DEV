"use client";

/** Nav2 ownership status and readiness control. */
import { useCallback, useState } from "react";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { apiErrorMessage } from "@/lib/apiError";
import { useNav2State } from "./useNav2State";

// Các bridge_state được coi là "sẵn sàng nhận goal" — không chỉ mỗi "ready".
// Xem spec §4.1: "idle/stopped/stale_stopped/active" đều là trạng thái nghỉ
// hợp lệ giữa các lần điều hướng, KHÔNG phải lỗi.
const READY_BRIDGE_STATES = new Set(["ready", "idle", "stopped", "stale_stopped", "active"]);

// Predicate "Run/Chạy enabled" — hàm thuần, test riêng ở canRun.test.js.
// Dùng để HIỂN THỊ ở panel này (Task 8, chỉ đọc); Task 9 (Nav2Map2D.jsx) sẽ
// dùng lại đúng hàm này để khoá nút gửi goal.
export function canRun(state) {
  return !!state
    && state.control_state?.ready === true
    && state.control_state?.owner === "ai"
    && state.control_state?.fsm_id === 500
    && !state.control_state?.fault
    && READY_BRIDGE_STATES.has(state.control_state?.bridge_state);
}

// Return the first readiness blocker for display beside the disabled action.
export function notReadyReason(state) {
  if (!state) return "stateUnavailable";
  const cs = state.control_state;
  if (cs?.ready !== true) return "notReadyFlag";
  if (cs?.owner !== "ai") return "ownerMismatch";
  if (cs?.fsm_id !== 500) return "fsmNot500";
  if (cs?.fault) return "fault";
  if (!READY_BRIDGE_STATES.has(cs?.bridge_state)) {
    return cs?.bridge_state === "stop_latched" ? "bridgeStopLatched" : "bridgeOther";
  }
  return null;
}

export default function Nav2ControllerPanel() {
  const { t } = useI18n();
  const { state, loading, error } = useNav2State();
  const [busyAction, setBusyAction] = useState(null); // "arm" | "disarm" | null
  const [actionMsg, setActionMsg] = useState(null);

  // POST /api/navigation/{arm,disarm,prepare_locomotion} — không await
  // pollFsmResult kiểu FSM vì /state đã tự poll 2s/lần (useNav2State).
  const callAction = useCallback(async (action) => {
    setBusyAction(action);
    setActionMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/${action}`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setActionMsg(apiErrorMessage(d, t("mapping.nav2.actionFailed")));
      return d;
    } catch (e) {
      setActionMsg(e.message || String(e));
      return null;
    } finally {
      setBusyAction(null);
    }
  }, [t]);

  // FSM transitions remain exclusive to the dedicated sidebar controls.
  const handleClick = useCallback(async () => {
    if (!state?.nav2_mode_active) {
      await callAction("arm");
      return;
    }
    // Disarming is a safe ownership handoff and must remain available even
    // when Nav2 has lost costmap/localization readiness. The disarm endpoint
    // stops motion before releasing the Nav2 command ownership; DDS costmap
    // publishers are not stopped.
    await callAction("disarm");
  }, [state, callAction, t]);

  const runOk = canRun(state);

  // The single button represents inactive, ready and blocked states.
  return (
    <div className="space-y-1 text-xs">
      {loading && !state && (
        <p className="text-muted-foreground">…</p>
      )}
      {error && !state && (
        <p className="text-[10px] leading-snug text-warning">{error}</p>
      )}

      {state && (
        <>
          <button
            type="button"
            disabled={busyAction !== null}
            title={
              busyAction ? "…"
                : !state.nav2_mode_active
                  ? t("mapping.nav2.armHint")
                  : runOk
                    ? t("mapping.nav2.disarmHint")
                    : t("mapping.nav2.useFsmSidebar")
            }
            onClick={handleClick}
            className={cn(
              "w-full rounded border px-2 py-1.5 font-semibold transition-colors",
              "disabled:cursor-wait disabled:opacity-100",
              !state.nav2_mode_active &&
                "border-primary bg-primary text-primary-foreground hover:bg-primary/90",
              state.nav2_mode_active && runOk &&
                "border-success bg-success text-success-foreground hover:bg-success/90",
              state.nav2_mode_active && !runOk &&
                "border-warning bg-warning text-warning-foreground hover:bg-warning/90",
            )}
          >
            {busyAction
              ? "…"
              : !state.nav2_mode_active
                ? t("mapping.nav2.arm")
                : runOk
                  ? `✓ ${t("mapping.nav2.ready")}`
                  : `✗ ${t("mapping.nav2.notReady")}`}
          </button>
          {actionMsg && (
            <p className="text-[10px] leading-snug text-muted-foreground">{actionMsg}</p>
          )}
        </>
      )}
    </div>
  );
}
