"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import URDFLoader from "urdf-loader";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { Html } from "@react-three/drei";
import { isDarkLink } from "../lib/partGroups";
import { ROBOT_BASE_HEIGHT, MODEL_MESH_OFFSET, NECK_BIAS } from "../lib/coords";

// ===== CONSTANTS =====

// Official Unitree G1 EDU 29-DOF URDF (self-hosted)
const URDF_URL = "/models/g1/g1_29dof.urdf";

// URDF joint order exactly matches data.pos[0..28]
const URDF_JOINTS = [
  "left_hip_pitch_joint", "left_hip_roll_joint", "left_hip_yaw_joint",
  "left_knee_joint", "left_ankle_pitch_joint", "left_ankle_roll_joint",
  "right_hip_pitch_joint", "right_hip_roll_joint", "right_hip_yaw_joint",
  "right_knee_joint", "right_ankle_pitch_joint", "right_ankle_roll_joint",
  "waist_yaw_joint", "waist_roll_joint", "waist_pitch_joint",
  "left_shoulder_pitch_joint", "left_shoulder_roll_joint", "left_shoulder_yaw_joint",
  "left_elbow_joint", "left_wrist_roll_joint", "left_wrist_pitch_joint", "left_wrist_yaw_joint",
  "right_shoulder_pitch_joint", "right_shoulder_roll_joint", "right_shoulder_yaw_joint",
  "right_elbow_joint", "right_wrist_roll_joint", "right_wrist_pitch_joint", "right_wrist_yaw_joint",
];

// FRAME_MAP: Maps skeleton bone/joint names to URDF joint or link for accurate positions.
// Prefer JOINT frames when available — this gives the actual rotation axis / motor center.
// Head gets extra local offset using world quat (for mesh visual center).
// Feet are synthesized. This makes the skeleton overlay the real kinematic chain exactly.
const FRAME_MAP = {
  // Base / waist (use joints for rotation centers where revolute)
  pelvis: { type: "link", name: "pelvis" },
  waist_yaw: { type: "joint", name: "waist_yaw_joint" },
  waist_roll: { type: "joint", name: "waist_roll_joint" },
  // waist_pitch joint leads directly to torso
  torso: { type: "joint", name: "waist_pitch_joint" }, // or fallback link below
  torso_link: { type: "link", name: "torso_link" },
  head: { type: "link", name: "head_link" },
  mid360: { type: "link", name: "mid360_link" },
  d435: { type: "link", name: "d435_link" },

  // Left leg — use the joint objects for centers
  l_hip_pitch: { type: "joint", name: "left_hip_pitch_joint" },
  l_hip_roll: { type: "joint", name: "left_hip_roll_joint" },
  l_hip_yaw: { type: "joint", name: "left_hip_yaw_joint" },
  l_knee: { type: "joint", name: "left_knee_joint" },
  l_ankle_pitch: { type: "joint", name: "left_ankle_pitch_joint" },
  l_ankle_roll: { type: "joint", name: "left_ankle_roll_joint" },

  // Right leg
  r_hip_pitch: { type: "joint", name: "right_hip_pitch_joint" },
  r_hip_roll: { type: "joint", name: "right_hip_roll_joint" },
  r_hip_yaw: { type: "joint", name: "right_hip_yaw_joint" },
  r_knee: { type: "joint", name: "right_knee_joint" },
  r_ankle_pitch: { type: "joint", name: "right_ankle_pitch_joint" },
  r_ankle_roll: { type: "joint", name: "right_ankle_roll_joint" },

  // Left arm
  l_shoulder_pitch: { type: "joint", name: "left_shoulder_pitch_joint" },
  l_shoulder_roll: { type: "joint", name: "left_shoulder_roll_joint" },
  l_shoulder_yaw: { type: "joint", name: "left_shoulder_yaw_joint" },
  l_elbow: { type: "joint", name: "left_elbow_joint" },
  l_wrist_roll: { type: "joint", name: "left_wrist_roll_joint" },
  l_wrist_pitch: { type: "joint", name: "left_wrist_pitch_joint" },
  l_wrist_yaw: { type: "joint", name: "left_wrist_yaw_joint" },
  l_hand: { type: "link", name: "left_rubber_hand" },

  // Right arm
  r_shoulder_pitch: { type: "joint", name: "right_shoulder_pitch_joint" },
  r_shoulder_roll: { type: "joint", name: "right_shoulder_roll_joint" },
  r_shoulder_yaw: { type: "joint", name: "right_shoulder_yaw_joint" },
  r_elbow: { type: "joint", name: "right_elbow_joint" },
  r_wrist_roll: { type: "joint", name: "right_wrist_roll_joint" },
  r_wrist_pitch: { type: "joint", name: "right_wrist_pitch_joint" },
  r_wrist_yaw: { type: "joint", name: "right_wrist_yaw_joint" },
  r_hand: { type: "link", name: "right_rubber_hand" },

  // Feet (synthesized after reading ankle, for complete leg chain)
  l_foot: { type: "link", name: "left_ankle_roll_link" },
  r_foot: { type: "link", name: "right_ankle_roll_link" },
};

// Fallback link names (used if a joint object is not present for a frame)
const LINK_FALLBACK = {
  torso: "torso_link",
  pelvis: "pelvis",
  head: "head_link",
  l_hand: "left_rubber_hand",
  r_hand: "right_rubber_hand",
};

const _tmp = new THREE.Vector3();
const _frameQuat = new THREE.Quaternion(); // world rotation for joint axis overlays
const POSE_EMIT_MS = 66; // ~15 Hz — enough for skeleton overlay, saves React work

// ===== SCENE COORDINATE SETUP =====

// Edge overlay style
// Lower threshold → more silhouette edges on rounded STL (50° was nearly invisible).
const EDGE_ANGLE_THRESHOLD = 22;
const EDGE_BASE_OPACITY = 0.78;

// ============================================================
// === MESH VISUAL OFFSETS (to align STL visuals to correct skeleton) ===
// Philosophy: skeleton positions (raw URDF joint/link centers from onPose / exact FK)
// are the source of truth. Shift only the visual meshes (STL) to fit the skeleton.
// Do NOT tweak skeleton positions to "fit" the mesh.
// ============================================================

// Native coordinates (no ROS remap).
// Lift position + rpy quat + updateMatrixWorld.
// getWorldPosition() values go directly to skeleton (and match FK now).

const AXIS_X = new THREE.Vector3(1, 0, 0);
const AXIS_Y = new THREE.Vector3(0, 1, 0);
const AXIS_Z = new THREE.Vector3(0, 0, 1);

// === CÁC OFFSET RESET VỀ 0 ===

const MESH_HEIGHT_BIAS = 0;
const MANUAL_OFFSET_X = 0;
const MANUAL_OFFSET_Y = 0;

// Shift mesh visuals (STL geometry) relative to their kinematic frames (joints/links)
// to make the rendered robot body align with the correct skeleton positions (if still needed).
const MESH_VISUAL_OFFSET = [0, 0, 0]; // set e.g. [-1,0,0] if mesh body is offset from skeleton after ROS removal.
const MESH_ROTATION_Y = Math.PI; // 180 around up to fix reversed mesh direction ("ngược trục") while keeping joint positions correct.

// Đế chân nằm dưới tâm cổ chân ~0.03 m (từ collision URDF) — dùng để hạ model
// xuống sàn. Điểm skeleton bàn chân KHÔNG bù tay nữa mà lấy thẳng từ mesh render.
const FOOT_DOWN = 0.03;

// MODEL_MESH_OFFSET (from coords.js) is currently [0,0,0].
// The application code safely skips when zero.
// ===== HELPERS =====

/** Safe number coercion. Prevents NaN/Inf from breaking Three.js math. */
const fin = (v) => (typeof v === "number" && isFinite(v) ? v : 0);

/**
 * Convert IMU roll/pitch/yaw to Three.js Quaternion.
 * Rotation order matches the FK implementation.
 */
function rpyQuat(rpy) {
  const q = new THREE.Quaternion().setFromAxisAngle(AXIS_Z, fin(rpy?.[2]));
  q.multiply(new THREE.Quaternion().setFromAxisAngle(AXIS_Y, fin(rpy?.[1])));
  q.multiply(new THREE.Quaternion().setFromAxisAngle(AXIS_X, fin(rpy?.[0])));
  return q;
}

/**
 * G1Model
 *
 * PURPOSE:
 *   Renders the realistic G1 29-DOF robot mesh using URDF + STL files.
 *   Drives joints from live sensor data and emits world positions via onPose.
 *
 * PROPS:
 *   pos         - Array of 29 joint angles
 *   rpy         - IMU orientation [roll, pitch, yaw]
 *   onPose      - Callback receiving world-space link positions
 *
 * KEY FIX:
 *   Uses reference stability + refs to avoid unnecessary heavy Three.js work.
 */
export default function G1Model({
  pos, rpy, visible = true, edges = true,
  bodyColor = "#eceff4", darkColor = "#23272e", edgeColor = "#0d1014",
  onPose, onError, emitQuaternions = false,
  // Part picker: per-link colour overrides, the currently selected link, and
  // callbacks to report the loaded links / a click-selected link.
  partColors = null, selectedPart = null, onSelectPart, onHoverPart, onParts,
}) {
  const [robot, setRobot] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [baseHeight, setBaseHeight] = useState(ROBOT_BASE_HEIGHT);
  const baseHeightRef = useRef(ROBOT_BASE_HEIGHT);
  // Horizontal corrections (computed at load from foot positions - native URDF frame)
  // to center the model at X=0, Y=0 in scene
  const [modelPosX, setModelPosX] = useState(0);
  const [modelPosY, setModelPosY] = useState(0);
  const modelPosXRef = useRef(0);
  const modelPosYRef = useRef(0);
  const linkMatsRef = useRef(null); // { [linkName]: MeshStandardMaterial }
  const edgeMatRef = useRef(null);
  const edgeSegsRef = useRef([]);
  // All loaded STL meshes (populated in manager.onLoad below) — read by
  // syncLayerVisibility() to toggle mesh.visible for the "Hiện mô hình"
  // layer. Restored 2026-08-25: a prior cleanup pass removed this ref's
  // declaration and its assignment below the mesh-collection loop while
  // leaving the read site, crashing the whole 3D view with a ReferenceError
  // the moment G1Model's STL loader finished (manager.onLoad).
  const bodyMeshesRef = useRef([]);
  const liftRef = useRef(null);     // centering (X/Y) + height (Z) corrections
  const orientRef = useRef(null);   // rpy quaternion only (no position)

  // ===== LIVE VALUE REFS =====
  // Store latest values so the drive effect can read current data
  // without depending on changing prop references.
  const posRef = useRef(null);
  const rpyRef = useRef(null);

  // ===== lastPoseRef =====
  // Used for cheap comparison before running heavy matrix operations.
  const lastPoseRef = useRef({ pos: null, rpy: null, mx: 0, my: 0, bh: ROBOT_BASE_HEIGHT });

  const { invalidate } = useThree();
  const invalidateRef = useRef(invalidate);
  invalidateRef.current = invalidate;

  // Keep latest callbacks in refs so the one-shot load effect ([] deps) never
  // captures a stale closure.
  const onPartsRef = useRef(onParts);
  onPartsRef.current = onParts;
  const onSelectPartRef = useRef(onSelectPart);
  onSelectPartRef.current = onSelectPart;
  const onHoverPartRef = useRef(onHoverPart);
  onHoverPartRef.current = onHoverPart;
  const hoveredLinkRef = useRef(null);
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const onPoseRef = useRef(onPose);
  onPoseRef.current = onPose;
  const emitQuatsRef = useRef(emitQuaternions);
  emitQuatsRef.current = emitQuaternions;
  const lastEmitAtRef = useRef(0);
  const poseDirtyRef = useRef(true);

  // Write the (possibly stabilized) props into our refs on every render.
  // This is the bridge that lets the drive effect below read fresh data
  // without listing `pos` and `rpy` in its dependency array.
  posRef.current = pos;
  rpyRef.current = rpy;
  poseDirtyRef.current = true;

  const visibleRef = useRef(visible);
  const edgesRef = useRef(edges);
  visibleRef.current = visible;
  edgesRef.current = edges;

  // Faces (material) and edges (LineSegments) toggle independently.
  // Mesh nodes stay in the scene when either layer is on so outlines survive "Hiện mô hình" off.
  const syncLayerVisibility = useCallback(() => {
    const showFaces = visibleRef.current;
    const showEdges = edgesRef.current;
    const showMeshNode = showFaces || showEdges;

    const linkMats = linkMatsRef.current;
    if (linkMats) {
      for (const link in linkMats) {
        linkMats[link].visible = showFaces;
      }
    }

    for (const mesh of bodyMeshesRef.current) {
      mesh.visible = showMeshNode;
    }

    for (const seg of edgeSegsRef.current) {
      seg.visible = showEdges && showMeshNode;
    }
  }, []);

  const resolveLinkName = useCallback((object) => {
    let o = object;
    let link = o?.userData?.linkName;
    while (!link && o) { o = o.parent; link = o?.userData?.linkName; }
    return link || null;
  }, []);

  // Click a mesh -> resolve its URDF link -> report it as selected.
  const handleClick = useCallback((e) => {
    e.stopPropagation();
    const link = resolveLinkName(e.object);
    if (link) onSelectPartRef.current?.(link);
  }, [resolveLinkName]);

  const handlePointerMove = useCallback((e) => {
    const linkName = resolveLinkName(e.object);
    if (!linkName || hoveredLinkRef.current === linkName) return;
    hoveredLinkRef.current = linkName;
    onHoverPartRef.current?.({
      linkName,
      point: e.point ? [e.point.x, e.point.y, e.point.z] : null,
      screen: e.sourceEvent
        ? [e.sourceEvent.clientX, e.sourceEvent.clientY]
        : null,
    });
  }, [resolveLinkName]);

  const handlePointerOut = useCallback(() => {
    if (!hoveredLinkRef.current) return;
    hoveredLinkRef.current = null;
    onHoverPartRef.current?.(null);
  }, []);

  // Load URDF + meshes once, with a dedicated manager so we know when the
  // geometry has actually finished loading.
  useEffect(() => {
    let cancelled = false;
    let loaded = null;

    // Lambert: reliable on embedded GPUs (Tegra/Jetson) without env-map dependency.
    const body = new THREE.MeshLambertMaterial({
      color: "#d8dee9",
      emissive: "#000000",
      emissiveIntensity: 0,
      side: THREE.DoubleSide,
    });
    const dark = new THREE.MeshLambertMaterial({
      color: "#2e3440",
      emissive: "#000000",
      emissiveIntensity: 0,
      side: THREE.DoubleSide,
    });
    const linkMats = {}; // linkName -> material clone (per-part recolouring)

    const manager = new THREE.LoadingManager();
    const loader = new URDFLoader(manager);
    loader.loadMeshCb = (path, mgr, _material, done) => {
      new STLLoader(mgr).load(
        path,
        (geometry) => {
          if (cancelled) {
            geometry.dispose();
            return;
          }
          const mesh = new THREE.Mesh(geometry, body);
          // Fix reversed mesh orientation relative to joints (skeleton correct but mesh "ngược trục")
          // 180 deg around Y (up) to reverse forward/back without moving joint centers.
          mesh.rotation.y = MESH_ROTATION_Y;
          mesh.castShadow = false;
          mesh.receiveShadow = false;
          done(mesh);
        },
        null,
        (err) => {
          if (!cancelled) {
            const msg = String(err?.message || path);
            setLoadError(msg);
            console.error('[G1Model] STL load failed:', path, err);
            onErrorRef.current?.(msg);
          }
          done(null, err);
        },
      );
    };

    loader.load(
      URDF_URL,
      (result) => { loaded = result; },
      undefined,
      (err) => {
        if (!cancelled) {
          const msg = String(err?.message || 'URDF load failed');
          setLoadError(msg);
          console.error('[G1Model] URDF load failed:', err);
          onErrorRef.current?.(msg);
        }
      }
    );

    // Crisp CAD-style hard edges (learned from drei <Edges>). EdgesGeometry merges
    // coincident verts and keeps only edges sharper than the threshold, so detailed
    // STL doesn't turn into facet noise.
    const edgeMat = new THREE.LineBasicMaterial({
      color: "#0d1014",
      transparent: true,
      opacity: EDGE_BASE_OPACITY,
      depthWrite: false,
      depthTest: true,
    });
    edgeMatRef.current = edgeMat;
    const edgeSegs = [];

    manager.onLoad = () => {
      if (cancelled || !loaded) return;
      // Collect meshes first (don't mutate the tree mid-traverse).
      const meshes = [];
      loaded.traverse((c) => c.isMesh && !c.userData?.isEdge && meshes.push(c));
      if (!meshes.length) {
        const msg = "URDF loaded but no STL meshes found";
        setLoadError(msg);
        onErrorRef.current?.(msg);
        return;
      }
      const linkOrder = []; // unique link names in load order (for the tree)
      for (const c of meshes) {
        let p = c;
        let linkName = "";
        while (p) {
          if (p.isURDFLink) { linkName = p.urdfName || ""; break; }
          p = p.parent;
        }
        // One material clone per link so each part recolours independently.
        if (!linkMats[linkName]) {
          linkMats[linkName] = (isDarkLink(linkName) ? dark : body).clone();
          linkOrder.push(linkName);
        }
        c.material = linkMats[linkName];
        c.userData.linkName = linkName; // for click hit-testing
        c.castShadow = false;
        c.receiveShadow = false;
        c.frustumCulled = false;

        // Apply MODEL_MESH_OFFSET if non-zero (currently reset to [0,0,0] for pure URDF positions).
        // When non-zero: moves only mesh visuals inside their link frames (skeleton stays at joint centers).
        if (MODEL_MESH_OFFSET && (MODEL_MESH_OFFSET[0] || MODEL_MESH_OFFSET[1] || MODEL_MESH_OFFSET[2])) {
          c.position.set(MODEL_MESH_OFFSET[0], MODEL_MESH_OFFSET[1], MODEL_MESH_OFFSET[2]);
        }

        // Apply MESH_VISUAL_OFFSET (if non-zero) to shift STL visuals only.
        // Skeleton uses raw frames; this moves mesh to skeleton if needed.
        if (MESH_VISUAL_OFFSET && (MESH_VISUAL_OFFSET[0] || MESH_VISUAL_OFFSET[1] || MESH_VISUAL_OFFSET[2])) {
          c.position.x += MESH_VISUAL_OFFSET[0];
          c.position.y += MESH_VISUAL_OFFSET[1];
          c.position.z += MESH_VISUAL_OFFSET[2];
        }

        // Higher threshold => only genuinely sharp creases survive, so the
        // rounded STL shells don't dissolve into facet noise.
        const seg = new THREE.LineSegments(
          new THREE.EdgesGeometry(c.geometry, EDGE_ANGLE_THRESHOLD),
          edgeMat,
        );
        seg.userData.isEdge = true;
        seg.raycast = () => {}; // don't block hover/picking
        seg.frustumCulled = false;
        seg.visible = edgesRef.current;
        seg.renderOrder = 2;
        c.add(seg);
        edgeSegs.push(seg);
      }
      edgeSegsRef.current = edgeSegs;
      bodyMeshesRef.current = meshes;
      linkMatsRef.current = linkMats;
      setRobot(loaded);
      setLoadError(null);
      onErrorRef.current?.(null);
      onPartsRef.current?.(linkOrder);

      // Compute base lift/centering using RAW URDF coordinates (native frame, no remap).
      // FOOT_DOWN helps feet sit near ground.
      try {
        URDF_JOINTS.forEach((jn) => loaded.setJointValue(jn, 0));
        loaded.updateMatrixWorld(true);
        const footLinks = ["left_ankle_roll_link", "right_ankle_roll_link"];
        let minAnkleZ = Infinity;
        for (const ln of footLinks) {
          const link = loaded.links?.[ln];
          if (link) {
            const wp = new THREE.Vector3();
            link.getWorldPosition(wp);
            if (isFinite(wp.z)) minAnkleZ = Math.min(minAnkleZ, wp.z);
          }
        }
        if (isFinite(minAnkleZ) && minAnkleZ !== Infinity) {
          const bh = -minAnkleZ + FOOT_DOWN;
          setBaseHeight(bh);
          baseHeightRef.current = bh;
        } else {
          const box = new THREE.Box3().setFromObject(loaded);
          if (isFinite(box.min.z)) {
            const bh = -box.min.z + FOOT_DOWN;
            setBaseHeight(bh);
            baseHeightRef.current = bh;
          }
        }

        // Auto horizontal centering: bring average foot position to 0 (X and Y).
        // Since ROS remap removed, we use direct model coordinates (native URDF frame now in scene).
        try {
          let sumX = 0, sumY = 0, n = 0;
          for (const ln of footLinks) {
            const link = loaded.links?.[ln];
            if (link) {
              const wp = new THREE.Vector3();
              link.getWorldPosition(wp);
              sumX += wp.x;
              sumY += wp.y;
              n++;
            }
          }
          if (n > 0) {
            const avgX = sumX / n;
            const avgY = sumY / n;
            const mx = -avgX;
            const my = -avgY;
            setModelPosX(mx);
            setModelPosY(my);
            modelPosXRef.current = mx;
            modelPosYRef.current = my;
          }
        } catch (e) {
          setModelPosX(0);
          setModelPosY(0);
          modelPosXRef.current = 0;
          modelPosYRef.current = 0;
        }
      } catch (e) {
        const box = new THREE.Box3().setFromObject(loaded);
        if (isFinite(box.min.z)) {
          const bh = -box.min.z + FOOT_DOWN;
          setBaseHeight(bh);
          baseHeightRef.current = bh;
        }
        modelPosXRef.current = 0;
        modelPosYRef.current = 0;
      }

      loaded.visible = true;
      loaded.traverse((c) => {
        if (c.isURDFLink || c.isURDFJoint || c.type === "URDFLink" || c.type === "URDFJoint") {
          c.visible = true;
        }
      });
      for (const c of meshes) {
        c.visible = visibleRef.current || edgesRef.current;
        c.frustumCulled = false;
      }
      Object.values(linkMats).forEach((m) => {
        m.visible = visibleRef.current;
        m.opacity = 1;
        m.transparent = false;
        m.depthWrite = true;
        m.needsUpdate = true;
      });
      syncLayerVisibility();
      invalidateRef.current();
    };

    manager.onError = (url) => {
      if (!cancelled) {
        const msg = String(url);
        setLoadError(msg);
        console.error('[G1Model] LoadingManager error:', url);
        onErrorRef.current?.(msg);
      }
    };

    return () => {
      cancelled = true;
      edgeSegs.forEach((s) => s.geometry?.dispose?.());
      edgeMat.dispose();
      Object.values(linkMats).forEach((m) => m.dispose?.());
      if (loaded) {
        loaded.traverse((c) => {
          if (!c.isMesh || c.userData?.isEdge) return;
          c.geometry?.dispose?.();
        });
      }
    };
  }, [syncLayerVisibility]);

  // Schedule a render when live joint data changes (demand frameloop).
  useEffect(() => {
    if (robot && (pos || rpy)) invalidate();
  }, [robot, pos, rpy, invalidate]);

  // ===== JOINT + POSE DRIVING (useFrame) =====
  //
  // Runs inside the render loop instead of a React effect keyed on pos/rpy.
  // Emits skeleton poses at ~15 Hz to avoid re-rendering the whole viewer each frame.
  useFrame(() => {
    if (!robot || !poseDirtyRef.current) return;

    const posArr = Array.isArray(posRef.current) ? posRef.current : null;
    const rpyArr = Array.isArray(rpyRef.current) ? rpyRef.current : null;

    const last = lastPoseRef.current;
    const posSame = posArr === last.pos ||
      (posArr && last.pos && posArr.length === last.pos.length && posArr.every((v, i) => v === last.pos[i]));
    const rpySame = rpyArr === last.rpy ||
      (rpyArr && last.rpy && rpyArr.length === last.rpy.length && rpyArr.every((v, i) => v === last.rpy[i]));
    const baseSame = baseHeightRef.current === last.bh;
    const offsetSame = modelPosXRef.current === last.mx && modelPosYRef.current === last.my;

    if (posSame && rpySame && offsetSame && baseSame) {
      poseDirtyRef.current = false;
      return;
    }

    lastPoseRef.current = {
      pos: posArr ? [...posArr] : null,
      rpy: rpyArr ? [...rpyArr] : null,
      mx: modelPosXRef.current,
      my: modelPosYRef.current,
      bh: baseHeightRef.current,
    };
    poseDirtyRef.current = false;

    for (let i = 0; i < URDF_JOINTS.length; i++) {
      robot.setJointValue(URDF_JOINTS[i], fin(posArr ? posArr[i] : 0));
    }

    if (orientRef.current) {
      orientRef.current.quaternion.copy(rpyQuat(rpyRef.current));
    }

    liftRef.current?.updateMatrixWorld(true);

    const emitPose = onPoseRef.current;
    const now = performance.now();
    const shouldEmit = emitPose && now - lastEmitAtRef.current >= POSE_EMIT_MS;
    if (!shouldEmit) {
      invalidate();
      return;
    }
    lastEmitAtRef.current = now;

    const needQuat = emitQuatsRef.current;
    const out = {};
    for (const name in FRAME_MAP) {
      const spec = FRAME_MAP[name];
      let obj = null;

      if (spec.type === "link" && robot.links) {
        obj = robot.links[spec.name];
      } else if (spec.type === "joint" && robot.joints) {
        obj = robot.joints[spec.name];
      }
      if (!obj && robot.links) {
        const fb = LINK_FALLBACK[name] || spec.name;
        obj = robot.links[fb];
      }
      if (obj && typeof obj.getWorldPosition === "function") {
        obj.getWorldPosition(_tmp);
        const wantQuat = needQuat || name === "mid360" || name === "d435";
        if (wantQuat && typeof obj.getWorldQuaternion === "function") {
          obj.getWorldQuaternion(_frameQuat);
          out[name] = {
            pos: [_tmp.x, _tmp.y, _tmp.z],
            quat: [_frameQuat.x, _frameQuat.y, _frameQuat.z, _frameQuat.w],
          };
        } else {
          out[name] = [_tmp.x, _tmp.y, _tmp.z];
        }
      }
    }

    if (out.torso && out.head) {
      const bias = NECK_BIAS;
      const torsoPos = Array.isArray(out.torso) ? out.torso : out.torso.pos;
      const headPos = Array.isArray(out.head) ? out.head : out.head.pos;
      if (torsoPos && headPos) {
        out.neck = [
          torsoPos[0] * (1 - bias) + headPos[0] * bias,
          torsoPos[1] * (1 - bias) + headPos[1] * bias,
          torsoPos[2] * (1 - bias) + headPos[2] * bias,
        ];
      }
    }

    ["l", "r"].forEach((side) => {
      const ankleKey = `${side}_ankle_roll`;
      const footKey = `${side}_foot`;
      if (!out[ankleKey]) return;
      const ankle = out[ankleKey];
      const ap = Array.isArray(ankle) ? ankle : ankle.pos;
      if (!ap) return;
      out[footKey] = needQuat && !Array.isArray(ankle) && ankle.quat
        ? { pos: [ap[0], ap[1], ap[2] - FOOT_DOWN], quat: [...ankle.quat] }
        : [ap[0], ap[1], ap[2] - FOOT_DOWN];
    });

    emitPose(out);
    invalidate();
  });

  useEffect(() => {
    if (robot) {
      poseDirtyRef.current = true;
      invalidate();
    }
  }, [robot, modelPosX, modelPosY, baseHeight, invalidate]);

  // Per-link colour + selection highlight. Mesh faces always fully opaque.
  useEffect(() => {
    const linkMats = linkMatsRef.current;
    if (!linkMats || !robot) return;

    const safeSet = (cObj, val, fallback = "#ffffff") => {
      if (typeof val !== "string" || !val) {
        cObj.set(fallback);
        return;
      }
      try {
        cObj.set(val);
      } catch {
        cObj.set(fallback);
      }
    };

    for (const link in linkMats) {
      const m = linkMats[link];
      const base = partColors?.[link] ?? (isDarkLink(link) ? darkColor : bodyColor);
      safeSet(m.color, base);
      m.visible = visible;
      const hasSelection = Boolean(selectedPart);
      const selectedLink = hasSelection && link === selectedPart;
      const selected = !hasSelection || selectedLink;
      // In the dashboard hover viewer, keep the selected link clear while
      // dimming the rest of the robot so the operator can still zoom out and
      // understand its position in the full body.
      m.opacity = selected ? 1 : 0.24;
      m.transparent = !selected;
      m.depthWrite = selected;
      safeSet(m.emissive, selectedLink ? "#3b82f6" : "#000000");
      m.emissiveIntensity = selectedLink ? 0.55 : 0;
      m.needsUpdate = true;
    }

    robot.visible = true;
    syncLayerVisibility();

    if (edgeMatRef.current) {
      edgeMatRef.current.opacity = EDGE_BASE_OPACITY;
      try { edgeMatRef.current.color.set(edgeColor); } catch { /* noop */ }
      edgeMatRef.current.needsUpdate = true;
    }
    invalidate();
  }, [visible, edges, bodyColor, darkColor, partColors, selectedPart, robot, edgeColor, invalidate, syncLayerVisibility]);

  useEffect(() => {
    if (edgeMatRef.current) {
      try {
        edgeMatRef.current.color.set(edgeColor || '#0d1014');
      } catch {
        edgeMatRef.current.color.set('#0d1014');
      }
      edgeMatRef.current.needsUpdate = true;
    }
    invalidate();
  }, [edgeColor, invalidate]);

  if (!robot) {
    if (loadError) {
      return (
        <Html center style={{ color: '#b91c1c', background: 'rgba(255,255,255,0.9)', padding: '8px 12px', borderRadius: 6, fontSize: 13, fontFamily: 'monospace', boxShadow: '0 2px 8px rgba(0,0,0,0.15)' }}>
          <div style={{fontWeight: 600, marginBottom: 4}}>Failed to load G1 model</div>
          <div>{loadError}</div>
          <div style={{fontSize: 11, marginTop: 6, opacity: 0.7}}>Check Network tab for /models/... 404s and that Flask serves static files.</div>
        </Html>
      );
    }
    return (
      <Html center style={{ color: "#64748b", fontSize: 12, userSelect: "none" }}>
        {typeof document !== "undefined" && document.documentElement.lang === "en" ? "Loading G1 model…" : "Đang tải mô hình G1…"}
      </Html>
    );
  }

  return (
    <group ref={liftRef} position={[modelPosX + MANUAL_OFFSET_X, modelPosY + MANUAL_OFFSET_Y, baseHeight + MESH_HEIGHT_BIAS]}>
      {/* Lift (centering + height) + rpy. Native frame (ROS remap removed). */}
      <group ref={orientRef} quaternion={rpyQuat(rpy)}>
        {/* Mesh faces use material.visible; edges use seg.visible — independent layers. */}
        <primitive
          object={robot}
          onClick={handleClick}
          onPointerMove={onHoverPart ? handlePointerMove : undefined}
          onPointerOut={onHoverPart ? handlePointerOut : undefined}
        />
      </group>
    </group>
  );
}
