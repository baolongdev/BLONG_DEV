/**
 * DirectionArrow
 * 3D arrow for motion visualization.
 */
import { useMemo } from "react";
import * as THREE from "three";

const UP = new THREE.Vector3(0, 0, 1);

/**
 * Simple arrow aligned to `direction`, anchored at `origin`.
 * `direction` may be any non-zero vector (magnitude sets length when scaleByMagnitude).
 */
export default function DirectionArrow({
  origin = [0, 0, 0],
  direction,
  length = 0.22,
  color = "#4ac8ff",
  opacity = 0.88,
  minLength = 0.04,
}) {
  const { quat, shaft, head, visible } = useMemo(() => {
    // Sanitize origin
    const ox = Array.isArray(origin) ? origin[0] : 0;
    const oy = Array.isArray(origin) ? origin[1] : 0;
    const oz = Array.isArray(origin) ? origin[2] : 0;
    const originOk = [ox, oy, oz].every((v) => typeof v === "number" && isFinite(v));

    // Sanitize direction (coerce bad values)
    const dirArr = Array.isArray(direction) ? direction : [0, 0, 0];
    const dx = typeof dirArr[0] === "number" && isFinite(dirArr[0]) ? dirArr[0] : 0;
    const dy = typeof dirArr[1] === "number" && isFinite(dirArr[1]) ? dirArr[1] : 0;
    const dz = typeof dirArr[2] === "number" && isFinite(dirArr[2]) ? dirArr[2] : 0;

    const dir = new THREE.Vector3(dx, dy, dz);
    const mag = dir.length();

    // Coerce length: handle spring values (SpringValue objects) or bad numbers
    let len = length;
    if (len && typeof len === "object" && typeof len.get === "function") {
      try { len = len.get(); } catch { len = 0; }
    }
    if (typeof len !== "number" || !isFinite(len)) len = 0;

    if (mag < 1e-5 || !originOk || len <= 0) {
      return { quat: new THREE.Quaternion(), shaft: 0, head: 0, visible: false };
    }

    dir.divideScalar(mag);
    const total = Math.max(minLength || 0.01, Math.min(len, mag * 0.12 + 0.06));
    if (!isFinite(total) || total < 1e-5) {
      return { quat: new THREE.Quaternion(), shaft: 0, head: 0, visible: false };
    }

    const q = new THREE.Quaternion().setFromUnitVectors(UP, dir);
    return {
      quat: q,
      shaft: total * 0.68,
      head: total * 0.32,
      visible: true,
    };
  }, [origin, direction, length, minLength]);

  if (!visible) return null;

  // Extra safety for mesh positions (never pass NaN to three)
  const s = isFinite(shaft) ? shaft : 0;
  const h = isFinite(head) ? head : 0;

  return (
    <group position={origin} quaternion={quat}>
      <mesh position={[0, s * 0.5, 0]}>
        <cylinderGeometry args={[0.006, 0.006, Math.max(1e-4, s), 8]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={0.35}
          transparent
          opacity={opacity}
          depthWrite={false}
        />
      </mesh>
      <mesh position={[0, s + h * 0.42, 0]}>
        <coneGeometry args={[0.014, Math.max(1e-4, h), 8]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={0.45}
          transparent
          opacity={opacity}
          depthWrite={false}
        />
      </mesh>
    </group>
  );
}