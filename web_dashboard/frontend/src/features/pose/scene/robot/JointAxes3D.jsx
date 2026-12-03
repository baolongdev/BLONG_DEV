/**
 * JointAxes3D
 *
 * Per-joint local coordinate frames from URDF (live pose).
 * Convention: X hồng · Y ngọc · Z xanh dương (tông đậm).
 */
"use client";

import { Line } from "@react-three/drei";
import { useMemo } from "react";
import { JOINT_AXIS_COLORS } from "../lib/sceneConstants";
import { hasJointOrientation, jointPosition, jointQuaternion } from "../lib/jointFrames";

const AXIS_OPACITY = 0.92;
const ORIGIN_RADIUS = 0.0022;

function AxisTriad({ scale }) {
  const lineProps = {
    lineWidth: 2,
    transparent: true,
    opacity: AXIS_OPACITY,
    depthTest: true,
    depthWrite: false,
    renderOrder: 8,
  };

  return (
    <group>
      <mesh renderOrder={7}>
        <sphereGeometry args={[ORIGIN_RADIUS, 8, 8]} />
        <meshBasicMaterial
          color={JOINT_AXIS_COLORS.origin}
          transparent
          opacity={0.75}
          depthTest={true}
        />
      </mesh>

      <Line points={[[0, 0, 0], [scale, 0, 0]]} color={JOINT_AXIS_COLORS.x} {...lineProps} />
      <Line points={[[0, 0, 0], [0, scale, 0]]} color={JOINT_AXIS_COLORS.y} {...lineProps} />
      <Line points={[[0, 0, 0], [0, 0, scale]]} color={JOINT_AXIS_COLORS.z} {...lineProps} />
    </group>
  );
}

export default function JointAxes3D({ joints, scale = 0.08 }) {
  const frames = useMemo(() => {
    if (!joints) return [];
    return Object.entries(joints)
      .filter(([, frame]) => hasJointOrientation(frame))
      .map(([name, frame]) => ({
        name,
        position: jointPosition(frame),
        quaternion: jointQuaternion(frame),
      }))
      .filter((entry) => entry.position && entry.quaternion);
  }, [joints]);

  if (!frames.length) return null;

  return (
    <group>
      {frames.map(({ name, position, quaternion }) => (
        <group key={name} position={position} quaternion={quaternion}>
          <AxisTriad scale={scale} />
        </group>
      ))}
    </group>
  );
}