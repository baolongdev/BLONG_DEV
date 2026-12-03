"use client";

import { forwardRef, Suspense, useCallback, useImperativeHandle, useMemo, useRef, useState } from "react";
import { fkBoneColor, fkGroupColor } from "@/core/theme/jointGroups";
import { BONES } from "@/core/robot/joints";
import usePoseClip from "@/features/pose/hooks/usePoseClip";
import usePerceptionSensors from "@/features/pose/hooks/usePerceptionSensors";
import useD435iStream from "@/features/pose/hooks/useD435iStream";
import usePoseMotion from "@/features/pose/hooks/usePoseMotion";
import usePoseTrail from "@/features/pose/hooks/usePoseTrail";
import { downloadRecordingClip } from "@/features/pose/constants/poseRecordingFormat";
import { fk } from "@/core/robot";
import {
  G1Model,
  SceneCanvas,
  PoseMotionIndicators,
  SkeletonTrail,
  Skeleton3D,
  JointAxes3D,
  SensorFov3D,
  // DepthPointCloud3D — ĐÃ BỎ cùng Depth camera (2026-08-14, không dùng tới
  // nữa), xem backend/drivers/d435i_depth/__init__.py.
  LivoxPointCloud3D,
  OccupancyGrid3D,
  Obstacles3D,
  ObstacleBBox3D,
  SegmentedPointCloud3D,
  MapPointCloud3D,
  StudioScene,
  PART_GROUPS,
  groupForLink,
  linkLabel,
  isDarkLink,
} from "@/features/pose/scene";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useI18n } from "@/core/i18n";
import {
  HelpersSidebarPanel,
  // D435iDepthHud — ĐÃ BỎ (2026-08-14, RGB + Depth D435i đều tắt hẳn ở
  // backend, không còn gì để HUD này hiện), xem PoseViewer3D.jsx/
  // backend/drivers/d435i_depth/__init__.py.
  PerceptionSidebarPanel,
  RecordingSidebarPanel,
  RobotSidebarPanel,
  SceneSidebarPanel,
} from "@/features/pose/overlay";

import { cn } from "@/lib/utils";
import { POSE_VISUAL_DEFAULTS } from "@/features/pose/constants/poseVisualDefaults";
import { useBackendSection } from "@/core/state/useBackendSection";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { Accordion, AccordionItem, AccordionTrigger, AccordionContent } from "@/components/ui/accordion";
import { fmt } from "@/lib/format";

const G1_COLORS = {
  colorForJoint: fkGroupColor,
  colorForBone: fkBoneColor,
};

/**
 * PoseViewer3D
 *
 * PURPOSE:
 *   The main 3D canvas component for the G1 Pose viewer.
 *   Orchestrates the realistic mesh (G1Model), skeleton trail, motion indicators,
 *   and visual controls.
 *
 * Receives:
 *   - positions: FK fallback
 *   - motorData: live data from sensor stream (pos + rpy)
 *
 * KEY TECH:
 *   Uses stabilization (livePos/liveRpy) to avoid unnecessary re-renders in G1Model.
 */
const POSE_SIDEBAR_DEFAULTS = { open: true, width: 320 };

const PoseViewer3D = forwardRef(function PoseViewer3D({ positions, motorData }, ref) {
  const { t } = useI18n();
  const containerRef = useRef(null);
  const canvasRef = useRef(null);

  // ===== STABLE REFERENCE CACHING (pos / rpy) =====
  //
  // PROBLEM:
  //   SSE frames create new arrays every time → new references → unnecessary effect runs in G1Model
  //
  // SOLUTION:
  //   Cache the last array we returned. If values are identical, return the *same reference*.
  //
  // WHY:
  //   Prevents expensive operations (setJointValue + updateMatrixWorld + getWorldPosition)
  //   from running on every frame when data hasn't changed.
  const stablePosRef = useRef(null);
  const stableRpyRef = useRef(null);

  const [controlsEnabled, setControlsEnabled] = useState(true);
  const [meshJoints, setMeshJoints] = useState(null);
  const [meshReady, setMeshReady] = useState(false);
  const meshJointsRef = useRef(null);
  const lastPoseSetRef = useRef(0);
  const handlePose = useCallback((joints) => {
    meshJointsRef.current = joints;
    if (!meshReady) setMeshReady(true);
    const now = performance.now();
    if (now - lastPoseSetRef.current < 66 && meshJoints) return;
    lastPoseSetRef.current = now;
    setMeshJoints(joints);
  }, [meshJoints, meshReady]);

  const [modelLoadError, setModelLoadError] = useState(null);
  const handleModelError = useCallback((err) => setModelLoadError(err), []);

  useImperativeHandle(ref, () => ({
    resetView() {
      canvasRef.current?.resetView();
    },
  }));

  const [visual, updateVisual, { reset: resetVisual }] = useBackendSection("visual", POSE_VISUAL_DEFAULTS);

  const captureScreenshot = () => {
    const el = containerRef.current;
    // Prefer a real WebGL canvas (three uses <canvas>)
    const canvas = el?.querySelector("canvas");
    if (!canvas || typeof canvas.toDataURL !== "function") return;
    try {
      const a = document.createElement("a");
      a.href = canvas.toDataURL("image/png");
      a.download = `g1-pose-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.png`;
      a.click();
    } catch (e) {
      // ignore (some browsers block toDataURL on certain canvases)
    }
  };

  const poseClip = usePoseClip(motorData?.pos, motorData?.rpy);

  const fkPositions = useMemo(() => {
    if (poseClip.isReplayMode && poseClip.displayPos) {
      return fk(poseClip.displayPos, poseClip.displayRpy);
    }
    return positions;
  }, [poseClip.isReplayMode, poseClip.displayPos, poseClip.displayRpy, positions]);

  const activeJoints = useMemo(() => {
    if (meshJoints && Object.keys(meshJoints).length > 0) {
      return meshJoints;
    }
    if (!fkPositions || Object.keys(fkPositions).length === 0) return {};
    return fkPositions;
  }, [meshJoints, fkPositions]);

  // Stabilized display arrays for G1Model (live or replay frame).
  const livePos = useMemo(() => {
    const p = poseClip.displayPos;
    if (!Array.isArray(p)) {
      stablePosRef.current = null;
      return null;
    }
    const prev = stablePosRef.current;
    if (prev && prev.length === p.length && prev.every((v, i) => v === p[i])) {
      return prev;
    }
    const copy = [...p];
    stablePosRef.current = copy;
    return copy;
  }, [poseClip.displayPos]);

  const liveRpy = useMemo(() => {
    const r = poseClip.displayRpy;
    if (!Array.isArray(r)) {
      stableRpyRef.current = null;
      return null;
    }
    const prev = stableRpyRef.current;
    if (prev && prev.length === r.length && prev.every((v, i) => v === r[i])) {
      return prev;
    }
    const copy = [...r];
    stableRpyRef.current = copy;
    return copy;
  }, [poseClip.displayRpy]);

  const skeletonColors = useMemo(() => G1_COLORS, []);

  const trailDurationMs = Math.round(visual.duration * 1000);
  const { trail, clock } = usePoseTrail(activeJoints, trailDurationMs);
  const motion = usePoseMotion(activeJoints, poseClip.displayRpy);
  const motionAnchor = activeJoints.torso?.pos ?? activeJoints.torso;

  const {
    data: perception,
    loading: perceptionLoading,
    error: perceptionError,
  } = usePerceptionSensors();
  const showSensorFov =
    visual.showMid360Fov || visual.showD435iFov || visual.showD435iColorFov || visual.showMergedFov;

  // HUD ↔ scene: tab HUD đang xem (depth/color) để highlight frustum tương ứng;
  // click badge góc trên scene đổi ngược lại tab HUD.
  const [hudStream, setHudStream] = useState("color");
  // Near/far/tâm frustum Depth — CÙNG endpoint meta với HUD (useD435iStream),
  // không hard-code: poll ~1Hz khi frustum Depth bật. (2026-08-14: bỏ
  // visual.showDepthPoints khỏi điều kiện — DepthPointCloud3D đã tắt, chỉ
  // còn frustum FOV Depth tĩnh dùng biến này để hiện near/far.)
  const { frame: depthMeta } = useD435iStream(
    "depth",
    visual.showD435iFov,
    null,
    { metaOnly: true, pollMs: 1000 },
  );
  const depthStats = depthMeta
    ? {
        min: depthMeta.min_depth_m,
        max: depthMeta.max_depth_m,
        center: depthMeta.center_depth_m,
      }
    : null;

  const [sidebarSection, updateSidebarSection] = useBackendSection("sidebar", POSE_SIDEBAR_DEFAULTS);
  const sidebarOpen = sidebarSection.open ?? POSE_SIDEBAR_DEFAULTS.open;
  const sidebarWidth = sidebarSection.width ?? POSE_SIDEBAR_DEFAULTS.width;

  const updateSidebar = useCallback(
    (open, width) => updateSidebarSection({ open, width }),
    [updateSidebarSection],
  );

  const [parts, setParts] = useState([]);
  const [selectedPart, setSelectedPart] = useState(null);
  const [hoveredPart, setHoveredPart] = useState(null);
  const [partColors, updatePartColors] = useBackendSection("partColors", {});
  const handleParts = useCallback((list) => setParts(list), []);
  const selectPart = useCallback((link) => setSelectedPart((prev) => (prev === link ? null : link)), []);
  const handleHoverPart = useCallback((part) => setHoveredPart(part), []);

  const groupedParts = useMemo(() => {
    const byGroup = {};
    for (const link of parts) (byGroup[groupForLink(link)] ||= []).push(link);
    return PART_GROUPS.map((g) => ({ ...g, links: byGroup[g.id] || [] })).filter((g) => g.links.length > 0);
  }, [parts]);

  const setPartColor = useCallback(
    (link, color) => updatePartColors({ [link]: color }),
    [updatePartColors],
  );
  const resetPart = useCallback((link) => updatePartColors((prev) => {
    const next = { ...prev }; delete next[link]; return next;
  }), [updatePartColors]);
  const setGroupColor = useCallback((group, color) => updatePartColors((prev) => {
    const next = { ...prev }; group.links.forEach((l) => (next[l] = color)); return next;
  }), [updatePartColors]);
  const resetGroup = useCallback((group) => updatePartColors((prev) => {
    const next = { ...prev }; group.links.forEach((l) => delete next[l]); return next;
  }), [updatePartColors]);
  const resetAllColors = useCallback(() => updatePartColors(() => ({})), [updatePartColors]);

  const defaultColorFor = (link) => (isDarkLink(link) ? visual.darkColor : visual.bodyColor);

  const startSidebarResize = (e) => {
    const startX = e.clientX;
    const startWidth = sidebarWidth;
    let lastWidth = startWidth;

    const onMouseMove = (moveEvent) => {
      const delta = moveEvent.clientX - startX;
      lastWidth = Math.max(220, Math.min(520, startWidth + delta));
      updateSidebarSection({ width: lastWidth });
    };

    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('mouseup', onMouseUp);
      document.body.style.cursor = '';
      updateSidebarSection((prev) => ({ ...prev, width: lastWidth }));
    };

    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
    document.body.style.cursor = 'col-resize';
  };



  return (
    <div ref={containerRef} className="viewer-frame relative h-full w-full overflow-hidden">
      {/* FULL 3D VIEWPORT - always full size. 
          The sidebar is an overlay on top. 
          Resizing the sidebar width does NOT affect the canvas size. */}
      <div 
        className="absolute inset-0 viewer3d" 
        style={{ 
          width: '100%', 
          height: '100%', 
          position: 'absolute', 
          top: 0, left: 0, right: 0, bottom: 0,
          background: visual.bgColor || '#f7f7f8'  // prevent black flash before WebGL clear
        }}
      >
        <SceneCanvas
          ref={canvasRef}
          autoRotate={visual.autoRotate}
          autoRotateSpeed={visual.rotateSpeed}
          exposure={visual.exposure}
          fov={visual.fov}
          envIntensity={visual.envIntensity}
          sparkles={visual.sparkles}
          sparklesOpacity={visual.sparklesOpacity}
          bgColor={visual.bgColor}
          className="plot h-full w-full"
          style={{ background: visual.bgColor || '#f7f7f8' }}
          eventSource={containerRef}
          controlsEnabled={controlsEnabled}

        >
          <StudioScene
            bgColor={visual.bgColor}
            showGrid={visual.showGrid}
            // Grid measurement / scale parameters (meters)
            gridCellSize={visual.gridCellSize}
            gridCellThickness={visual.gridCellThickness}
            gridCellColor={visual.gridCellColor}
            gridSectionSize={visual.gridSectionSize}
            gridSectionThickness={visual.gridSectionThickness}
            gridSectionColor={visual.gridSectionColor}
            gridFadeDistance={visual.gridFadeDistance}
            gridFadeStrength={visual.gridFadeStrength}
            gridInfinite={visual.gridInfinite}
            gridFollowCamera={visual.gridFollowCamera}
          />

          <Suspense fallback={null}>
            {/* Pass stabilized versions to prevent unnecessary effect runs inside G1Model */}
            <G1Model
              pos={livePos}
              rpy={liveRpy}
              visible={visual.robotMesh}
              edges={visual.modelEdges}
              emitQuaternions={visual.showJointAxes || showSensorFov}
              bodyColor={visual.bodyColor}
              darkColor={visual.darkColor}
              edgeColor={visual.edgeColor}
              bgColor={visual.bgColor}
              partColors={partColors}
              selectedPart={selectedPart}
              onSelectPart={selectPart}
              onHoverPart={handleHoverPart}
              onParts={handleParts}
              onPose={handlePose}
              onError={handleModelError}
            />
          </Suspense>

          {/* Live skeleton (khung xương): prefers positions directly from URDF links/joints (G1Model onPose)
              after a single consistent world transform. This guarantees exact alignment with the mesh. */}
          {visual.showSkeleton && activeJoints && Object.keys(activeJoints).length > 0 && (
            <Skeleton3D
              joints={activeJoints}
              bones={BONES}
              colorForJoint={skeletonColors.colorForJoint}
              colorForBone={skeletonColors.colorForBone}
              showLabels={visual.showJointLabels}
              boneGlow={false}
            />
          )}

          {visual.showJointAxes && meshJoints && Object.keys(meshJoints).length > 0 && (
            <JointAxes3D joints={meshJoints} scale={visual.jointAxisScale} />
          )}

          {visual.enabled && activeJoints && Object.keys(activeJoints).length > 0 && (
            <SkeletonTrail
              snapshots={trail}
              now={clock}
              bones={BONES}
              colorForJoint={skeletonColors.colorForJoint}
              colorForBone={skeletonColors.colorForBone}
              durationMs={trailDurationMs}
              peakOpacity={visual.opacity}
            />
          )}



          {visual.arrows && activeJoints && motionAnchor && (
            <PoseMotionIndicators
              anchor={motionAnchor}
              linear={motion.linear}
              angular={motion.angular}
              linearSpeed={motion.linearSpeed}
              angularSpeed={motion.angularSpeed}
            />
          )}

          {/* DepthPointCloud3D — ĐÃ BỎ cùng Depth camera. */}

          {visual.showLivoxPoints && activeJoints && Object.keys(activeJoints).length > 0 && (
            <LivoxPointCloud3D
              joints={activeJoints}
              perception={perception}
              opacity={Math.min(1, visual.perceptionOpacity + 0.2)}
            />
          )}

          {visual.showOccupancyGrid && activeJoints && Object.keys(activeJoints).length > 0 && (
            <OccupancyGrid3D
              joints={activeJoints}
              perception={perception}
              opacity={0.6}
            />
          )}

          {visual.showObstacles && activeJoints && Object.keys(activeJoints).length > 0 && (
            <Obstacles3D
              joints={activeJoints}
              perception={perception}
              opacity={0.8}
            />
          )}

          {visual.showSegmentation && activeJoints && Object.keys(activeJoints).length > 0 && (
            <SegmentedPointCloud3D
              joints={activeJoints}
              perception={perception}
              opacity={0.8}
            />
          )}

          {visual.showMap && (
            <MapPointCloud3D
              opacity={0.7}
              pointSize={2}
            />
          )}

          {visual.showObstacleBBox && (
            <ObstacleBBox3D
              opacity={0.8}
            />
          )}

          {showSensorFov && activeJoints && Object.keys(activeJoints).length > 0 && (
            <SensorFov3D
              joints={activeJoints}
              perception={perception}
              showMid360={visual.showMid360Fov}
              showD435i={visual.showD435iFov}
              showD435iColor={visual.showD435iColorFov}
              showFovFaces={visual.showFovFaces}
              showFovLabels={visual.showFovLabels}
              showMerged={visual.showMergedFov}
              showFloorRings={visual.showPerceptionFloorRings}
              displayRange={visual.perceptionRange}
              opacity={visual.perceptionOpacity}
              depthStats={depthStats}
              activeStream={visual.showD435iDepthHud ? hudStream : null}
              onSelectSensor={setHudStream}
            />
          )}
        </SceneCanvas>
      </div>



      {/* D435iDepthHud — ĐÃ BỎ, xem import ở trên. */}

      {(poseClip.isRecording || poseClip.isReplayMode) && (
        <div
          className={cn(
            "pointer-events-none absolute left-1/2 top-2 z-20 -translate-x-1/2 rounded border px-3 py-1 text-xs font-medium shadow-sm",
            poseClip.isRecording
              ? "border-red-500/50 bg-red-500/15 text-red-700 dark:text-red-300"
              : "border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300",
          )}
        >
          {poseClip.isRecording
            ? t("pose.recordingDot", { n: poseClip.recordingFrameCount })
            : t("pose.replayDot", {
                cur: poseClip.frameIndex + 1,
                total: poseClip.frameCount,
              })}
        </div>
      )}

      {/* Floating open button */}
      {!sidebarOpen && (
        <Button
          size="sm"
          variant="ghost"
          className="absolute left-2 top-2 z-20 h-7 gap-1 rounded-sm bg-muted/50 px-2 text-xs text-muted-foreground shadow-sm hover:bg-foreground/10 hover:text-foreground"
          onClick={() => updateSidebar(true, sidebarWidth)}
          title={t("pose.showControls")}
        >
          <PanelLeftOpen className="h-3.5 w-3.5" /> {t("pose.controls")}
        </Button>
      )}

      {hoveredPart?.linkName && (
        <div
          className="pointer-events-none fixed z-[100] min-w-[150px] rounded-md border border-slate-300/70 bg-white/95 px-2.5 py-2 text-xs text-slate-800 shadow-lg backdrop-blur-sm dark:border-slate-600/70 dark:bg-slate-900/95 dark:text-slate-100"
          style={{
            left: `${(hoveredPart.screen?.[0] ?? 0) + 14}px`,
            top: `${(hoveredPart.screen?.[1] ?? 0) + 14}px`,
          }}
        >
          <div className="font-semibold capitalize">{linkLabel(hoveredPart.linkName)}</div>
          <div className="mt-0.5 text-[10px] text-slate-500 dark:text-slate-400">
            {PART_GROUPS.find((g) => g.id === groupForLink(hoveredPart.linkName))?.label || "Robot"}
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-slate-500 dark:text-slate-400">
            {hoveredPart.linkName}
          </div>
        </div>
      )}

      {/* Sidebar overlay on top of the 3D view */}
      {sidebarOpen && (
        <div
          className="absolute left-0 top-0 bottom-0 z-50 flex flex-col overflow-hidden border-r border-border/40 bg-background shadow-sm"
          style={{ width: `${sidebarWidth}px` }}
        >
          {/* Header */}
          <div className="flex h-9 shrink-0 items-center justify-between border-b border-border/40 px-3">
            <span className="text-sm font-medium">{t("pose.controls")}</span>
            <div className="flex items-center gap-0.5">
              <Button size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={captureScreenshot}>PNG</Button>
              <Button size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={resetVisual}>{t("pose.reset")}</Button>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button size="icon" variant="ghost"
                    className="h-6 w-6 rounded-sm bg-muted/50 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                    onClick={() => updateSidebar(false, sidebarWidth)} aria-label={t("common.collapse")}>
                    <PanelLeftClose className="h-3.5 w-3.5" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent className="text-[11px] leading-snug">{t("common.collapse")}</TooltipContent>
              </Tooltip>
            </div>
          </div>

          {/* Scrollable content */}
          <div
            className="flex-1 overflow-auto p-1.5 text-sm custom-scroll"
            onMouseEnter={() => setControlsEnabled(false)}
            onMouseLeave={() => setControlsEnabled(true)}
          >
            <Accordion type="multiple" defaultValue={["robot", "perception", "recording"]} className="w-full space-y-1">
              {/* Robot */}
              <AccordionItem value="robot" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>{t("pose.robot")}</AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <RobotSidebarPanel
                    visual={visual}
                    updateVisual={updateVisual}
                    meshReady={meshReady}
                    modelLoadError={modelLoadError}
                    groupedParts={groupedParts}
                    selectedPart={selectedPart}
                    selectPart={selectPart}
                    partColors={partColors}
                    setPartColor={setPartColor}
                    resetPart={resetPart}
                    setGroupColor={setGroupColor}
                    resetGroup={resetGroup}
                    resetAllColors={resetAllColors}
                    defaultColorFor={defaultColorFor}
                  />
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="perception" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
                  {t("pose.perception")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <PerceptionSidebarPanel
                    visual={visual}
                    updateVisual={updateVisual}
                    data={perception}
                    loading={perceptionLoading}
                    error={perceptionError}
                  />
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="recording" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
                  {t("pose.recording")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <RecordingSidebarPanel
                    isRecording={poseClip.isRecording}
                    recordingFrameCount={poseClip.recordingFrameCount}
                    onStartRecording={poseClip.startRecording}
                    onStopRecording={poseClip.stopRecording}
                    clip={poseClip.clip}
                    frameIndex={poseClip.frameIndex}
                    frameCount={poseClip.frameCount}
                    durationMs={poseClip.durationMs}
                    currentTimeMs={poseClip.currentTimeMs}
                    isReplayMode={poseClip.isReplayMode}
                    isPlaying={poseClip.isPlaying}
                    loadError={poseClip.loadError}
                    onPlay={poseClip.play}
                    onPause={poseClip.pause}
                    onStop={poseClip.stop}
                    onStepBack={poseClip.stepBack}
                    onStepForward={poseClip.stepForward}
                    onSeek={poseClip.seek}
                    onFollowLive={poseClip.followLive}
                    onLoadFile={poseClip.loadClipFromText}
                    onExport={() => poseClip.clip && downloadRecordingClip(poseClip.clip)}
                    onClear={poseClip.clearReplay}
                  />
                </AccordionContent>
              </AccordionItem>

              {/* Motion stats - shows current linear/angular speeds numerically */}
              <AccordionItem value="motion" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>{t("pose.motion")}</AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <div className={cn(SIDEBAR_ACCORDION.level2(0), "space-y-1 text-xs")}>
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">{t("pose.linearSpeed")}</span>
                      <span className="font-mono tabular-nums">{fmt(motion.linearSpeed, 3)}</span>
                      <span className="text-xs text-muted-foreground">m/s</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">{t("pose.angularSpeed")}</span>
                      <span className="font-mono tabular-nums">{fmt(motion.angularSpeed, 3)}</span>
                      <span className="text-xs text-muted-foreground">rad/s</span>
                    </div>
                    <div className="text-xs text-muted-foreground pt-1">
                      {t("pose.arrowHint")}
                    </div>
                  </div>
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="scene" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>{t("pose.scene")}</AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <SceneSidebarPanel visual={visual} updateVisual={updateVisual} />
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="helpers" className={SIDEBAR_ACCORDION.level1Item}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>{t("pose.helpersAlt")}</AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
                  <HelpersSidebarPanel visual={visual} updateVisual={updateVisual} />
                </AccordionContent>
              </AccordionItem>

            </Accordion>
          </div>

          {/* Resize handle */}
          <div
            onMouseDown={startSidebarResize}
            className="absolute right-0 top-0 bottom-0 w-1.5 cursor-col-resize z-[60] hover:bg-primary/30"
          />
        </div>
      )}
    </div>
  );
});

export default PoseViewer3D;
