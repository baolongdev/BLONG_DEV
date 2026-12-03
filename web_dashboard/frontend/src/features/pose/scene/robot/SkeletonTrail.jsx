/**
 * SkeletonTrail
 * Motion trail renderer.
 */
import { Line } from "@react-three/drei";
import { memo, useMemo } from "react";
import * as THREE from "three";
import { POSE_TRAIL_MS_DEFAULT } from "../../hooks/usePoseTrail";
function TrailBoneBase({ start, end, color, opacity }) {
  const points = useMemo(() => {
    const a = new THREE.Vector3(...start);
    const b = new THREE.Vector3(...end);
    return [a.toArray(), b.toArray()];
  }, [start, end]);

  if (opacity < 0.02) return null;

  return (
    <Line
      points={points}
      color={color}
      lineWidth={2}
      transparent
      opacity={opacity}
      depthTest={false}
      depthWrite={false}
      renderOrder={20}
    />
  );
}

const TrailBone = memo(TrailBoneBase);

function SkeletonTrailBase({
  snapshots,
  now,
  bones,
  colorForBone,
  colorForJoint,
  fallbackColor = "#94a3b8",
  durationMs = POSE_TRAIL_MS_DEFAULT,
  peakOpacity = 0.2,
}) {
  if (!snapshots.length) return null;

  return (
    <group>
      {snapshots.map((snap) => {
        const age = now - snap.ts;
        if (age >= durationMs) return null;
        const fade = 1 - age / durationMs;
        const opacity = fade * fade * peakOpacity;

        return (
          <group key={snap.ts}>
            {bones.map(([a, b], i) => {
              const start = snap.joints[a];
              const end = snap.joints[b];
              if (!start || !end) return null;
              const color = colorForBone?.(a, b) ?? colorForJoint?.(b) ?? fallbackColor;
              return (
                <TrailBone
                  key={`${snap.ts}-${i}`}
                  start={start}
                  end={end}
                  color={color}
                  opacity={opacity}
                />
              );
            })}
          </group>
        );
      })}
    </group>
  );
}

const SkeletonTrail = memo(SkeletonTrailBase);
export default SkeletonTrail;