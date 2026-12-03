import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/core/i18n";
import { TooltipProvider } from "@/components/ui/tooltip";
import { stateService } from "@/core/state/stateService";
import ScriptPanel from "./ScriptPanel";

function dataTransfer() {
  const values = new Map();
  return {
    types: [],
    effectAllowed: "none",
    dropEffect: "none",
    setData(type, value) {
      values.set(type, value);
      if (!this.types.includes(type)) this.types.push(type);
    },
    getData(type) { return values.get(type) || ""; },
  };
}

function renderPanel(runner, locale = "en") {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({}) })));
  vi.spyOn(stateService, "init").mockResolvedValue({ locale });
  return render(
    <I18nProvider defaultLocale={locale}>
      <TooltipProvider>
        <ScriptPanel runner={runner} />
      </TooltipProvider>
    </I18nProvider>,
  );
}

describe("ScriptPanel drag and drop", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it.each([["Vacuum System ON", "vacuumSystemOn"], ["Vacuum System OFF", "vacuumSystemOff"]])(
    "drags %s from the existing palette", (label, type) => {
      const addBlock = vi.fn();
      renderPanel({ blocks: [], addBlock, moveNode: vi.fn(), toggleRun: vi.fn(), clearScript: vi.fn() });
      expect(screen.getByText("VACUUM HAND")).toBeInTheDocument();
      const transfer = dataTransfer();
      fireEvent.dragStart(screen.getByRole("button", { name: label }), { dataTransfer: transfer });
      fireEvent.drop(screen.getByTestId("script-canvas"), { dataTransfer: transfer });
      expect(addBlock).toHaveBeenCalledWith(type, { parentId: null, branch: null }, 0);
    },
  );

  it("accepts a palette block anywhere on the main canvas", () => {
    const addBlock = vi.fn();
    renderPanel({
      blocks: [], activeNodeId: null, pickForNodeId: null, running: false,
      runMsg: null, addBlock, moveNode: vi.fn(), toggleRun: vi.fn(),
      clearScript: vi.fn(),
    });
    const transfer = dataTransfer();
    fireEvent.dragStart(screen.getByRole("button", { name: "Wait" }), { dataTransfer: transfer });
    fireEvent.dragOver(screen.getByTestId("script-canvas"), { dataTransfer: transfer });
    fireEvent.drop(screen.getByTestId("script-canvas"), { dataTransfer: transfer });
    expect(addBlock).toHaveBeenCalledWith("wait", { parentId: null, branch: null }, 0);
  });

  it("shows the complete runtime response in a wrapping status region", () => {
    const message = "DETAIL [IDLE] Backend response with a very long value: https://robot.local/api/script/status/without-any-break-points";
    renderPanel({
      blocks: [], activeNodeId: null, pickForNodeId: null, running: false,
      runMsg: message, addBlock: vi.fn(), moveNode: vi.fn(), toggleRun: vi.fn(),
      clearScript: vi.fn(),
    });

    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(message);
    expect(status.querySelector("p")).toHaveClass("whitespace-pre-wrap");
    expect(status.querySelector("p")).not.toHaveClass("truncate");
    expect(screen.getByText("DETAIL")).toHaveClass("text-cyan-300");
    expect(screen.getByText("[IDLE]")).toHaveClass("text-emerald-200");
  });

  it("translates runtime response labels to the selected language", async () => {
    renderPanel({
      blocks: [], activeNodeId: null, pickForNodeId: null, running: false,
      runMsg: "DETAIL [IDLE] [RUNNING] [ACTIVE] [ERROR] [FAILED] [STOPPED]",
      addBlock: vi.fn(), moveNode: vi.fn(), toggleRun: vi.fn(), clearScript: vi.fn(),
    }, "vi");

    await waitFor(() => {
      const status = screen.getByRole("status");
      expect(status).toHaveTextContent("CHI TIẾT [CHỜ] [ĐANG CHẠY] [HOẠT ĐỘNG] [LỖI] [THẤT BẠI] [ĐÃ DỪNG]");
      expect(status).not.toHaveTextContent("DETAIL");
      expect(status).not.toHaveTextContent("FAILED");
    });
  });
});
