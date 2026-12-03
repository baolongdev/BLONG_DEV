"use client";

/**
 * SegmentedPointCloud3D — Point cloud with semantic segmentation colors.
 *
 * Binary format: [uint32 n][float32 x,y,z, uint32 label] × n
 * Labels: 0=ground, 1=wall, 2=obstacle, 3=ceiling, 4=unknown
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useSequentialPoll } from "@/lib/useSequentialPoll";

const PARENTS = ["torso_link", "torso", "head"];
const POLL_MS = 200;

const LABEL_COLORS = [
  new THREE.Color(0.2, 0.6, 0.2),   // 0=ground
  new THREE.Color(0.8, 0.4, 0.0),   // 1=wall
  new THREE.Color(0.8, 0.0, 0.0),   // 2=obstacle
  new THREE.Color(0.4, 0.4, 0.8),   // 3=ceiling
  new THREE.Color(0.5, 0.5, 0.5),   // 4=unknown
];

const _q = new THREE.Quaternion();
const _m4 = new THREE.Matrix4();

export default function SegmentedPointCloud3D({ joints, perception, opacity = 0.8 }) {
  const groupRef = useRef(null);
  const geomRef = useRef(null);
  const matRef = useRef(null);
  const pointsRef = useRef(null);
  const posRef = useRef(null);
  const colRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);
  const disconnectedRef = useRef(false);

  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  const opacityRef = useRef(opacity);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);

  // Fetch segmented point cloud
  useSequentialPoll(async (signal) => {
      try {
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/segmentation`,
          { cache: "no-store", signal },
        );
        if (res.status === 204) {
          disconnectedRef.current = true;
          pendingRef.current = null;
          return;
        }
        if (!res.ok) return;
        const buf = await res.arrayBuffer();
        if (buf.byteLength < 4) return;
        const n = new DataView(buf).getUint32(0, true);
        if (n === 0 || buf.byteLength < 4 + n * 16) return;
        disconnectedRef.current = false;
        pendingRef.current = new Float32Array(buf, 4, n * 4);
      } catch (error) {
        if (error?.name !== "AbortError") throw error;
      }
  }, POLL_MS);

  // rAF loop
  useEffect(() => {
    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      if (disconnectedRef.current) {
        if (geomRef.current) geomRef.current.setDrawRange(0, 0);
        return;
      }
      const raw = pendingRef.current;
      if (!raw) return;
      pendingRef.current = null;

      const mid = perceptionRef.current?.livox_mid360;
      if (!mid?.mount) return;
      const pose = resolveSensorPose(jointsRef.current, "mid360", PARENTS, mid.mount);
      if (!pose) return;

      _q.set(pose.quat[0], pose.quat[1], pose.quat[2], pose.quat[3]);
      _m4.makeRotationFromQuaternion(_q);
      const e = _m4.elements;
      const ox = pose.pos[0], oy = pose.pos[1], oz = pose.pos[2];
      const n = raw.length / 4;

      if (!geomRef.current || posRef.current.length < n * 3) {
        const pos = new Float32Array(n * 3);
        const col = new Float32Array(n * 3);
        const g = new THREE.BufferGeometry();
        g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
        g.setAttribute("color", new THREE.BufferAttribute(col, 3));
        const old = geomRef.current;
        geomRef.current = g;
        posRef.current = pos;
        colRef.current = col;
        if (pointsRef.current) pointsRef.current.geometry = g;
        old?.dispose();
      }

      const pos = posRef.current;
      const col = colRef.current;
      let idx = 0;

      for (let i = 0; i < n; i++) {
        const b = i * 4;
        const sx = raw[b], sy = raw[b + 1], sz = raw[b + 2];
        const labelBits = raw[b + 3];
        const label = new DataView(new Float32Array([labelBits]).buffer).getUint32(0, true);
        if (!(isFinite(sx) && isFinite(sy) && isFinite(sz))) continue;

        const i3 = idx * 3;
        pos[i3]     = e[0] * sx + e[4] * sy + e[8]  * sz + ox;
        pos[i3 + 1] = e[1] * sx + e[5] * sy + e[9]  * sz + oy;
        pos[i3 + 2] = e[2] * sx + e[6] * sy + e[10] * sz + oz;

        const c = LABEL_COLORS[Math.min(label, 4)] || LABEL_COLORS[4];
        col[i3]     = c.r;
        col[i3 + 1] = c.g;
        col[i3 + 2] = c.b;
        idx++;
      }

      const g = geomRef.current;
      g.attributes.position.needsUpdate = true;
      g.attributes.color.needsUpdate = true;
      g.setDrawRange(0, idx);

      if (groupRef.current && !pointsRef.current) {
        matRef.current = new THREE.PointsMaterial({
          vertexColors: true,
          size: 2,
          sizeAttenuation: false,
          transparent: true,
          opacity: opacityRef.current,
          depthWrite: false,
        });
        const points = new THREE.Points(g, matRef.current);
        points.frustumCulled = false;
        pointsRef.current = points;
        groupRef.current.add(points);
      }
      if (matRef.current) matRef.current.opacity = opacityRef.current;
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
  }, []);

  // Cleanup
  useEffect(() => {
    const group = groupRef.current;
    return () => {
      if (pointsRef.current) {
        group?.remove(pointsRef.current);
        pointsRef.current = null;
      }
      geomRef.current?.dispose();
      geomRef.current = null;
      matRef.current?.dispose();
      matRef.current = null;
    };
  }, []);

  return <group ref={groupRef} />;
}
