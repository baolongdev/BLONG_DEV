// Smoke-render the loading, error, inactive, ready and blocked states.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "@/core/i18n";
import Nav2ControllerPanel from "./Nav2ControllerPanel";

function mockFetch(navState) {
  return vi.fn((url) => {
    const href = String(url);
    if (href.includes("/api/navigation/state")) {
      if (navState === "reject") return Promise.reject(new Error("network down"));
      return Promise.resolve({ ok: true, json: async () => navState });
    }
    // I18nProvider also initializes global state through /api/state.
    return Promise.resolve({ ok: true, json: async () => ({}) });
  });
}

function renderPanel(navState) {
  vi.stubGlobal("fetch", mockFetch(navState));
  return render(
    <I18nProvider defaultLocale="en">
      <Nav2ControllerPanel />
    </I18nProvider>,
  );
}

function readyState(overrides = {}) {
  return {
    nav2_mode_active: true,
    lifecycle_active: true,
    localization_fresh: true,
    safety_healthy: true,
    control_state: {
      ready: true, armed: true, fsm_id: 500, owner: "ai",
      bridge_state: "idle", command_age_s: 0.4, last_rpc_code: 0, fault: "",
    },
    streams: {},
    ...overrides,
  };
}

describe("Nav2ControllerPanel", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the error state without throwing when the backend is unreachable", async () => {
    renderPanel("reject");
    await waitFor(() => {
      expect(screen.getByText(/network down/i)).toBeInTheDocument();
    });
    // Chưa có state -> không có nút nào để bấm nhầm.
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows ✓ Ready on the single button when armed with every gate passing", async () => {
    renderPanel(readyState());
    const btn = await screen.findByRole("button", { name: /ready/i });
    expect(btn).toHaveTextContent("Ready");
    expect(btn).toBeEnabled(); // bấm lúc này = Disarm
    // Không còn cặp nút Arm/Disarm rời như UI cũ.
    expect(screen.queryByRole("button", { name: "Turn on navigation" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Disarm" })).toBeNull();
  });

  it("keeps the safe Nav2 disarm action available when a gate fails", async () => {
    renderPanel(readyState({ control_state: { ...readyState().control_state, ready: false } }));
    const button = await screen.findByRole("button", { name: /not ready/i });
    expect(button).toBeEnabled();
  });

  it("shows Arm when nav2 mode is off, even with control_state null", async () => {
    renderPanel({
      nav2_mode_active: false,
      lifecycle_active: false,
      localization_fresh: false,
      safety_healthy: true,
      control_state: null,
      streams: {},
    });
    const btn = await screen.findByRole("button", { name: "Turn on navigation" });
    expect(btn).toBeEnabled();
  });
});
