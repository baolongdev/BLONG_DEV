import { canRun } from "./Nav2ControllerPanel";

test("blocked when fault is set even if bridge_state is ready", () => {
  expect(canRun({
    control_state: { ready: true, owner: "ai", fsm_id: 500, fault: "rpc_timeout", bridge_state: "ready" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
  })).toBe(false);
});

test("allowed when bridge_state is idle, not just literal 'ready'", () => {
  expect(canRun({
    control_state: { ready: true, owner: "ai", fsm_id: 500, fault: "", bridge_state: "idle" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
  })).toBe(true);
});

test("blocked when owner is not ai", () => {
  expect(canRun({
    control_state: { ready: true, owner: "human", fsm_id: 500, fault: "", bridge_state: "idle" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
})).toBe(false);
});

test("visualization stream flicker is advisory when robot control is ready", () => {
  expect(canRun({
    control_state: { ready: true, owner: "ai", fsm_id: 500, fault: "", bridge_state: "idle" },
    lifecycle_active: false, localization_fresh: false, safety_healthy: false,
  })).toBe(true);
});
