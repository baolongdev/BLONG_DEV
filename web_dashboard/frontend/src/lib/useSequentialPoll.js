import { useEffect, useRef } from "react";

/**
 * Runs one visualization request at a time. The next request is scheduled
 * only after the previous one settles, with cancellation and light backoff.
 * This is for display data only; never use it for robot safety/control loops.
 */
export function useSequentialPoll(task, intervalMs, { timeoutMs = 5000, enabled = true } = {}) {
  const taskRef = useRef(task);
  useEffect(() => { taskRef.current = task; }, [task]);

  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    let timer = null;
    let controller = null;
    let failures = 0;

    const schedule = (delay) => {
      if (alive) timer = setTimeout(run, delay);
    };
    const run = async () => {
      if (!alive) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        schedule(Math.max(intervalMs * 4, 1000));
        return;
      }
      controller = new AbortController();
      const timeout = setTimeout(() => controller?.abort(), timeoutMs);
      try {
        await taskRef.current(controller.signal);
        failures = 0;
      } catch {
        failures = Math.min(failures + 1, 4);
      } finally {
        clearTimeout(timeout);
        controller = null;
        schedule(Math.min(intervalMs * (2 ** failures), 10000));
      }
    };

    run();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      controller?.abort();
    };
  }, [enabled, intervalMs, timeoutMs]);
}
