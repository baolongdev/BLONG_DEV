/**
 * SceneEnvironment
 *
 * PURPOSE:
 *   Studio lighting + environment for the 3D Pose viewer.
 *   Clean directional lighting, no heavy GPU resources.
 */
import { Sparkles } from "@react-three/drei";

export default function SceneEnvironment({
  sparkles = false,
  sparklesOpacity = 0.1,
}) {
  return (
    <>
      {/* Soft ambient fill */}
      <ambientLight intensity={0.3} color="#e8ecf0" />

      {/* Hemisphere: cool sky / warm ground */}
      <hemisphereLight intensity={0.35} color="#dce3eb" groundColor="#c8c0b8" />

      {/* Key light — front-right, strong */}
      <directionalLight
        position={[4, 3, 6]}
        intensity={2.0}
        color="#f5f0eb"
        castShadow={false}
      />

      {/* Fill light — left side, softer, cool */}
      <directionalLight
        position={[-3, 2, 4]}
        intensity={0.7}
        color="#e0e8f0"
      />

      {/* Rim / back light — edge separation */}
      <directionalLight
        position={[0, -3, 5]}
        intensity={0.4}
        color="#d0d8e4"
      />

      {/* Subtle bottom fill — prevents pure-black underside on robot */}
      <directionalLight
        position={[0, 0, -2]}
        intensity={0.15}
        color="#c0c8d4"
      />

      {sparkles && (
        <Sparkles
          count={30}
          scale={[3, 2, 3]}
          position={[0, 0, 1.0]}
          size={0.8}
          speed={0.1}
          opacity={sparklesOpacity}
          color="#b0c4de"
        />
      )}
    </>
  );
}