/**
 * SceneGlSettings
 * Applies global GL settings (tone mapping, exposure) to the canvas.
 */
import { useThree } from "@react-three/fiber";
import { useEffect } from "react";

/** Sync renderer exposure + camera FOV from sidebar controls. */
export default function SceneGlSettings({ exposure, fov }) {
  const { gl, camera } = useThree();

  useEffect(() => {
    gl.toneMappingExposure = exposure;
  }, [gl, exposure]);

  useEffect(() => {
    if (!camera.isPerspectiveCamera) return;
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }, [camera, fov]);

  return null;
}