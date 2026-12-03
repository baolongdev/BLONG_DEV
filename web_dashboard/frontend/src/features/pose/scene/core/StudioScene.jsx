/**
 * StudioScene
 *
 * Minimalist studio floor + grid for the 3D viewer.
 * Clean white background, reflective floor plane, subtle square grid.
 */
import { Grid } from "@react-three/drei";
import * as THREE from "three";
import { useMemo } from "react";
import { STUDIO } from "../lib/sceneConstants";

export default function StudioScene({
  bgColor = STUDIO.bg,
  showGrid = true,
  gridCellSize = 0.5,
  gridCellThickness = 0.5,
  gridCellColor = "#333333",
  gridSectionSize = 1,
  gridSectionThickness = 0.8,
  gridSectionColor = "#000000",
  gridFadeDistance = 6,
  gridFadeStrength = 1.5,
  gridInfinite = true,
  gridFollowCamera = false,
}) {
  const axesHelper = useMemo(() => {
    const a = new THREE.AxesHelper(2.5);
    a.position.z = 0.002;
    a.renderOrder = 10;
    if (a.material) {
      a.material.depthTest = false;
      a.material.depthWrite = false;
      a.material.opacity = 0.35;
      a.material.transparent = true;
    }
    return a;
  }, []);

  return (
    <>
      <color attach="background" args={[bgColor]} />

      {/* Floor — XY plane at z=0 (Z-up), white with subtle sheen */}
      <mesh position={[0, 0, 0]} renderOrder={-2}>
        <planeGeometry args={[40, 40]} />
        <meshStandardMaterial
          color="#fafafa"
          roughness={0.7}
          metalness={0.05}
        />
      </mesh>

      {showGrid && (
        <Grid
          rotation={[Math.PI / 2, 0, 0]}
          position={[0, 0, 0.005]}
          cellSize={gridCellSize}
          cellThickness={gridCellThickness}
          cellColor={gridCellColor}
          sectionSize={gridSectionSize}
          sectionThickness={gridSectionThickness}
          sectionColor={gridSectionColor}
          fadeDistance={gridFadeDistance}
          fadeStrength={gridFadeStrength}
          infiniteGrid={gridInfinite}
          followCamera={gridFollowCamera}
        />
      )}

      {/* Subtle axes reference */}
      <primitive object={axesHelper} renderOrder={10} />
    </>
  );
}