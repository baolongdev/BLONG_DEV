import { describe, expect, it } from "vitest";
import { summarizeNavigation } from "./navigationSummary";

const ready = {
  nav2_mode_active: true,
  lifecycle_active: true,
  localization_fresh: true,
  safety_healthy: true,
  streams: {},
  control_state: { ready: true, owner: "ai", fsm_id: 500, bridge_state: "idle", fault: "" },
};

describe("summarizeNavigation", () => {
  it("uses a human ready state with a compact technician hint", () => {
    expect(summarizeNavigation(ready)).toMatchObject({
      tone: "ready", titleKey: "ready", tech: "FSM 500 · idle",
    });
  });

  it("prioritizes the authoritative robot blocker and preserves map detail", () => {
    const result = summarizeNavigation({
      ...ready,
      lifecycle_active: false,
      streams: { global_costmap: { available: false }, local_costmap: { available: false } },
      control_state: { ready: false, owner: "ai", fsm_id: 1, bridge_state: "stop_latched", fault: "" },
    });
    expect(result.titleKey).toBe("robotNotReady");
    expect(result.tech).toContain("FSM 1 · stop_latched");
    expect(result.tech).toContain("global map+local map offline");
  });

  it("shows faults before other readiness failures", () => {
    const result = summarizeNavigation({
      ...ready, control_state: { ...ready.control_state, ready: false, fault: "RPC failed" },
    });
    expect(result).toMatchObject({ tone: "error", titleKey: "attention" });
  });

  it("does not show a stale fault as a live error once the robot reports ready again", () => {
    // fault is sticky on the backend — only cleared by the NEXT successful
    // state-changing RPC, not by time or by a plain healthy poll. A
    // ready:true reading means the robot itself is fine right now, so this
    // must not read as a live emergency (tone "error").
    const result = summarizeNavigation({
      ...ready,
      control_state: { ...ready.control_state, ready: true, fault: "Unitree RPC timed out after 3.000000s" },
    });
    expect(result.tone).not.toBe("error");
    // But POST /api/navigation/goal and canRun() both still gate hard on
    // control_state.fault regardless of ready — the banner must NOT claim
    // "ready" while the adjacent Go button stays disabled for the same
    // reading. "robotNotReady" (warning, not error) matches what Go actually
    // does: not runnable yet, but not a live emergency either.
    expect(result.titleKey).toBe("robotNotReady");
    // Still surfaced in the technical line for diagnosis.
    expect(result.tech).toContain("Unitree RPC timed out");
  });
});
