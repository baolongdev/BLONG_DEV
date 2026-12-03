import { useCallback, useEffect, useRef, useState } from "react";
import { jointPosition } from "@/features/pose/scene/lib/jointFrames";

/**
 * usePoseTrail
 *
 * Maintains a rolling history of pose snapshots to render motion trails
 * in the 3D viewer.
 */
export const POSE_TRAIL_MS_DEFAULT = 5000;
const SAMPLE_MS = 200;

function cloneJoints(joints) {
  const out = {};
  for (const [name, frame] of Object.entries(joints)) {
    const pos = jointPosition(frame);
    if (pos) out[name] = [...pos];
  }
  return out;
}

function pruneTrail(trail, now, durationMs) {
  return trail.filter((snap) => now - snap.ts <= durationMs);
}

/** Fast numeric hash of joint positions to detect changes without full serialization. */
function hashJoints(joints) {
  let h = 0;
  for (const name of Object.keys(joints).sort()) {
    const pos = jointPosition(joints[name]);
    if (pos) {
      for (let i = 0; i < 3; i++) {
        h = ((h << 5) - h + ((pos[i] * 10000) | 0)) | 0;
      }
    }
  }
  return h;
}

function appendSnapshot(prev, joints, now, durationMs, maxSnapshots) {
  const next = pruneTrail(
    [...prev, { ts: now, joints: cloneJoints(joints) }],
    now,
    durationMs,
  );
  return next.length > maxSnapshots ? next.slice(-maxSnapshots) : next;
}

export default function usePoseTrail(joints, durationMs = POSE_TRAIL_MS_DEFAULT) {
  const [trail, setTrail] = useState([]);
  const [clock, setClock] = useState(() => Date.now());
  const lastSampleRef = useRef(0);
  const lastHashRef = useRef(0);
  const latestJointsRef = useRef(null);
  const maxSnapshots = Math.max(12, Math.ceil(durationMs / SAMPLE_MS));

  const trySample = useCallback((source, now) => {
    if (!source || Object.keys(source).length === 0) return false;
    if (now - lastSampleRef.current < SAMPLE_MS) return false;

    const hash = hashJoints(source);
    if (hash === lastHashRef.current) return false;

    lastHashRef.current = hash;
    lastSampleRef.current = now;
    setTrail((prev) => appendSnapshot(prev, source, now, durationMs, maxSnapshots));
    return true;
  }, [durationMs, maxSnapshots]);

  useEffect(() => {
    if (!joints || Object.keys(joints).length === 0) return;
    latestJointsRef.current = joints;
    trySample(joints, Date.now());
  }, [joints, trySample]);

  useEffect(() => {
    const tick = setInterval(() => {
      const now = Date.now();
      setClock(now);
      trySample(latestJointsRef.current, now);
      setTrail((prev) => {
        const next = pruneTrail(prev, now, durationMs);
        return next.length === prev.length ? prev : next;
      });
    }, 200);
    return () => clearInterval(tick);
  }, [durationMs, trySample]);

  return { trail, clock };
}
