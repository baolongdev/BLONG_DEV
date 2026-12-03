"use client";

/**
 * Obstacles3D — Renders bounding boxes around detected obstacles from LiDAR.
 *
 * JSON format from /api/sensors/livox/obstacles:
 *   { obstacles: [{ id, centroid, bbox_min, bbox_max, danger_level, ... }], ... }
 *
 * Renders wireframe bounding boxes color-coded by danger level.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useSequentialPoll } from "@/lib/useSequentialPoll";

const PARENTS = ["torso_link", "torso", "head"];
const POLL_MS = 300;

const DANGER_COLORS = {
  high: new THREE.Color(0.9, 0.15, 0.15),
  medium: new THREE.Color(0.95, 0.6, 0.1),
  low: new THREE.Color(0.2, 0.7, 0.3),
};

const _q = new THREE.Quaternion();
const _m4 = new THREE.Matrix4();

export default function Obstacles3D({ joints, perception, opacity = 0.8 }) {
  const groupRef = useRef(null);
  const boxesRef = useRef([]);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);
  const disconnectedRef = useRef(false);

  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  const opacityRef = useRef(opacity);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);

  // Fetch obstacles
  useSequentialPoll(async (signal) => {
      try {
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/obstacles`,
          { cache: "no-store", signal },
        );
        if (res.status === 204 || !res.ok) {
          disconnectedRef.current = true;
          pendingRef.current = null;
          return;
        }
        const json = await res.json();
        disconnectedRef.current = false;
        pendingRef.current = json;
      } catch (error) {
        if (error?.name !== "AbortError") throw error;
      }
  }, POLL_MS);

  // rAF loop — render bounding boxes
  useEffect(() => {
    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      if (disconnectedRef.current) {
        // Clear boxes
        for (const box of boxesRef.current) {
          groupRef.current?.remove(box);
          box.geometry?.dispose();
          box.material?.dispose();
        }
        boxesRef.current = [];
        return;
      }
      const data = pendingRef.current;
      if (!data) return;
      pendingRef.current = null;

      const mid = perceptionRef.current?.livox_mid360;
      if (!mid?.mount) return;
      const pose = resolveSensorPose(jointsRef.current, "mid360", PARENTS, mid.mount);
      if (!pose) return;

      _q.set(pose.quat[0], pose.quat[1], pose.quat[2], pose.quat[3]);
      _m4.makeRotationFromQuaternion(_q);
      const e = _m4.elements;
      const ox = pose.pos[0], oy = pose.pos[1], oz = pose.pos[2];

      const obstacles = data.obstacles || [];

      // Remove old boxes
      for (const box of boxesRef.current) {
        groupRef.current?.remove(box);
        box.geometry?.dispose();
        box.material?.dispose();
      }
      boxesRef.current = [];

      // Create new boxes
      for (const obs of obstacles) {
        const min = obs.bbox_min;
        const max = obs.bbox_max;
        if (!min || !max) continue;

        const size = new THREE.Vector3(
          max[0] - min[0],
          max[1] - min[1],
          max[2] - min[2],
        );
        const center = new THREE.Vector3(
          (min[0] + max[0]) / 2,
          (min[1] + max[1]) / 2,
          (min[2] + max[2]) / 2,
        );

        // Transform to world space
        const wx = e[0] * center.x + e[4] * center.y + e[8] * center.z + ox;
        const wy = e[1] * center.x + e[5] * center.y + e[9] * center.z + oy;
        const wz = e[2] * center.x + e[6] * center.y + e[10] * center.z + oz;

        // Rotate size by sensor orientation (approximate)
        const absScale = new THREE.Vector3(
          Math.abs(e[0]) * size.x + Math.abs(e[4]) * size.y + Math.abs(e[8]) * size.z,
          Math.abs(e[1]) * size.x + Math.abs(e[5]) * size.y + Math.abs(e[9]) * size.z,
          Math.abs(e[2]) * size.x + Math.abs(e[6]) * size.y + Math.abs(e[10]) * size.z,
        );

        const color = DANGER_COLORS[obs.danger_level] || DANGER_COLORS.low;
        const geo = new THREE.BoxGeometry(absScale.x, absScale.y, absScale.z);
        const mat = new THREE.MeshBasicMaterial({
          color,
          transparent: true,
          opacity: opacityRef.current * 0.3,
          depthWrite: false,
          wireframe: true,
        });
        const mesh = new THREE.Mesh(geo, mat);
        mesh.position.set(wx, wy, wz);
        mesh.frustumCulled = false;
        groupRef.current?.add(mesh);
        boxesRef.current.push(mesh);
      }
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
  }, []);

  // Cleanup
  useEffect(() => {
    const group = groupRef.current;
    return () => {
      for (const box of boxesRef.current) {
        group?.remove(box);
        box.geometry?.dispose();
        box.material?.dispose();
      }
      boxesRef.current = [];
    };
  }, []);

  return <group ref={groupRef} />;
}
