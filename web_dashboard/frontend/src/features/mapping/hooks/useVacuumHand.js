"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiRequest } from "@/lib/apiClient";

const INITIAL = { connected: false, system: "UNKNOWN", status: "connecting", pending: true, error: null };

export default function useVacuumHand() {
  const [state, setState] = useState(INITIAL);
  const inFlight = useRef(null);
  const commandPending = useRef(false);
  const mounted = useRef(false);
  const request = useCallback(async (enabled) => {
    const command = typeof enabled === "boolean";
    if (command) {
      if (commandPending.current) return;
      commandPending.current = true;
      if (mounted.current) setState((value) => ({ ...value, pending: true }));
      // A click during a background read waits for it instead of being lost.
      if (inFlight.current) await inFlight.current;
    } else if (inFlight.current || commandPending.current) return;

    const operation = (async () => {
      try {
        const result = await apiRequest(`/api/extended-vacuum-hand/${command ? "system" : "status"}`, {
          ...(command ? {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          } : { cache: "no-store" }),
          timeoutMs: 15000,
        });
        if (!result?.connected || !["ON", "OFF"].includes(result.system)
            || (command && result.system !== (enabled ? "ON" : "OFF"))) {
          const error = new Error("Invalid vacuum hand confirmation");
          error.payload = { error_code: "vacuum_invalid_response" };
          throw error;
        }
        if (mounted.current) setState({ ...result, status: "connected", pending: command ? false : commandPending.current, error: null });
      } catch (error) {
        const result = error.payload;
        if (mounted.current) setState({
          connected: result?.connected === true,
          system: ["ON", "OFF"].includes(result?.system) ? result.system : "UNKNOWN",
          status: command || ["vacuum_invalid_response", "vacuum_state_mismatch"].includes(result?.error_code) ? "error" : "disconnected",
          pending: command ? false : commandPending.current,
          error: result?.error || error.message || "Vacuum hand communication failed",
        });
      } finally {
        if (command) commandPending.current = false;
      }
    })();
    inFlight.current = operation;
    await operation;
    if (inFlight.current === operation) inFlight.current = null;
  }, []);

  useEffect(() => {
    mounted.current = true;
    let cancelled = false;
    let timer;
    const poll = async () => {
      await request();
      if (!cancelled) timer = setTimeout(poll, 2000);
    };
    poll();
    return () => { mounted.current = false; cancelled = true; clearTimeout(timer); };
  }, [request]);

  return { ...state, setSystem: request };
}
