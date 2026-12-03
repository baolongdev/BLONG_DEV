/**
 * SceneCanvas
 * Main Canvas for 3D rendering.
 */
"use client";

import { Canvas } from "@react-three/fiber";
import { AdaptiveDpr, OrbitControls } from "@react-three/drei";
import { forwardRef, Suspense, useImperativeHandle, useRef, useState, useEffect, Component } from "react";
import * as THREE from "three";
import { POSE_VISUAL_DEFAULTS } from "../../constants/poseVisualDefaults";
import SceneEnvironment from "./SceneEnvironment";
import SceneGlSettings from "./SceneGlSettings";
import SceneZUp from "./SceneZUp";
import { DEFAULT_CAMERA_POS, SCENE_TARGET, SCENE_UP } from "../lib/sceneConstants";
import { isWebGLAvailable } from "@/lib/webgl";

// Cấu hình context ưu tiên (chất lượng cao) — thử trước. Một số GPU tích hợp/
// driver hạn chế (màn hình ảo, RDP, GPU cũ) từ chối tạo context với
// powerPreference "high-performance" dù vẫn tạo được context mặc định, nên
// coi "WebGL unavailable" ngay khi cấu hình này thất bại là SAI — thử thêm
// FALLBACK_GL trước khi kết luận hẳn không dùng được (xem lib/webgl.js).
const STRICT_GL = {
  antialias: true,
  alpha: false,
  powerPreference: "high-performance",
  preserveDrawingBuffer: true, // needed for canvas.toDataURL() screenshots
};
const FALLBACK_GL = {
  antialias: false,
  alpha: false,
  powerPreference: "default",
  preserveDrawingBuffer: true,
};

class CanvasErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  componentDidCatch(err) {
    console.error("[SceneCanvas] WebGL error:", err);
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full w-full flex-col items-center justify-center bg-background p-6 text-center text-sm">
          <div className="mb-2 font-medium text-destructive">WebGL unavailable</div>
          <div className="max-w-md text-muted-foreground">
            Your browser or device does not support WebGL. The 3D viewer requires a GPU.
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

const SceneCanvas = forwardRef(function SceneCanvas(
  {
    children,
    autoRotate = false,
    autoRotateSpeed = 0.28,
    className,
    eventSource,
    style,
    withEnvironment = true,
    exposure = POSE_VISUAL_DEFAULTS.exposure,
    fov = POSE_VISUAL_DEFAULTS.fov,
    sparkles = POSE_VISUAL_DEFAULTS.sparkles,
    sparklesOpacity = POSE_VISUAL_DEFAULTS.sparklesOpacity,
    bgColor = '#f7f7f8',
    controlsEnabled = true,
    onPointerMissed,
  },
  ref,
) {
  const controlsRef = useRef(null);
  const [webglOk, setWebglOk] = useState(true);
  const [glConfig, setGlConfig] = useState(STRICT_GL);

  useEffect(() => {
    if (isWebGLAvailable(STRICT_GL)) {
      setWebglOk(true);
      setGlConfig(STRICT_GL);
    } else if (isWebGLAvailable(FALLBACK_GL)) {
      setWebglOk(true);
      setGlConfig(FALLBACK_GL);
    } else {
      setWebglOk(false);
    }
  }, []);

  useImperativeHandle(ref, () => ({
    resetView() {
      const controls = controlsRef.current;
      if (!controls) return;
      controls.object.position.set(...DEFAULT_CAMERA_POS);
      controls.object.up.set(...SCENE_UP);
      controls.target.set(...SCENE_TARGET);
      controls.update();
    },
  }));

  if (!webglOk) {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center bg-background p-6 text-center text-sm">
        <div className="mb-2 font-medium text-destructive">WebGL unavailable</div>
        <div className="max-w-md text-muted-foreground">
          Your browser or device does not support WebGL. The 3D viewer requires a GPU.
        </div>
      </div>
    );
  }

  return (
    <CanvasErrorBoundary>
      <Canvas
        className={className}
        style={style}
        eventSource={eventSource}
        onPointerMissed={onPointerMissed}
        frameloop="demand"
        dpr={[1, 1.25]}
        camera={{ position: DEFAULT_CAMERA_POS, up: SCENE_UP, fov, near: 0.06, far: 45 }}
        gl={glConfig}
        onCreated={({ gl, scene, camera }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping;
          gl.toneMappingExposure = exposure;
          gl.shadowMap.enabled = false;

          const bg = bgColor || '#f7f7f8';
          gl.setClearColor(bg, 1);
          if (scene) {
            scene.background = new THREE.Color(bg);
          }

          if (camera) {
            camera.up.set(...SCENE_UP);
            camera.position.set(...DEFAULT_CAMERA_POS);
            camera.lookAt(...SCENE_TARGET);
            camera.updateProjectionMatrix();
          }
          if (scene) {
            scene.up.set(...SCENE_UP);
          }
        }}
      >
        <SceneZUp />
        <SceneGlSettings exposure={exposure} fov={fov} />
        <AdaptiveDpr pixelated />
        {withEnvironment && (
          <Suspense fallback={null}>
            <SceneEnvironment
              sparkles={sparkles}
              sparklesOpacity={sparklesOpacity}
            />
          </Suspense>
        )}
        {children}

        <OrbitControls
          ref={controlsRef}
          makeDefault
          target={SCENE_TARGET}
          up={SCENE_UP}
          minDistance={1.2}
          maxDistance={4.2}
          minPolarAngle={0.28}
          maxPolarAngle={Math.PI / 2 + 0.05}
          enableDamping
          dampingFactor={0.06}
          autoRotate={autoRotate}
          autoRotateSpeed={autoRotateSpeed}
          enabled={controlsEnabled}
        />
      </Canvas>
    </CanvasErrorBoundary>
  );
});

export default SceneCanvas;
