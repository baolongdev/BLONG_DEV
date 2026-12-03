// Smoke-render tests for Nav2Map2D — verify it renders costmap/plan/pose
// data (via a synthetic base64-encoded costmap fixture, since Nav2 lifecycle
// is inactive on the real robot right now — see task-9-brief.md step 6) and
// that it never crashes on the {"ok": false, "error": ...} failure shape
// every /api/navigation/{map,plan,pose} endpoint returns while Nav2 is
// inactive. No Chromium in this agent's environment (brief step 6 wants a
// browser check) so this RTL mount + a hand-rolled fake 2D context is the
// substitute evidence — jsdom's HTMLCanvasElement.getContext("2d") returns
// null by default (canvas isn't implemented), so without the fake, every
// draw* callback would bail out silently instead of actually being
// exercised.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, fireEvent, act } from "@testing-library/react";
import { I18nProvider } from "@/core/i18n";
import { TooltipProvider } from "@/components/ui/tooltip";
import Nav2Map2D from "./Nav2Map2D";

// jsdom does not implement ResizeObserver at all.
class FakeResizeObserver {
  observe() {}
  disconnect() {}
}

// Minimal fake CanvasRenderingContext2D — enough surface for every draw*
// helper in Nav2Map2D.jsx to run without throwing. Style properties
// (strokeStyle, fillStyle, lineWidth, ...) are plain read/write via the
// Proxy's default get/set; every method used by the component is a no-op
// except createImageData, which buildCostmapImage() needs a real-shaped
// return from.
const drawnPlanStrokes = [];

function makeFakeCtx() {
  let path = [];
  let dash = [];
  const noop = () => {};
  const target = {
    save: noop, restore: noop, translate: noop, rotate: noop,
    beginPath: () => { path = []; },
    moveTo: (x, y) => path.push(["M", x, y]),
    lineTo: (x, y) => path.push(["L", x, y]),
    quadraticCurveTo: (...args) => path.push(["Q", ...args]), closePath: noop,
    stroke() {
      if (this.strokeStyle === "#facc15") drawnPlanStrokes.push({ path: path.map((point) => [...point]), dash: [...dash], alpha: this.globalAlpha });
    },
    fill: noop, arc: noop, fillRect: noop, fillText: noop,
    setLineDash: (values) => { dash = [...values]; }, setTransform: noop, drawImage: noop, putImageData: noop,
    createImageData: (w, h) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }),
  };
  return new Proxy(target, {
    get: (t, prop) => t[prop],
    set: (t, prop, value) => { t[prop] = value; return true; },
  });
}

// A tiny 4x4 costmap with a MIX of free/lethal/unknown/gradient bytes,
// base64-encoded — enough to exercise buildCostmapImage's decode path
// without a real costmap file. Deliberately NOT all-zero: an all-zero
// fixture can't distinguish "correctly decoded as free" from "silently
// NaN-clamped to the same transparent pixel" (see buildCostmapImage.test.js,
// which is the actual pixel-level regression test for that bug — this
// smoke test only needs to prove the component doesn't crash on a
// realistic, non-degenerate costmap).
const FIXTURE_COSTMAP_B64 = btoa(String.fromCharCode(
  0, 254, 255, 128, 0, 100, 253, 0, 254, 0, 200, 255, 0, 50, 254, 0,
));

function navGetResponse(url) {
  if (url.includes("/api/navigation/state")) {
    return {
      nav2_mode_active: true,
      lifecycle_active: true,
      localization_fresh: true,
      safety_healthy: true,
      control_state: {
        ready: true, owner: "ai", fsm_id: 500, bridge_state: "idle", fault: "",
      },
    };
  }
  if (url.includes("/api/navigation/map")) {
    return {
      frame_id: "map", resolution: 0.05, size_x: 4, size_y: 4,
      origin: { x: -0.1, y: -0.1, yaw: 0 }, data: FIXTURE_COSTMAP_B64,
      stale: false, map_source: "nav2_costmap",
    };
  }
  if (url.includes("/api/navigation/plan")) {
    return {
      frame_id: "map",
      poses: [{ x: 0, y: 0, yaw: 0 }, { x: 1, y: 0.5, yaw: 0.2 }, { x: 2, y: 1, yaw: 0.3 }],
      stale: false,
    };
  }
  if (url.includes("/api/navigation/pose")) {
    return {
      frame_id: "map", x: 0.2, y: 0.1, z: 0, qx: 0, qy: 0, qz: 0, qw: 1, yaw: 0.1, stale: false,
    };
  }
  return {};
}

function mockFetch(overrides = {}) {
  return vi.fn((url) => {
    const href = String(url);
    for (const [key, value] of Object.entries(overrides)) {
      if (href.includes(key)) return Promise.resolve({ ok: true, json: async () => value });
    }
    return Promise.resolve({ ok: true, json: async () => navGetResponse(href) });
  });
}

function renderMap(overrides, props) {
  vi.stubGlobal("fetch", mockFetch(overrides));
  return render(
    <I18nProvider defaultLocale="en">
      <TooltipProvider>
        <Nav2Map2D {...props} />
      </TooltipProvider>
    </I18nProvider>,
  );
}

describe("Nav2Map2D", () => {
  beforeEach(() => {
    drawnPlanStrokes.length = 0;
    vi.stubGlobal("ResizeObserver", FakeResizeObserver);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      width: 400, height: 300, left: 0, top: 0, right: 400, bottom: 300, x: 0, y: 0, toJSON() {},
    });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => makeFakeCtx());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("preserves a tight reverse turn without thinning vertices or rounding the route", async () => {
    const { unmount } = renderMap({
      "/api/navigation/plan": { frame_id: "map", stale: false, poses: [
        { x: 0, y: 0 }, { x: 0.05, y: 0 }, { x: 0.05, y: 0.05 }, { x: 0, y: 0.05 }, { x: 0, y: 0 },
      ] },
    });
    await waitFor(() => expect(drawnPlanStrokes.length).toBeGreaterThan(0));
    const { path, dash, alpha } = drawnPlanStrokes.at(-1);
    expect(path.map(([type]) => type)).toEqual(["M", "L", "L", "L", "L"]);
    expect(path[1][1] - path[0][1]).toBeCloseTo(1.7);
    expect(path[2][2] - path[1][2]).toBeCloseTo(-1.7);
    expect(path[3][1] - path[2][1]).toBeCloseTo(-1.7);
    expect(path[4].slice(1)).toEqual(path[0].slice(1));
    expect(dash).toEqual([]);
    expect(alpha).toBe(1);
    unmount();
  });

  it("distinguishes an old path from a live route", async () => {
    const { unmount } = renderMap({
      "/api/navigation/plan": { ...navGetResponse("/api/navigation/plan"), stale: true },
    });
    await waitFor(() => expect(drawnPlanStrokes.length).toBeGreaterThan(0));
    expect(drawnPlanStrokes.at(-1)).toMatchObject({ dash: [5, 4], alpha: 0.45 });
    unmount();
  });

  it("does not overlay a plan from a different coordinate frame", async () => {
    const { unmount } = renderMap({
      "/api/navigation/plan": { ...navGetResponse("/api/navigation/plan"), frame_id: "odom" },
    });
    await waitFor(() => expect(screen.queryByText(/costmap unavailable/i)).not.toBeInTheDocument());
    await act(async () => {});
    expect(drawnPlanStrokes).toHaveLength(0);
    unmount();
  });

  it("renders a canvas and draws the fixture costmap/plan/pose without crashing", async () => {
    const { container, unmount } = renderMap();
    await waitFor(() => {
      expect(container.querySelector("canvas")).toBeInTheDocument();
    });
    // Legend always renders once mounted — proof the component got past the
    // first draw pass without throwing.
    expect(screen.getByText("Nav2 plan")).toBeInTheDocument();
    // Let the first poll tick (map/plan/pose fetches) fully settle BEFORE
    // the test ends: otherwise its pending promise chain resolves during
    // hook teardown, after afterEach has already un-stubbed ResizeObserver
    // — a leftover setState there re-runs the size-tracking effect against
    // an undefined global and blows up as an "uncaught" error attributed to
    // whichever test happened to be running at the time.
    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });
    unmount();
  });

  it("does not crash on the {ok:false} failure shape for map/plan/pose (Nav2 lifecycle inactive)", async () => {
    const { unmount } = renderMap({
      "/api/navigation/map": { ok: false, error: "costmap unavailable" },
      "/api/navigation/plan": { ok: false, error: "plan unavailable" },
      "/api/navigation/pose": { ok: false, error: "pose unavailable" },
    });
    await waitFor(() => {
      expect(screen.getByText(/costmap unavailable|nav2 map/i)).toBeInTheDocument();
    });
    unmount();
  });

  // Dashboard odometry remains the pose fallback when Nav2 pose is unavailable.
  it("still renders the robot pose (no poseUnavailable hint) using dashboard /dog_odom pose when Nav2's own pose is unavailable", async () => {
    const { unmount } = renderMap({
      "/api/navigation/pose": { ok: false, error: "pose unavailable" },
      "/api/sensors/livox/odom": {
        pose: { x: 0.5, y: -0.3, z: 0, yaw: 0.4, valid: true },
        status: { connected: true },
      },
    });
    await waitFor(() => {
      expect(screen.queryByText(/robot pose unavailable/i)).not.toBeInTheDocument();
    });
    unmount();
  });

  // Regression for the "chấm robot nhảy/giật vị trí đột ngột" bug: Nav2's own
  // /api/navigation/pose ("map" frame, SLAM/loop-closure corrected) and
  // /api/sensors/livox/odom ("odom" frame, odometry.py's raw dead-reckoning,
  // origin unrelated to the map frame) can differ by METERS at the same
  // instant — verified live on the robot (map frame ~(0.03,-0.03) vs
  // dashboard odom ~(3.0,0.28) simultaneously). rt/unitree/slam_mapping/odom
  // dropping out for a beat (marking pose.stale=true) is normal and recovers
  // on its own; it must NOT make the component swap to the other frame and
  // back, which reads as the robot teleporting meters across the map and
  // back every time the stream blips. Once Nav2's own pose has been seen at
  // least once, it must stay the pose source even while stale=true.
  it("does not jump to the dashboard/odom-frame pose just because Nav2's own pose goes stale", async () => {
    let poseCalls = 0;
    const ctx = makeFakeCtx();
    ctx.fillText = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => ctx);
    vi.stubGlobal("fetch", vi.fn((url) => {
      const href = String(url);
      if (href.includes("/api/navigation/pose")) {
        poseCalls += 1;
        // First tick: fresh. From the second tick on: still ok, but stale —
        // same map-frame coordinates, exactly like a real momentary DDS gap.
        return Promise.resolve({
          ok: true,
          json: async () => ({
            frame_id: "map", x: 0.2, y: 0.1, z: 0, qx: 0, qy: 0, qz: 0, qw: 1,
            yaw: 0.1, stale: poseCalls > 1,
          }),
        });
      }
      if (href.includes("/api/sensors/livox/odom")) {
        // A wildly different odom-frame position — if the component ever
        // switches to this, the assertion below catches it immediately.
        return Promise.resolve({
          ok: true,
          json: async () => ({
            pose: { x: 9.9, y: 9.9, z: 0, yaw: 0, valid: true },
            status: { connected: true },
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => navGetResponse(href) });
    }));
    const { unmount } = render(
      <I18nProvider defaultLocale="en">
        <TooltipProvider>
          <Nav2Map2D />
        </TooltipProvider>
      </I18nProvider>,
    );

    // Scoped to drawRobot's own format ("x.xx, y.yy m") — the scale bar also
    // fillText()s a bare "N m" label, which a looser match would pick up.
    const poseText = () => ctx.fillText.mock.calls
      .map((call) => call[0])
      .find((text) => typeof text === "string" && /^-?\d+\.\d{2}, -?\d+\.\d{2} m$/.test(text));

    await waitFor(() => expect(poseText()).toBe("0.20, 0.10 m"));
    // Let several more poll ticks land (pose now reports stale:true each
    // time) — the drawn position must stay pinned to the map-frame pose.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 150 * 5));
    });
    expect(poseText()).toBe("0.20, 0.10 m");
    unmount();
  });

  // Stop-latch controls are shown only while the latch is active.
  it("shows no Clear stop latch button when bridge_state is not stop_latched", async () => {
    const { unmount } = renderMap();
    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });
    expect(screen.queryByTestId("nav2-clear-latch-button")).not.toBeInTheDocument();
    unmount();
  });

  it("Clear stop latch button is enabled and POSTs when bridge_state=stop_latched and fsm_id=500", async () => {
    const { unmount } = renderMap({
      "/api/navigation/state": {
        nav2_mode_active: true, lifecycle_active: true, localization_fresh: true,
        safety_healthy: true,
        control_state: { ready: false, owner: "ai", fsm_id: 500, bridge_state: "stop_latched", fault: "" },
      },
    });
    const btn = await screen.findByTestId("nav2-clear-latch-button");
    expect(btn).not.toBeDisabled();
    fireEvent.click(btn);
    await waitFor(() => {
      expect(fetch.mock.calls.some(([u, opts]) =>
        String(u).includes("/api/navigation/clear_stop_latch") && opts?.method === "POST")).toBe(true);
    });
    unmount();
  });

  it("Clear stop latch button is disabled when bridge_state=stop_latched but fsm_id is not 500", async () => {
    const { unmount } = renderMap({
      "/api/navigation/state": {
        nav2_mode_active: true, lifecycle_active: true, localization_fresh: true,
        safety_healthy: true,
        control_state: { ready: false, owner: "ai", fsm_id: 1, bridge_state: "stop_latched", fault: "" },
      },
    });
    const btn = await screen.findByTestId("nav2-clear-latch-button");
    expect(btn).toBeDisabled();
    fireEvent.click(btn);
    expect(fetch.mock.calls.some(([u]) => String(u).includes("/api/navigation/clear_stop_latch"))).toBe(false);
    unmount();
  });

  it("click-then-drag sets a pending goal and shows the confirm control disabled until canRun() is true", async () => {
    const { container, unmount } = renderMap({
      "/api/navigation/state": {
        nav2_mode_active: false, lifecycle_active: false, localization_fresh: false,
        safety_healthy: true, control_state: null,
      },
    });
    const el = container.querySelector("canvas");
    expect(el).toBeTruthy();

    // Let the first poll tick settle first (see comment in the first test).
    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });

    const pickBtn = screen.getByTestId("nav2-pick-goal-button");
    fireEvent.click(pickBtn);

    fireEvent.mouseDown(el, { clientX: 100, clientY: 100 });
    fireEvent.mouseMove(el, { clientX: 130, clientY: 80 });
    fireEvent.mouseUp(el, { clientX: 130, clientY: 80 });

    // Exact string, NOT /go/i — several toolbar titles ("Pick goal: click
    // the map…") contain the substring "go" too and would false-match a
    // loose regex.
    const goBtn = await screen.findByRole("button", { name: "Go" });
    expect(goBtn).toBeDisabled();

    // Exactly one POST per confirmation (spec §7.2): clicking a disabled
    // button must not fire anything at all.
    fireEvent.click(goBtn);
    expect(fetch.mock.calls.some(([u, opts]) => String(u).includes("/api/navigation/goal") && opts?.method === "POST"))
      .toBe(false);
    unmount();
  });

  // navGetResponse()'s default /api/navigation/state (nav2_mode_active:true,
  // lifecycle_active/localization_fresh/safety_healthy:true, control_state
  // ready+owner "ai"+fsm_id 500+bridge_state "idle"+no fault) already
  // satisfies canRun() from Nav2ControllerPanel.jsx — so renderMap() with no
  // overrides is the ENABLED path. The two tests above only prove the
  // *blocked* path (disabled button, zero POSTs); these prove the path that
  // actually dispatches, per the review finding that "one confirmation sends
  // one goal request" (spec §7.2) is the single most safety-relevant
  // behavior in this task and deserves a test on the dispatching path.
  it("confirming a pending goal on the ENABLED (canRun true) path POSTs exactly once with the expected body", async () => {
    const { container, unmount } = renderMap();
    const el = container.querySelector("canvas");

    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });

    const pickBtn = screen.getByTestId("nav2-pick-goal-button");
    fireEvent.click(pickBtn);
    fireEvent.mouseDown(el, { clientX: 100, clientY: 100 });
    fireEvent.mouseMove(el, { clientX: 130, clientY: 80 });
    fireEvent.mouseUp(el, { clientX: 130, clientY: 80 });

    const goBtn = await screen.findByRole("button", { name: "Go" });
    expect(goBtn).not.toBeDisabled();

    // Isolate the POST count to just this confirmation — earlier assertions
    // (and the initial poll tick) already exercised `fetch` for GETs.
    fetch.mockClear();
    fireEvent.click(goBtn);

    await waitFor(() => {
      const postCalls = fetch.mock.calls.filter(
        ([u, opts]) => String(u).includes("/api/navigation/goal") && opts?.method === "POST");
      expect(postCalls.length).toBe(1);
    });

    const [, postOpts] = fetch.mock.calls.find(
      ([u, opts]) => String(u).includes("/api/navigation/goal") && opts?.method === "POST");
    const body = JSON.parse(postOpts.body);
    expect(body.frame_id).toBe("map");
    expect(typeof body.x).toBe("number");
    expect(typeof body.y).toBe("number");
    expect(typeof body.yaw).toBe("number");

    unmount();
  });

  // nav2_dds.py tags /map, /plan and /pose payloads with "stale": true once
  // their publisher has gone quiet past STALE_S. The component used to discard
  // that flag entirely, so 30-second-old geometry rendered identically to live
  // geometry. These two tests pin "visible when stale, absent when fresh".
  it("shows the stale indicator naming each stale stream", async () => {
    const { unmount } = renderMap({
      "/api/navigation/plan": {
        frame_id: "map",
        poses: [{ x: 0, y: 0, yaw: 0 }, { x: 1, y: 0.5, yaw: 0.2 }],
        stale: true,
      },
      "/api/navigation/pose": {
        frame_id: "map", x: 0.2, y: 0.1, z: 0, qx: 0, qy: 0, qz: 0, qw: 1,
        yaw: 0.1, stale: true,
      },
    });
    const badge = await screen.findByTestId("nav2-stale-indicator");
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveTextContent(/plan/i);
    expect(badge).toHaveTextContent(/pose/i);
    // costmap fixture is fresh — it must NOT be listed.
    expect(badge).not.toHaveTextContent(/costmap/i);
    unmount();
  });

  it("hides the stale indicator when every stream reports stale:false", async () => {
    const { unmount } = renderMap(); // default fixture: all stale:false
    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });
    expect(screen.queryByTestId("nav2-stale-indicator")).not.toBeInTheDocument();
    unmount();
  });

  it("rapid double-click on the ENABLED confirm control still fires exactly one POST (sendingRef guard, not just the disabled attribute)", async () => {
    const { container, unmount } = renderMap();
    const el = container.querySelector("canvas");

    await waitFor(() => {
      expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    });

    const pickBtn = screen.getByTestId("nav2-pick-goal-button");
    fireEvent.click(pickBtn);
    fireEvent.mouseDown(el, { clientX: 100, clientY: 100 });
    fireEvent.mouseMove(el, { clientX: 130, clientY: 80 });
    fireEvent.mouseUp(el, { clientX: 130, clientY: 80 });

    const goBtn = await screen.findByRole("button", { name: "Go" });
    expect(goBtn).not.toBeDisabled();

    fetch.mockClear();
    // Each individual `fireEvent.click(...)` call is its own act()-wrapped
    // dispatch, which flushes the `sending` state update (and rebinds
    // onClick to a fresh closure, and updates the DOM `disabled` attribute)
    // before returning — so two SEPARATE fireEvent.click calls, even with
    // no code in between, can never actually race: by the second call
    // React has already committed `sending: true`, which alone would be
    // enough to block it. That's a real click-vs-click case (safe), but it
    // doesn't tell us whether confirmGoal's OWN guard is what's doing the
    // blocking, or the disabled attribute is quietly carrying the whole
    // test for reasons unrelated to sendingRef.
    //
    // To prove the sendingRef guard itself is load-bearing, dispatch BOTH
    // raw click events inside a single act() batch — this is the actual
    // race sendingRef exists to cover: two handler invocations landing
    // before React has a chance to flush anything between them, so a
    // React-`sending`-*state*-only guard (stale in both closures, since
    // setState doesn't update synchronously) would let both through, while
    // the synchronous `sendingRef.current` mutation (a plain JS write, not
    // routed through React's scheduler) correctly blocks the second one.
    act(() => {
      goBtn.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      goBtn.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });

    await waitFor(() => {
      const postCalls = fetch.mock.calls.filter(
        ([u, opts]) => String(u).includes("/api/navigation/goal") && opts?.method === "POST");
      expect(postCalls.length).toBe(1);
    });

    unmount();
  });

  it("does not render a map-to-odom off switch; map publication stays managed by the backend", async () => {
    const { unmount } = renderMap();
    await waitFor(() => expect(screen.queryByTestId("nav2-publish-tf-button")).not.toBeInTheDocument());
    unmount();
  });

  it("shows the localization recovery banner only when the adapter is stuck and Nav2 is active", async () => {
    const stuckState = {
      ...navGetResponse("/api/navigation/state"),
      localization: { adapter_stuck: true, map_to_odom_ok: false, stale: false },
    };
    const { unmount } = renderMap({ "/api/navigation/state": stuckState });
    await waitFor(() => {
      expect(screen.getByTestId("nav2-loc-recovery-banner")).toBeInTheDocument();
    });
    unmount();
  });

  it("does not show the recovery banner when the adapter is healthy", async () => {
    const healthyState = {
      ...navGetResponse("/api/navigation/state"),
      localization: { adapter_stuck: false, map_to_odom_ok: true, stale: false },
    };
    const { unmount } = renderMap({ "/api/navigation/state": healthyState });
    await waitFor(() => {
      expect(screen.queryByTestId("nav2-loc-recovery-banner")).not.toBeInTheDocument();
    });
    unmount();
  });

  it("confirms then POSTs the localization restart", async () => {
    const stuckState = {
      ...navGetResponse("/api/navigation/state"),
      localization: { adapter_stuck: true, map_to_odom_ok: false, stale: false },
    };
    const fetchFn = mockFetch({
      "/api/navigation/state": stuckState,
      "/api/navigation/restart_localization": { ok: true, localization: { adapter_stuck: false } },
    });
    vi.stubGlobal("fetch", fetchFn);
    const { unmount } = render(
      <I18nProvider defaultLocale="en">
        <TooltipProvider>
          <Nav2Map2D />
        </TooltipProvider>
      </I18nProvider>,
    );
    await waitFor(() => {
      expect(screen.getByTestId("nav2-loc-recovery-banner")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /restart localization/i }));
    const go = await screen.findByTestId("nav2-loc-recovery-go");
    fireEvent.click(go);
    await waitFor(() => {
      const posts = fetchFn.mock.calls.filter(
        ([u, opts]) => String(u).includes("/api/navigation/restart_localization") && opts?.method === "POST");
      expect(posts.length).toBe(1);
    });
    unmount();
  });
});
