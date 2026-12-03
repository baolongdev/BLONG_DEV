/**
 * PoseMotionIndicators
 *
 * Visual arrows + numerical display of motion speeds (linear distance rate + angular rate).
 * The number next to the blue arrow shows the current linear speed (khoảng cách / tốc độ tịnh tiến).
 */
import { useMemo } from "react";
import { Html } from "@react-three/drei";
import DirectionArrow from "./DirectionArrow";

const MIN_LINEAR = 0.025;
const MIN_ANGULAR = 0.06;
const MAX_MOVE_LEN = 0.34;
const MAX_SPIN_LEN = 0.26;

/** Native URDF axes: +X forward, +Y left, +Z up. */
const ROT_AXES = [
  { key: "roll", axis: [1, 0, 0], color: "#f87171", label: "R" },
  { key: "pitch", axis: [0, 1, 0], color: "#4ade80", label: "P" },
  { key: "yaw", axis: [0, 0, 1], color: "#fbbf24", label: "Y" },
];

function scaleLinear(speed) {
  return Math.min(MAX_MOVE_LEN, 0.08 + speed * 0.55);
}

function scaleAngular(rate) {
  return Math.min(MAX_SPIN_LEN, 0.06 + Math.abs(rate) * 0.22);
}

export default function PoseMotionIndicators({ anchor, linear, angular, linearSpeed, angularSpeed }) {
  const moveDir = useMemo(() => {
    if (!linear || linearSpeed < MIN_LINEAR) return null;
    // Ensure finite values
    if (linear.some((v) => typeof v !== "number" || !isFinite(v))) return null;
    return linear;
  }, [linear, linearSpeed]);

  const spinArrows = useMemo(() => {
    return ROT_AXES.map(({ key, axis, color }, i) => {
      const rate = Array.isArray(angular) ? (angular[i] ?? 0) : 0;
      if (Math.abs(rate) < MIN_ANGULAR || !isFinite(rate)) return null;
      const dir = axis.map((v) => v * Math.sign(rate));
      return {
        key,
        color,
        direction: dir,
        length: scaleAngular(rate),
        offset: [axis[0] * 0.1, axis[1] * 0.1, axis[2] * 0.1 + 0.06],
      };
    }).filter(Boolean);
  }, [angular]);

  // Position for the linear speed label (slightly offset from arrow)
  const linearLabelPos = useMemo(() => {
    if (!moveDir || linearSpeed < MIN_LINEAR) return null;
    const mag = Math.hypot(moveDir[0], moveDir[1], moveDir[2]);
    if (!isFinite(mag) || mag < 1e-5) return null;
    const nx = moveDir[0] / mag;
    const ny = moveDir[1] / mag;
    const nz = moveDir[2] / mag;
    if (![nx, ny, nz].every(isFinite)) return null;
    // place label near tip + a bit above (+Z)
    return [
      anchor[0] + nx * 0.22,
      anchor[1] + ny * 0.22,
      anchor[2] + nz * 0.22 + 0.12,
    ];
  }, [anchor, moveDir, linearSpeed]);

  // Compute arrow lengths as plain numbers (spring values were being passed raw causing NaN geometry)
  const linArrowLen = isFinite(linearSpeed) ? scaleLinear(linearSpeed) : 0.08;
  const angArrowLen = isFinite(angularSpeed) ? scaleAngular(angularSpeed) : 0.06;

  if (!anchor || !Array.isArray(anchor) || anchor.some((v) => typeof v !== "number" || !isFinite(v))) return null;

  return (
    <group>
      {moveDir && (
        <>
          <DirectionArrow
            origin={anchor}
            direction={moveDir}
            length={linArrowLen}
            color="#38bdf8"
            opacity={0.9}
          />
          {linearLabelPos && (
            <Html
              position={linearLabelPos}
              style={{ pointerEvents: "none" }}
            >
              <div className="rounded bg-black/70 px-1.5 py-px text-xs font-mono text-white shadow">
                {linearSpeed.toFixed(2)}
              </div>
            </Html>
          )}
        </>
      )}

      {angularSpeed >= MIN_ANGULAR &&
        spinArrows.map((spin) => (
          <DirectionArrow
            key={spin.key}
            origin={[
              anchor[0] + spin.offset[0],
              anchor[1] + spin.offset[1],
              anchor[2] + spin.offset[2],
            ]}
            direction={spin.direction}
            length={Math.max(0.05, spin.length || angArrowLen)}
            color={spin.color}
            opacity={0.82}
            minLength={0.05}
          />
        ))}
    </group>
  );
}