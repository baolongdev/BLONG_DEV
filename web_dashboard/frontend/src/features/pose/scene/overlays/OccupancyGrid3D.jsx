"use client";

/**
 * OccupancyGrid3D — Renders a 2D top-down occupancy heatmap from LiDAR data.
 *
 * Binary format from /api/sensors/livox/occupancy:
 *   [int32 dim_x, dim_y, dim_z]
 *   [uint8 …] — 0=unknown, 1=free, 2=occupied
 *
 * Renders as a colored plane at ground level.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useSequentialPoll } from "@/lib/useSequentialPoll";

const PARENTS = ["torso_link", "torso", "head"];
const POLL_MS = 500;

// Occupied cells are rendered red; all other cells are transparent.
const COLOR_OCCUPIED = new THREE.Color(0.9, 0.2, 0.1);

const _q = new THREE.Quaternion();
const _m4 = new THREE.Matrix4();

export default function OccupancyGrid3D({ joints, perception, opacity = 0.6 }) {
  const groupRef = useRef(null);
  const meshRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);
  const disconnectedRef = useRef(false);

  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  const opacityRef = useRef(opacity);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);

  // Fetch occupancy grid
  useSequentialPoll(async (signal) => {
      try {
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/occupancy?resolution=0.05`,
          { cache: "no-store", signal },
        );
        if (res.status === 204) {
          disconnectedRef.current = true;
          pendingRef.current = null;
          return;
        }
        if (!res.ok) return;
        const buf = await res.arrayBuffer();
        if (buf.byteLength < 12) return;
        const view = new DataView(buf);
        const dimX = view.getInt32(0, true);
        const dimY = view.getInt32(4, true);
        const dimZ = view.getInt32(8, true);
        const gridData = new Uint8Array(buf, 12);
        disconnectedRef.current = false;
        pendingRef.current = { dimX, dimY, dimZ, gridData };
      } catch (error) {
        if (error?.name !== "AbortError") throw error;
      }
  }, POLL_MS);

  // rAF loop — render occupancy as instanced grid cells
  useEffect(() => {
    const dummy = new THREE.Object3D();
    const voxelSize = 0.05;

    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      if (disconnectedRef.current) {
        if (meshRef.current) meshRef.current.count = 0;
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

      const { dimX, dimY, dimZ, gridData } = data;
      const half = Math.floor(dimX / 2);

      // Collect occupied voxels (only render occupied for performance)
      const cells = [];
      const step = Math.max(1, Math.floor(dimX * dimY * dimZ / 20000)); // limit instances
      let count = 0;
      for (let ix = 0; ix < dimX; ix++) {
        for (let iy = 0; iy < dimY; iy++) {
          for (let iz = 0; iz < dimZ; iz++) {
            const idx = (ix * dimY + iy) * dimZ + iz;
            const val = gridData[idx];
            if (val === 2) { // occupied
              if (count % step === 0) {
                cells.push({
                  x: (ix - half) * voxelSize,
                  y: (iy - half) * voxelSize,
                  z: iz * voxelSize,
                });
              }
              count++;
            }
          }
        }
      }

      // (Re)create instanced mesh if needed
      if (!meshRef.current || meshRef.current.count < cells.length) {
        if (meshRef.current) {
          groupRef.current?.remove(meshRef.current);
          meshRef.current.geometry.dispose();
          meshRef.current.material.dispose();
        }
        const geo = new THREE.BoxGeometry(voxelSize * 0.9, voxelSize * 0.9, voxelSize * 0.9);
        const mat = new THREE.MeshBasicMaterial({
          color: COLOR_OCCUPIED,
          transparent: true,
          opacity: opacityRef.current,
          depthWrite: false,
        });
        const mesh = new THREE.InstancedMesh(geo, mat, Math.max(cells.length, 1));
        mesh.frustumCulled = false;
        meshRef.current = mesh;
        groupRef.current?.add(mesh);
      }

      const mesh = meshRef.current;
      mesh.count = cells.length;
      if (mesh.material) mesh.material.opacity = opacityRef.current;

      for (let i = 0; i < cells.length; i++) {
        const c = cells[i];
        // Transform to world space
        const wx = e[0] * c.x + e[4] * c.y + e[8] * c.z + ox;
        const wy = e[1] * c.x + e[5] * c.y + e[9] * c.z + oy;
        const wz = e[2] * c.x + e[6] * c.y + e[10] * c.z + oz;
        dummy.position.set(wx, wy, wz);
        dummy.updateMatrix();
        mesh.setMatrixAt(i, dummy.matrix);
      }
      mesh.instanceMatrix.needsUpdate = true;
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
  }, []);

  // Cleanup
  useEffect(() => {
    const group = groupRef.current;
    return () => {
      if (meshRef.current) {
        group?.remove(meshRef.current);
        meshRef.current.geometry?.dispose();
        meshRef.current.material?.dispose();
        meshRef.current = null;
      }
    };
  }, []);

  return <group ref={groupRef} />;
}
