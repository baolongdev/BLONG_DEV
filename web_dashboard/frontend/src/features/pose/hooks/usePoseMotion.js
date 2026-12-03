import { useEffect, useRef, useState } from "react";
import { jointPosition } from "@/features/pose/scene/lib/jointFrames";

/**
 * usePoseMotion
 *
 * PURPOSE:
 *   Estimates linear velocity of the torso and angular velocity from IMU
 *   to drive motion arrows in the 3D Pose viewer.
 *
 * INPUTS:
 *   sceneJoints - Positions coming from G1Model.onPose or FK
 *   rpy         - Current IMU orientation
 *
 * OUTPUT:
 *   { linear, angular, linearSpeed, angularSpeed }
 *
 * TECHNIQUE:
 *   - Delta over time for velocity
 *   - EMA smoothing to reduce noise
 */

const MIN_DT = 0.08;
const EMA = 0.28;

function len3(v) {
  return Math.hypot(v[0], v[1], v[2]);
}

function emaVec(prev, next, alpha) {
  if (!prev) return [...next];
  return prev.map((p, i) => p + alpha * (next[i] - p));
}

export default function usePoseMotion(sceneJoints, rpy) {
  const prevRef = useRef(null);
  const smoothRef = useRef({ linear: [0, 0, 0], angular: [0, 0, 0] });
  const [motion, setMotion] = useState({
    linear: [0, 0, 0],
    angular: [0, 0, 0],
    linearSpeed: 0,
    angularSpeed: 0,
  });

  useEffect(() => {
    const torso = jointPosition(sceneJoints?.torso);
    const now = Date.now();
    const r = Array.isArray(rpy) && rpy.length >= 3 ? rpy : [0, 0, 0];

    if (!torso || torso.length < 3 || !Array.isArray(torso) || torso.some(v => typeof v !== 'number' || !isFinite(v))) return;

    const prev = prevRef.current;
    if (!prev) {
      prevRef.current = { ts: now, torso: [...torso], rpy: [...r] };
      return;
    }

    const dt = (now - prev.ts) / 1000;
    if (dt < MIN_DT) return;

    const linear = torso.map((v, i) => {
      const pv = prev.torso[i];
      const dv = (typeof v === 'number' && typeof pv === 'number') ? (v - pv) / dt : 0;
      return isFinite(dv) ? dv : 0;
    });
    const angular = r.map((v, i) => {
      const pv = prev.rpy[i];
      const dv = (typeof v === 'number' && typeof pv === 'number') ? (v - pv) / dt : 0;
      return isFinite(dv) ? dv : 0;
    });

    const smooth = smoothRef.current;
    smooth.linear = emaVec(smooth.linear, linear, EMA);
    smooth.angular = emaVec(smooth.angular, angular, EMA);

    prevRef.current = { ts: now, torso: [...torso], rpy: [...r] };
    setMotion({
      linear: [...smooth.linear],
      angular: [...smooth.angular],
      linearSpeed: len3(smooth.linear),
      angularSpeed: len3(smooth.angular),
    });
  }, [sceneJoints, rpy]);

  return motion;
}