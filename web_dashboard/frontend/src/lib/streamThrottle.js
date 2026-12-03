/**
 * createStreamThrottle
 *
 * Limits how often live SSE frames reach React state while always keeping
 * the latest sample (trailing-edge coalesce).
 *
 * Same sensor `ts` is NOT dropped when `fsm_id` (or arm mode) changes —
 * backend may push FSM-only updates after F5 / loco transitions.
 */
export function createStreamThrottle(apply, intervalMs = 16) {
  let pending = null;
  let timer = null;
  let lastAppliedTs = null;
  let lastAppliedFsm = undefined;
  let lastAppliedArmMode = undefined;
  let lastFlushAt = 0;

  const sameAsLast = (frame) =>
    frame &&
    frame.ts === lastAppliedTs &&
    frame.fsm_id === lastAppliedFsm &&
    (frame.arm?.mode ?? null) === (lastAppliedArmMode ?? null);

  const flush = (frame) => {
    if (!frame || sameAsLast(frame)) return;
    lastAppliedTs = frame.ts;
    lastAppliedFsm = frame.fsm_id;
    lastAppliedArmMode = frame.arm?.mode ?? null;
    lastFlushAt = performance.now();
    apply(frame);
  };

  return (frame) => {
    if (!frame || (sameAsLast(frame) && !pending)) return;

    const now = performance.now();
    if (now - lastFlushAt >= intervalMs) {
      pending = null;
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      flush(frame);
      return;
    }

    pending = frame;
    if (!timer) {
      timer = setTimeout(() => {
        timer = null;
        if (pending) flush(pending);
        pending = null;
      }, Math.max(0, intervalMs - (now - lastFlushAt)));
    }
  };
}
