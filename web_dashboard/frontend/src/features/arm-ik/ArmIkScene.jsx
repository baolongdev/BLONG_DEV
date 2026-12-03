"use client";

import { Edges, Line, PivotControls, useCursor } from "@react-three/drei";
import { useMemo, useState } from "react";
import * as THREE from "three";

import { G1Model, SceneCanvas } from "@/features/pose/scene";
import StudioScene from "@/features/pose/scene/core/StudioScene";
import { POSE_VISUAL_DEFAULTS } from "@/features/pose/constants/poseVisualDefaults";

function quaternionFromRotation(R) {
  const matrix = new THREE.Matrix4();
  matrix.set(
    R[0][0], R[0][1], R[0][2], 0,
    R[1][0], R[1][1], R[1][2], 0,
    R[2][0], R[2][1], R[2][2], 0,
    0, 0, 0, 1,
  );
  return new THREE.Quaternion().setFromRotationMatrix(matrix);
}

function matrixFromPose(position, rotation) {
  return new THREE.Matrix4().compose(
    new THREE.Vector3(...position),
    quaternionFromRotation(rotation),
    new THREE.Vector3(1, 1, 1),
  );
}

function rotationFromQuaternion(quaternion) {
  const elements = new THREE.Matrix4().makeRotationFromQuaternion(quaternion).elements;
  return [
    [elements[0], elements[4], elements[8]],
    [elements[1], elements[5], elements[9]],
    [elements[2], elements[6], elements[10]],
  ];
}

function TargetMarker({ size, selected, onSelect }) {
  const [hovered, setHovered] = useState(false);
  const hitSize = useMemo(
    () => size.map((value) => Math.max(value + 0.035, 0.07)),
    [size],
  );
  useCursor(hovered);

  return (
    <group
      onClick={(event) => {
        event.stopPropagation();
        onSelect?.();
      }}
      onPointerOver={(event) => {
        event.stopPropagation();
        setHovered(true);
      }}
      onPointerOut={() => setHovered(false)}
    >
      <mesh>
        <boxGeometry args={hitSize} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
      <mesh>
        <boxGeometry args={size} />
        <meshStandardMaterial
          color={selected ? "#f97316" : "#dc2626"}
          emissive={selected ? "#c2410c" : "#991b1b"}
          emissiveIntensity={selected ? 0.45 : 0.25}
          roughness={0.62}
          metalness={0.05}
          transparent
          opacity={0.78}
        />
        <Edges
          scale={1.01}
          threshold={15}
          color={selected ? "#fb923c" : "#991b1b"}
        />
      </mesh>
      <axesHelper args={[0.14]} />
    </group>
  );
}

function DraggableTarget({
  position,
  rotation,
  size,
  selected,
  onSelect,
  onPoseChange,
  onDraggingChange,
}) {
  const matrix = useMemo(
    () => matrixFromPose(position, rotation),
    [position, rotation],
  );

  const marker = (
    <TargetMarker
      size={size}
      selected={selected}
      onSelect={onSelect}
    />
  );

  if (!selected) {
    return (
      <group matrix={matrix} matrixAutoUpdate={false}>
        {marker}
      </group>
    );
  }

  return (
    <PivotControls
      matrix={matrix}
      autoTransform={false}
      disableScaling
      fixed
      scale={72}
      lineWidth={3}
      depthTest={false}
      onDragStart={() => onDraggingChange?.(true)}
      onDrag={(localMatrix) => {
        const nextPosition = new THREE.Vector3();
        const nextQuaternion = new THREE.Quaternion();
        const nextScale = new THREE.Vector3();
        localMatrix.decompose(nextPosition, nextQuaternion, nextScale);
        onPoseChange?.(
          nextPosition.toArray(),
          rotationFromQuaternion(nextQuaternion),
        );
      }}
      onDragEnd={() => onDraggingChange?.(false)}
    >
      {marker}
    </PivotControls>
  );
}

function ArmSolutionOverlay({ solution, targetPosition, color }) {
  const points = useMemo(
    () => solution.current.frames.map((frame) => frame.t),
    [solution],
  );
  const achieved = solution.current.position;
  const displayColor = solution.success ? color : "#d97706";

  return (
    <>
      {points.length > 1 && (
        <Line
          points={points}
          color={displayColor}
          lineWidth={2}
          transparent
          opacity={0.8}
        />
      )}
      <mesh position={achieved}>
        <sphereGeometry args={[0.018, 20, 20]} />
        <meshStandardMaterial
          color={displayColor}
          emissive={displayColor}
          emissiveIntensity={0.25}
        />
      </mesh>
      <mesh position={targetPosition}>
        <sphereGeometry args={[0.016, 20, 20]} />
        <meshStandardMaterial
          color={displayColor}
          emissive={displayColor}
          emissiveIntensity={0.4}
        />
      </mesh>
      <Line
        points={[achieved, targetPosition]}
        color="#64748b"
        lineWidth={1}
        dashed
        dashSize={0.02}
        gapSize={0.012}
        transparent
        opacity={0.65}
      />
    </>
  );
}

export default function ArmIkScene({
  robotAngles,
  solutions,
  targetPosition,
  gripTargetPositions,
  targetRotation,
  targetSize,
  targetSelected,
  targetDragging,
  hoveredRobotLink,
  onTargetSelectedChange,
  onTargetPoseChange,
  onTargetDraggingChange,
  onRobotHoverChange,
}) {
  useCursor(Boolean(hoveredRobotLink));

  return (
    <SceneCanvas
      bgColor="#f7f7f8"
      sparkles={false}
      fov={46}
      exposure={1.15}
      withEnvironment
      controlsEnabled={!targetDragging}
      onPointerMissed={() => onTargetSelectedChange?.(false)}
    >
      <group onClick={() => onTargetSelectedChange?.(false)}>
        <StudioScene
          showGrid
          gridCellSize={0.1}
          gridSectionSize={0.5}
          gridFadeDistance={4}
          gridInfinite
        />
        <G1Model
          pos={robotAngles}
          rpy={[0, 0, 0]}
          visible
          edges
          bodyColor={POSE_VISUAL_DEFAULTS.bodyColor}
          darkColor={POSE_VISUAL_DEFAULTS.darkColor}
          edgeColor={POSE_VISUAL_DEFAULTS.edgeColor}
          selectedPart={hoveredRobotLink}
          onHoverPart={onRobotHoverChange}
        />
        <ArmSolutionOverlay
          solution={solutions.left}
          targetPosition={gripTargetPositions.left}
          color="#2563eb"
        />
        <ArmSolutionOverlay
          solution={solutions.right}
          targetPosition={gripTargetPositions.right}
          color="#7c3aed"
        />
      </group>
      <DraggableTarget
        position={targetPosition}
        rotation={targetRotation}
        size={targetSize}
        selected={targetSelected}
        onSelect={() => onTargetSelectedChange?.(true)}
        onPoseChange={onTargetPoseChange}
        onDraggingChange={onTargetDraggingChange}
      />
    </SceneCanvas>
  );
}
