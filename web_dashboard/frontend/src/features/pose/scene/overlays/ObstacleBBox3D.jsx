"use client";

/**
 * ObstacleBBox3D — Renders bounding boxes around map obstacles using InstancedMesh.
 *
 * JSON from /api/sensors/livox/slam/obstacles:
 *   { obstacles: [{ centroid, bbox_min, bbox_max, danger, distance, ... }] }
 *
 * Renders wireframe boxes color-coded by danger level:
 *   - high: red
 *   - medium: orange
 *   - low: green
 *
 * Uses InstancedMesh for wireframes + fills to avoid geometry disposal every tick.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveApiBase } from "@/lib/resolveApiBase";

const POLL_MS = 500;
const MAX_INSTANCES = 100;

const DANGER_COLORS = {
  high: new THREE.Color(0.9, 0.15, 0.15),
  medium: new THREE.Color(0.95, 0.6, 0.1),
  low: new THREE.Color(0.2, 0.7, 0.3),
};

const _dummy = new THREE.Object3D();
const _color = new THREE.Color();

export default function ObstacleBBox3D({ opacity = 0.8 }) {
  const groupRef = useRef(null);
  const wireRef = useRef(null);
  const fillRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);

  const opacityRef = useRef(opacity);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);

  // Fetch obstacles
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/slam/obstacles`,
          { cache: "no-store" },
        );
        if (!res.ok) return;
        const json = await res.json();
        if (alive) pendingRef.current = json;
      } catch { /* offline */ }
    };
    tick();
    const id = setInterval(tick, POLL_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  // rAF loop — render bounding boxes with instanced mesh
  useEffect(() => {
    const edgeGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1));
    const fillGeo = new THREE.BoxGeometry(1, 1, 1);

    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      const data = pendingRef.current;
      if (!data) return;
      pendingRef.current = null;

      const obstacles = data.obstacles || [];
      const count = Math.min(obstacles.length, MAX_INSTANCES);

      // Create instanced meshes if needed
      if (!wireRef.current || wireRef.current.count < count) {
        if (wireRef.current) {
          groupRef.current?.remove(wireRef.current);
          wireRef.current.geometry.dispose();
          wireRef.current.material.dispose();
        }
        if (fillRef.current) {
          groupRef.current?.remove(fillRef.current);
          fillRef.current.geometry.dispose();
          fillRef.current.material.dispose();
        }

        const wireMat = new THREE.LineBasicMaterial({
          transparent: true,
          opacity: opacityRef.current,
          linewidth: 2,
          vertexColors: false,
        });
        const wire = new THREE.InstancedMesh(edgeGeo, wireMat, Math.max(count, 1));
        wire.frustumCulled = false;
        wireRef.current = wire;
        groupRef.current?.add(wire);

        const fillMat = new THREE.MeshBasicMaterial({
          transparent: true,
          opacity: opacityRef.current * 0.15,
          depthWrite: false,
          vertexColors: false,
        });
        const fill = new THREE.InstancedMesh(fillGeo, fillMat, Math.max(count, 1));
        fill.frustumCulled = false;
        fillRef.current = fill;
        groupRef.current?.add(fill);
      }

      const wireMesh = wireRef.current;
      const fillMesh = fillRef.current;
      wireMesh.count = count;
      fillMesh.count = count;
      if (wireMesh.material) wireMesh.material.opacity = opacityRef.current;
      if (fillMesh.material) fillMesh.material.opacity = opacityRef.current * 0.15;

      for (let i = 0; i < count; i++) {
        const obs = obstacles[i];
        const min = obs.bbox_min;
        const max = obs.bbox_max;
        if (!min || !max) continue;

        const sx = max[0] - min[0] || 0.01;
        const sy = max[1] - min[1] || 0.01;
        const sz = max[2] - min[2] || 0.01;

        const cx = (min[0] + max[0]) / 2;
        const cy = (min[1] + max[1]) / 2;
        const cz = (min[2] + max[2]) / 2;

        const danger = obs.danger || "low";
        _color.copy(DANGER_COLORS[danger] || DANGER_COLORS.low);

        _dummy.position.set(cx, cy, cz);
        _dummy.scale.set(sx, sy, sz);
        _dummy.updateMatrix();
        wireMesh.setMatrixAt(i, _dummy.matrix);
        wireMesh.setColorAt(i, _color);

        _dummy.updateMatrix();
        fillMesh.setMatrixAt(i, _dummy.matrix);
        fillMesh.setColorAt(i, _color);
      }

      wireMesh.instanceMatrix.needsUpdate = true;
      fillMesh.instanceMatrix.needsUpdate = true;
      if (wireMesh.instanceColor) wireMesh.instanceColor.needsUpdate = true;
      if (fillMesh.instanceColor) fillMesh.instanceColor.needsUpdate = true;
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
  }, []);

  // Cleanup
  useEffect(() => {
    const group = groupRef.current;
    return () => {
      if (wireRef.current) {
        group?.remove(wireRef.current);
        wireRef.current.geometry?.dispose();
        wireRef.current.material?.dispose();
        wireRef.current = null;
      }
      if (fillRef.current) {
        group?.remove(fillRef.current);
        fillRef.current.geometry?.dispose();
        fillRef.current.material?.dispose();
        fillRef.current = null;
      }
    };
  }, []);

  return <group ref={groupRef} />;
}
