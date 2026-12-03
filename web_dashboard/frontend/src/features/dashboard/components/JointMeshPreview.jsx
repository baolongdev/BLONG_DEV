/**
 * JointMeshPreview
 *
 * Small R3F canvas that loads one G1 STL mesh for a motor index.
 * Drag to rotate · scroll to zoom · auto-rotates until user interacts.
 */
"use client";

import { Suspense, useLayoutEffect, useMemo, useRef, useState, useEffect } from "react";
import { Canvas, useLoader } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import * as THREE from "three";
import { jointMeshUrl } from "@/core/robot/jointMeshes";
import { JOINT_NAMES, JOINT_SDK_NAMES } from "@/core/robot";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { isWebGLAvailable } from "@/lib/webgl";

function StlPart({ url }) {
  const geometry = useLoader(STLLoader, url);

  const ready = useMemo(() => {
    const g = geometry.clone();
    g.computeVertexNormals();
    g.center();
    g.computeBoundingBox();
    const size = new THREE.Vector3();
    g.boundingBox.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 1e-6);
    const s = 0.85 / maxDim;
    g.scale(s, s, s);
    return g;
  }, [geometry]);

  useLayoutEffect(() => {
    return () => {
      ready.dispose();
    };
  }, [ready]);

  return (
    <mesh geometry={ready}>
      <meshStandardMaterial
        color="#c5cbd6"
        metalness={0.12}
        roughness={0.5}
        side={THREE.DoubleSide}
      />
    </mesh>
  );
}

function PreviewScene({ url }) {
  const controlsRef = useRef(null);

  return (
    <>
      <ambientLight intensity={0.4} color="#e8ecf0" />
      <directionalLight position={[3, 3, 4]} intensity={1.5} color="#f5f0eb" />
      <directionalLight position={[-2, 1, 3]} intensity={0.5} color="#e0e8f0" />
      <Suspense fallback={null}>
        <StlPart url={url} />
      </Suspense>
      <OrbitControls
        ref={controlsRef}
        makeDefault
        enableRotate
        enableZoom
        enablePan={false}
        autoRotate
        autoRotateSpeed={1.1}
        rotateSpeed={0.95}
        zoomSpeed={0.65}
        minDistance={1.6}
        maxDistance={4.5}
        enableDamping
        dampingFactor={0.08}
        // Full orbit so user can inspect every side
        minPolarAngle={0.05}
        maxPolarAngle={Math.PI - 0.05}
      />
    </>
  );
}

/**
 * @param {{
 *   index: number,
 *   className?: string,
 *   onInteractStart?: () => void,
 *   onInteractEnd?: () => void,
 * }} props
 */
export default function JointMeshPreview({
  index,
  className,
  onInteractStart,
  onInteractEnd,
}) {
  const { t } = useI18n();
  const url = jointMeshUrl(index);
  const name = JOINT_NAMES[index] || `joint_${index}`;
  const sdk = JOINT_SDK_NAMES[index] || "";
  const [webglOk, setWebglOk] = useState(true);

  useEffect(() => {
    setWebglOk(isWebGLAvailable());
  }, []);

  if (!url || !webglOk) {
    return (
      <div
        className={cn(
          "flex h-44 w-48 flex-col items-center justify-center rounded-md bg-muted/50 text-xs text-muted-foreground",
          className,
        )}
      >
        {t("dashboard.noMesh")}
      </div>
    );
  }

  return (
    <div
      className={cn(
        "overflow-hidden rounded-md bg-background shadow-lg ring-1 ring-foreground/5",
        className,
      )}
      onPointerDownCapture={() => onInteractStart?.()}
      onPointerUpCapture={() => onInteractEnd?.()}
      onPointerCancelCapture={() => onInteractEnd?.()}
    >
      <div className="bg-muted/40 px-3 py-2">
        <p className="font-mono-tabular text-xs font-medium text-foreground">
          {index} · {name}
        </p>
        {sdk && (
          <p className="mt-0.5 truncate text-xs text-muted-foreground">{sdk}</p>
        )}
      </div>
      <div
        className="h-44 w-56 touch-none bg-muted/20"
        style={{ cursor: "grab" }}
      >
        <Canvas
          key={url}
          dpr={[1, 1.5]}
          camera={{ position: [1.2, 0.75, 2.2], fov: 45, near: 0.01, far: 50 }}
          gl={{ antialias: true, alpha: true }}
          onCreated={({ gl }) => {
            gl.domElement.style.touchAction = "none";
            gl.domElement.style.cursor = "grab";
          }}
          onPointerDown={(e) => {
            e.target.style.cursor = "grabbing";
          }}
          onPointerUp={(e) => {
            e.target.style.cursor = "grab";
          }}
        >
          <color attach="background" args={["#f4f5f7"]} />
          <PreviewScene url={url} />
        </Canvas>
      </div>
      <p className="px-3 py-1.5 text-xs text-muted-foreground">
        {t("dashboard.meshDrag")}
      </p>
    </div>
  );
}
