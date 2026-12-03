/**
 * MotorTable
 * Displays all motors in a table.
 * Hover a row → 3D STL preview of the matching G1 mesh part.
 */
"use client";

import { memo, useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import SectionCard from "@/components/common/SectionCard";
import {
  JOINT_NAMES,
  JOINT_SDK_NAMES,
  formatJointLimit,
  isJointWithinLimit,
} from "@/core/robot";
import { motorTemp, thermalTone } from "@/core/robot/motorValues";
import { fmt, sameSensorFrame } from "@/lib";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { G1Model } from "@/features/pose/scene";
import { SCENE_UP, SCENE_TARGET } from "@/features/pose/scene/lib/sceneConstants";

const JOINT_LINKS = [
  "left_hip_pitch_link", "left_hip_roll_link", "left_hip_yaw_link", "left_knee_link", "left_ankle_pitch_link", "left_ankle_roll_link",
  "right_hip_pitch_link", "right_hip_roll_link", "right_hip_yaw_link", "right_knee_link", "right_ankle_pitch_link", "right_ankle_roll_link",
  "waist_yaw_link", "waist_roll_link", "torso_link",
  "left_shoulder_pitch_link", "left_shoulder_roll_link", "left_shoulder_yaw_link", "left_elbow_link", "left_wrist_roll_link", "left_wrist_pitch_link", "left_wrist_yaw_link",
  "right_shoulder_pitch_link", "right_shoulder_roll_link", "right_shoulder_yaw_link", "right_elbow_link", "right_wrist_roll_link", "right_wrist_pitch_link", "right_wrist_yaw_link",
];

// Names emitted by G1Model.onPose for the corresponding URDF links.
const JOINT_FRAME_KEYS = [
  "l_hip_pitch", "l_hip_roll", "l_hip_yaw", "l_knee", "l_ankle_pitch", "l_ankle_roll",
  "r_hip_pitch", "r_hip_roll", "r_hip_yaw", "r_knee", "r_ankle_pitch", "r_ankle_roll",
  "waist_yaw", "waist_roll", "torso",
  "l_shoulder_pitch", "l_shoulder_roll", "l_shoulder_yaw", "l_elbow", "l_wrist_roll", "l_wrist_pitch", "l_wrist_yaw",
  "r_shoulder_pitch", "r_shoulder_roll", "r_shoulder_yaw", "r_elbow", "r_wrist_roll", "r_wrist_pitch", "r_wrist_yaw",
];

const COL_DEFS = [
  { key: "index", labelKey: "dashboard.colIndex", w: "w-10", sticky: "left-0", center: true },
  { key: "joint", labelKey: "dashboard.colJoint", w: "w-32", sticky: "left-10" },
  { key: "mode", labelKey: "dashboard.colMode", w: "w-14", center: true },
  { key: "pos", labelKey: "dashboard.colPos", w: "w-[4.5rem]", center: true },
  { key: "vel", labelKey: "dashboard.colVel", w: "w-[4.5rem]", center: true },
  { key: "tau", labelKey: "dashboard.colTau", w: "w-[4.5rem]", center: true },
  { key: "temp", labelKey: "dashboard.colTemp", w: "w-[5rem]", center: true },
  { key: "vol", labelKey: "dashboard.colVol", w: "w-14", center: true },
  { key: "state", labelKey: "dashboard.colState", w: "w-16", center: true },
];

const STICKY_HEAD = "sticky top-0 z-20 bg-background";
const STICKY_CELL = "sticky z-10 bg-background";

const PREVIEW_W = 360;
const PREVIEW_H = 520;
const GAP = 12;

function framePosition(frame) {
  if (Array.isArray(frame)) return frame;
  return frame?.pos || null;
}

function FocusCamera({ focusKey, focusToken, enabled, positionsRef, controlsRef }) {
  const { camera } = useThree();
  const goalTarget = useRef(new THREE.Vector3(...SCENE_TARGET));
  const goalPosition = useRef(new THREE.Vector3());
  const lastToken = useRef(null);
  const active = useRef(false);
  const startedAt = useRef(0);

  useFrame((_, delta) => {
    const controls = controlsRef.current;
    if (!enabled) {
      active.current = false;
      return;
    }
    const point = framePosition(positionsRef.current?.[focusKey]);
    if (!controls || !point || point.length < 3) return;

    if (lastToken.current !== focusToken) {
      goalTarget.current.set(point[0], point[1], point[2]);
      // Start from a direct front view, centered on the hovered joint, and
      // move close enough for the selected part to be readable. OrbitControls
      // remains fully manual after this short framing transition.
      const viewOffset = new THREE.Vector3(2.45, 0, 0);
      goalPosition.current.copy(goalTarget.current).add(viewOffset);
      lastToken.current = focusToken;
      startedAt.current = performance.now();
      active.current = true;
    }

    // Focus only during the initial hover transition. Afterwards OrbitControls
    // is fully manual and the camera no longer follows live joint movement.
    if (!active.current) return;

    const alpha = 1 - Math.exp(-8 * Math.min(delta, 0.05));
    controls.target.lerp(goalTarget.current, alpha);
    camera.position.lerp(goalPosition.current, alpha);
    controls.update();
    if (performance.now() - startedAt.current > 650) active.current = false;
  });

  return null;
}

function clampPreviewPosition(anchorRect) {
  if (typeof window === "undefined") {
    return { top: 0, left: 0 };
  }
  const vw = window.innerWidth;
  const vh = window.innerHeight;

  // Prefer right of row; flip left if overflow.
  let left = anchorRect.right + GAP;
  if (left + PREVIEW_W > vw - 8) {
    left = anchorRect.left - PREVIEW_W - GAP;
  }
  left = Math.max(8, Math.min(left, vw - PREVIEW_W - 8));

  let top = anchorRect.top + anchorRect.height / 2 - PREVIEW_H / 2;
  top = Math.max(8, Math.min(top, vh - PREVIEW_H - 8));

  return { top, left };
}

function FullRobotPreview({ index, focusToken, focusEnabled, data, onInteractStart, onInteractEnd }) {
  const safeIndex = Number.isInteger(index) ? index : 0;
  const linkName = JOINT_LINKS[safeIndex];
  const frameKey = JOINT_FRAME_KEYS[safeIndex];
  const positionsRef = useRef({});
  const controlsRef = useRef(null);
  const handlePose = useCallback((frames) => {
    positionsRef.current = frames || {};
  }, []);
  return (
    <div
      className="overflow-hidden rounded-lg bg-background shadow-2xl ring-1 ring-foreground/10"
      onPointerDownCapture={() => onInteractStart?.()}
      onPointerUpCapture={() => onInteractEnd?.()}
      onPointerCancelCapture={() => onInteractEnd?.()}
    >
      <div className="border-b bg-muted/50 px-3 py-2">
        <p className="text-xs font-semibold">G1 29-DOF · {safeIndex} · {JOINT_NAMES[safeIndex]}</p>
        <p className="mt-0.5 font-mono text-[10px] text-primary">{linkName}</p>
      </div>
      <div className="h-[420px] w-[360px] touch-none bg-[#f7f7f8]" style={{ cursor: "grab" }}>
        <Canvas
          dpr={[1, 1.5]}
          camera={{ position: [2.2, 2.0, 1.0], up: SCENE_UP, fov: 40, near: 0.06, far: 45 }}
          gl={{ antialias: true, alpha: false }}
          onCreated={({ gl, camera, scene }) => {
            gl.setClearColor("#f7f7f8", 1);
            scene.up.set(...SCENE_UP);
            camera.up.set(...SCENE_UP);
            camera.lookAt(...SCENE_TARGET);
          }}
        >
          <ambientLight intensity={1.1} color="#e8ecf0" />
          <directionalLight position={[4, 5, 7]} intensity={1.8} />
          <directionalLight position={[-4, -2, 5]} intensity={0.7} />
          <G1Model
            pos={data.pos || []}
            rpy={data.rpy || [0, 0, 0]}
            visible
            edges
            selectedPart={linkName}
            onPose={handlePose}
            bodyColor="#5c6b7f"
            darkColor="#2a3444"
            edgeColor="#1a2436"
          />
          <OrbitControls
            ref={controlsRef}
            makeDefault
            target={SCENE_TARGET}
            up={SCENE_UP}
            enableRotate
            enableZoom
            enablePan
            enableDamping
            dampingFactor={0.08}
            rotateSpeed={0.8}
            zoomSpeed={0.8}
            panSpeed={0.7}
            minDistance={0.8}
            maxDistance={8}
            minPolarAngle={0.12}
            maxPolarAngle={Math.PI - 0.12}
          />
          <FocusCamera
            focusKey={frameKey}
            focusToken={focusToken}
            enabled={focusEnabled}
            positionsRef={positionsRef}
            controlsRef={controlsRef}
          />
        </Canvas>
      </div>
      <p className="px-3 py-1.5 text-[10px] text-muted-foreground">
        Toàn bộ robot · bộ phận đang hover được tô sáng
      </p>
    </div>
  );
}

function MotorTable({ data }) {
  const { t } = useI18n();
  const pos = data.pos || [];
  const vel = data.vel || [];
  const tau = data.tau_est || [];
  const mode = data.mode || [];
  const vol = data.vol || [];
  const ms = data.motorstate || [];
  const temp = data.temperature || [];
  const n = Math.max(pos.length, mode.length);
  const cols = COL_DEFS.map((c) => ({ ...c, label: t(c.labelKey) }));

  const [hover, setHover] = useState(null); // { index, top, left, token }
  const focusTokenRef = useRef(0);
  // Mount the viewer lazily on the first hover, then keep the Canvas/model
  // alive so moving between rows only changes the highlight, not the model.
  const [previewReady, setPreviewReady] = useState(false);
  const leaveTimer = useRef(null);
  const interactingRef = useRef(false);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  const clearLeaveTimer = useCallback(() => {
    if (leaveTimer.current != null) {
      clearTimeout(leaveTimer.current);
      leaveTimer.current = null;
    }
  }, []);

  const handleRowEnter = useCallback(
    (index, event) => {
      clearLeaveTimer();
      setPreviewReady(true);
      const rect = event.currentTarget.getBoundingClientRect();
      const { top, left } = clampPreviewPosition(rect);
      setHover({ index, top, left, token: ++focusTokenRef.current });
    },
    [clearLeaveTimer],
  );

  const handleRowLeave = useCallback(() => {
    if (interactingRef.current) return;
    clearLeaveTimer();
    // Small delay so cursor can move into the preview card without flicker.
    leaveTimer.current = setTimeout(() => {
      if (!interactingRef.current) setHover(null);
    }, 160);
  }, [clearLeaveTimer]);

  const handlePreviewEnter = useCallback(() => {
    clearLeaveTimer();
  }, [clearLeaveTimer]);

  const handlePreviewLeave = useCallback(() => {
    if (interactingRef.current) return;
    clearLeaveTimer();
    setHover(null);
  }, [clearLeaveTimer]);

  const handleInteractStart = useCallback(() => {
    interactingRef.current = true;
    clearLeaveTimer();
  }, [clearLeaveTimer]);

  const handleInteractEnd = useCallback(() => {
    interactingRef.current = false;
  }, []);

  // Release interaction lock if pointer ends outside the card.
  useEffect(() => {
    const onUp = () => {
      interactingRef.current = false;
    };
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, []);

  useEffect(() => () => clearLeaveTimer(), [clearLeaveTimer]);

  return (
    <SectionCard
      title={t("dashboard.dataTable")}
      description={t("dashboard.dataTableDesc", { n })}
      noPadding
    >
      <div className="motor-table-scroll custom-scroll max-h-[480px] overflow-auto rounded-md bg-muted/30">
        <Table className="motor-table min-w-[640px] table-fixed">
          <colgroup>
            <col className="w-10" />
            <col className="w-32" />
            <col className="w-14" />
            <col className="w-[4.5rem]" />
            <col className="w-[4.5rem]" />
            <col className="w-[4.5rem]" />
            <col className="w-[5rem]" />
            <col className="w-14" />
            <col className="w-16" />
          </colgroup>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {cols.map(({ key, label, w, sticky, center }) => (
                <TableHead
                  key={key}
                  className={cn(
                    STICKY_HEAD,
                    w,
                    "font-semibold tracking-tight text-foreground/80",
                    center ? "text-center" : "text-left",
                    sticky && cn(STICKY_CELL, sticky, "z-30"),
                  )}
                >
                  {label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {Array.from({ length: n }, (_, i) => {
              const temps = temp[i] || [];
              const tstr = temps.length ? temps.join("/") : "--";
              const v = vel[i] || 0;
              const isHover = hover?.index === i;

              return (
                <TableRow
                  key={i}
                  className={cn(
                    "cursor-default border-0 transition-colors hover:bg-muted/50",
                    isHover && "bg-muted/50",
                  )}
                  onMouseEnter={(e) => handleRowEnter(i, e)}
                  onMouseLeave={handleRowLeave}
                >
                  <TableCell
                    className={cn(
                      STICKY_CELL,
                      "left-0 text-center text-muted-foreground",
                      isHover && "bg-muted/50",
                    )}
                  >
                    {i}
                  </TableCell>
                  <TableCell
                    className={cn(
                      STICKY_CELL,
                      "left-10 truncate text-left text-xs",
                      isHover && "bg-muted/50",
                    )}
                    title={`${JOINT_SDK_NAMES[i] || JOINT_NAMES[i]} · ${formatJointLimit(i, 3)}`}
                  >
                    {JOINT_NAMES[i] || ""}
                  </TableCell>
                  <TableCell className="text-center font-mono-tabular text-xs text-muted-foreground">
                    {mode[i] ?? "--"}
                  </TableCell>
                  <TableCell
                    className={cn(
                      "text-center font-mono-tabular text-xs",
                      !isJointWithinLimit(i, pos[i]) && "text-destructive",
                    )}
                    title={`${JOINT_SDK_NAMES[i] || JOINT_NAMES[i]} · ${t("dashboard.limit")} ${formatJointLimit(i, 3)}`}
                  >
                    {fmt(pos[i])}
                  </TableCell>
                  <TableCell
                    className={cn(
                      "text-center font-mono-tabular text-xs",
                      v < -0.01 && "text-destructive",
                    )}
                  >
                    {fmt(v)}
                  </TableCell>
                  <TableCell className="text-center font-mono-tabular text-xs">
                    {fmt(tau[i])}
                  </TableCell>
                  <TableCell
                    className={cn(
                      "text-center font-mono-tabular text-xs",
                      thermalTone(motorTemp(temp, i)),
                    )}
                  >
                    {tstr}
                  </TableCell>
                  <TableCell className="text-center font-mono-tabular text-xs">
                    {fmt(vol[i], 1)}
                  </TableCell>
                  <TableCell className="text-center text-xs text-muted-foreground">
                    {ms[i] ?? "--"}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>

      {mounted &&
        previewReady &&
        createPortal(
          <div
            className={cn("fixed z-[100]", hover ? "pointer-events-auto" : "pointer-events-none")}
            style={{
              top: hover?.top ?? 8,
              left: hover?.left ?? 8,
              visibility: hover ? "visible" : "hidden",
            }}
            onMouseEnter={handlePreviewEnter}
            onMouseLeave={handlePreviewLeave}
          >
            <FullRobotPreview
              index={hover?.index}
              focusToken={hover?.token}
              focusEnabled={Boolean(hover)}
              data={data}
              onInteractStart={handleInteractStart}
              onInteractEnd={handleInteractEnd}
            />
          </div>,
          document.body,
        )}
    </SectionCard>
  );
}

// 29 dòng × 9 ô: render tối đa 10Hz thay vì theo tần số stream (~50Hz).
// Hover/preview là state nội bộ nên vẫn phản hồi tức thì.
export default memo(MotorTable, sameSensorFrame());
