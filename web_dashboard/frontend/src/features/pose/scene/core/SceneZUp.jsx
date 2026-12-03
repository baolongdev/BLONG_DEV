/**
 * SceneZUp — enforce +Z as the world up vector for the entire R3F scene.
 * URDF native frame: robot stands upright along +Z.
 */
import { useThree } from "@react-three/fiber";
import { useLayoutEffect } from "react";
import { SCENE_UP } from "../lib/sceneConstants";

export default function SceneZUp() {
  const { camera, scene } = useThree();

  useLayoutEffect(() => {
    scene.up.set(...SCENE_UP);
    camera.up.set(...SCENE_UP);
    camera.updateProjectionMatrix();
  }, [camera, scene]);

  return null;
}