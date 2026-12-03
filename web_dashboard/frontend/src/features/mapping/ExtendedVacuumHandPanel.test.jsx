import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "@/lib/apiClient";
import ExtendedVacuumHandPanel from "./ExtendedVacuumHandPanel";

vi.mock("@/lib/apiClient", () => ({ apiRequest: vi.fn() }));
vi.mock("@/core/i18n", () => ({ useI18n: () => ({ t: (key) => key.split(".").at(-1) }) }));

const confirmed = (system) => ({ ok: true, connected: true, system });
const flush = async () => { await act(async () => {}); };

beforeEach(() => { vi.useFakeTimers(); apiRequest.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

describe("Extended Vacuum Hand", () => {
  it("only reads on mount, confirms commands before changing state, and reflects external changes", async () => {
    apiRequest.mockResolvedValueOnce(confirmed("OFF"));
    const view = render(<ExtendedVacuumHandPanel />);
    await flush();
    expect(apiRequest).toHaveBeenCalledTimes(1);
    expect(apiRequest.mock.calls[0][0]).toBe("/api/extended-vacuum-hand/status");
    expect(screen.getByText("OFF")).toBeInTheDocument();
    let resolveCommand;
    apiRequest.mockImplementationOnce(() => new Promise((resolve) => { resolveCommand = resolve; }));
    fireEvent.click(screen.getByRole("switch"));
    expect(screen.getByRole("switch")).toBeDisabled();
    expect(screen.getByText("OFF")).toBeInTheDocument();
    expect(JSON.parse(apiRequest.mock.calls[1][1].body)).toEqual({ enabled: true });
    await act(async () => { resolveCommand(confirmed("ON")); });
    expect(screen.getByText("ON")).toBeInTheDocument();
    apiRequest.mockResolvedValueOnce(confirmed("OFF"));
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.getByText("OFF")).toBeInTheDocument();
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("shows Unknown offline and recovers using status requests only", async () => {
    apiRequest.mockRejectedValueOnce(new Error("Tasmota unreachable"));
    render(<ExtendedVacuumHandPanel />);
    await flush();
    expect(screen.getByText("unknown")).toBeInTheDocument();
    expect(screen.getByRole("switch")).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("Tasmota unreachable");
    apiRequest.mockResolvedValueOnce(confirmed("ON"));
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.getByRole("switch")).toBeChecked();
    expect(apiRequest.mock.calls.every(([path]) => path.endsWith("/status"))).toBe(true);
  });

  it("reports a failed command without assuming OFF and refreshes confirmed state", async () => {
    apiRequest.mockResolvedValueOnce(confirmed("ON"));
    render(<ExtendedVacuumHandPanel />);
    await flush();
    apiRequest.mockRejectedValueOnce(new Error("Tasmota request timed out"));
    fireEvent.click(screen.getByRole("switch"));
    await flush();
    expect(screen.getByRole("status")).toHaveTextContent("error");
    expect(screen.getByText("unknown")).toBeInTheDocument();
    expect(screen.getByRole("switch")).toBeDisabled();
    apiRequest.mockResolvedValueOnce(confirmed("ON"));
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.getByText("ON")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

it("shows response validation failures as Error", async () => {
  apiRequest.mockRejectedValueOnce({ payload: {
    connected: false, system: "UNKNOWN", error: "Invalid Tasmota JSON response", error_code: "vacuum_invalid_response",
  } });
  render(<ExtendedVacuumHandPanel />);
  await flush();
  expect(screen.getByRole("status")).toHaveTextContent("error");
  expect(screen.getByRole("switch")).toBeDisabled();
});

it("keeps ON steady during polling and queues a click behind a pending read", async () => {
  apiRequest.mockResolvedValueOnce(confirmed("ON"));
  render(<ExtendedVacuumHandPanel />);
  await flush();
  let resolveRead;
  let resolveCommand;
  apiRequest.mockImplementationOnce(() => new Promise((resolve) => { resolveRead = resolve; }));
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  expect(screen.getByRole("switch")).toBeEnabled();
  expect(screen.getByRole("switch")).toBeChecked();
  expect(screen.getByText("ON")).toBeInTheDocument();
  apiRequest.mockImplementationOnce(() => new Promise((resolve) => { resolveCommand = resolve; }));
  fireEvent.click(screen.getByRole("switch"));
  expect(screen.getByRole("switch")).toBeDisabled();
  expect(apiRequest).toHaveBeenCalledTimes(2);
  await act(async () => { resolveRead(confirmed("ON")); });
  expect(apiRequest).toHaveBeenCalledTimes(3);
  expect(JSON.parse(apiRequest.mock.calls[2][1].body)).toEqual({ enabled: false });
  expect(screen.getByRole("switch")).toBeDisabled();
  expect(screen.getByText("ON")).toBeInTheDocument();
  await act(async () => { resolveCommand(confirmed("OFF")); });
  expect(screen.getByRole("switch")).toBeEnabled();
  expect(screen.getByText("OFF")).toBeInTheDocument();
});
