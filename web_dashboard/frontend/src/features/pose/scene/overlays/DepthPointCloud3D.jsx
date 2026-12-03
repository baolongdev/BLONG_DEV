"use client";

/**
 * DepthPointCloud3D — Real-time depth point cloud with optimized rendering.
 *
 * Perf optimizations:
 * - Binary fetch (points.bin) — ~4x smaller than JSON, zero parse overhead
 * - Buffer reuse — update Float32Array in-place, never recreate geometry
 * - Matrix precompute — rotation matrix once, apply via mat4乘法
 * - rAF gating — only paint when browser is ready
 * - Pre-computed tan(fov/2) — avoid per-point trig
 * - Inline HSL→RGB — THREE.Color.setHSL là điểm nóng ở ~100k điểm/frame
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import { resolveApiBase } from "@/lib/resolveApiBase";

const SENSOR_PARENTS = ["torso_link", "torso", "head"];
const POLL_MS = 200;
// stride=1 → lưới depth ĐẦY ĐỦ, không bỏ pixel nào (424×240 ≈ 102k điểm).
const STRIDE = 1;
const COLOR_NEAR_M = 0.3;
const COLOR_FAR_M = 3.0;

// Chỉ loại điểm rõ ràng vô hiệu. KHÔNG clip theo depthStats (min/max của frame
// khác, poll 1Hz) — làm vậy cắt mất điểm hợp lệ của frame hiện tại.
const MIN_VALID_M = 0.05;

// Sàn scene ở z=0. Ngưỡng -0.02 m cũ cắt mất ~36% lưới: camera chúi xuống 47.6°
// nên phần lớn tầm nhìn LÀ mặt sàn, nằm ngay trên ngưỡng, và sai số depth (cm)
// + sai số FK đẩy nửa số điểm sàn xuống dưới. -0.30 m giữ trọn mặt sàn, vẫn
// loại nhiễu thô.
const GROUND_CLIP_M = -0.3;

const _q = new THREE.Quaternion();
const _m4 = new THREE.Matrix4();

/**
 * HSL→RGB cho dải màu depth: hue 0.66 (xa, xanh) → 0 (gần, đỏ), s=1, l=0.55.
 * Viết thẳng vào buffer thay vì THREE.Color.setHSL — ở ~100k điểm/frame thì
 * setHSL chiếm phần lớn thời gian vòng lặp.
 * Với s=1, l=0.55: c=0.9, m=0.1 → chỉ còn nội suy tuyến tính theo cung hue.
 */
function writeDepthColor(out, i3, t) {
  const h6 = 0.66 * (1 - t) * 6; // ∈ [0, 3.96] → cung đỏ→lục→lơ
  const x = 0.9 * (1 - Math.abs((h6 % 2) - 1));
  let r, g, b;
  if (h6 < 1) { r = 0.9; g = x; b = 0; }
  else if (h6 < 2) { r = x; g = 0.9; b = 0; }
  else if (h6 < 3) { r = 0; g = 0.9; b = x; }
  else { r = 0; g = x; b = 0.9; }
  out[i3] = r + 0.1;
  out[i3 + 1] = g + 0.1;
  out[i3 + 2] = b + 0.1;
}

export default function DepthPointCloud3D({
  joints,
  perception,
  opacity = 0.9,
  near = 0,
  far = null,
}) {
  const groupRef = useRef(null);
  const geomRef = useRef(null);
  const matRef = useRef(null);
  const pointsRef = useRef(null);
  const posRef = useRef(null);
  const colRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);
  const disconnectedRef = useRef(false);

  // Refs for latest props so rAF loop always reads current values
  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  const nearRef = useRef(near);
  const farRef = useRef(far);
  const opacityRef = useRef(opacity);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);
  useEffect(() => { nearRef.current = near; }, [near]);
  useEffect(() => { farRef.current = far; }, [far]);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);

  // Fetch binary depth grid
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/d435i/depth/points.bin?stride=${STRIDE}`,
          { cache: "no-store" },
        );
        if (res.status === 204) {
          if (alive) {
            disconnectedRef.current = true;
            pendingRef.current = null;
          }
          return;
        }
        if (!res.ok) return;
        const buf = await res.arrayBuffer();
        if (!alive || buf.byteLength < 4) return;
        const view = new DataView(buf);
        const rows = view.getUint16(0, true);
        const cols = view.getUint16(2, true);
        if (buf.byteLength < 4 + rows * cols * 4) return;
        disconnectedRef.current = false;
        pendingRef.current = { rows, cols, data: new Float32Array(buf, 4, rows * cols) };
      } catch { /* offline */ }
    };
    tick();
    const id = setInterval(tick, POLL_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  // rAF loop — process pending data + transform to world space
  useEffect(() => {
    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      const pending = pendingRef.current;
      if (disconnectedRef.current) {
        // Camera disconnected — clear rendered points
        if (geomRef.current) geomRef.current.setDrawRange(0, 0);
        return;
      }
      if (!pending) {
        // Between polls — keep last frame on screen (no flicker)
        return;
      }
      pendingRef.current = null;

      const cam = perceptionRef.current?.d435i;
      if (!cam) return;

      const pose = resolveSensorPose(
        jointsRef.current, "d435", SENSOR_PARENTS, cam.mount,
      );
      if (!pose) return;

      const { rows, cols, data } = pending;

      // Precompute constants
      const hHalf = THREE.MathUtils.degToRad((cam.fov?.horizontal_fov_deg ?? 87) / 2);
      const vHalf = THREE.MathUtils.degToRad((cam.fov?.vertical_fov_deg ?? 58) / 2);
      const tanH = Math.tan(hHalf);
      const tanV = Math.tan(vHalf);
      const ox = pose.pos[0], oy = pose.pos[1], oz = pose.pos[2];
      _q.set(pose.quat[0], pose.quat[1], pose.quat[2], pose.quat[3]);
      _m4.makeRotationFromQuaternion(_q);
      const e = _m4.elements; // [m00,m10,m20,m30, m01,m11,m21,m31, ...]

      // near/far từ depthStats CHỈ dùng cho dải màu — không dùng để clip hình
      // học, vì chúng là min/max của một frame khác (poll 1Hz).
      const n = nearRef.current;
      const f = farRef.current;
      const cLo = n > 0.05 ? n : COLOR_NEAR_M;
      const cHi = f && f > cLo + 0.05 ? f : COLOR_FAR_M;
      const invSpan = 1.0 / Math.max(cHi - cLo, 0.01);

      const maxPts = rows * cols;

      // Ensure buffers large enough
      if (!geomRef.current || posRef.current.length < maxPts * 3) {
        const pos = new Float32Array(maxPts * 3);
        const col = new Float32Array(maxPts * 3);
        const g = new THREE.BufferGeometry();
        g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
        g.setAttribute("color", new THREE.BufferAttribute(col, 3));
        const old = geomRef.current;
        geomRef.current = g;
        posRef.current = pos;
        colRef.current = col;
        // Swap the geometry on the existing mesh, else the grown buffers are
        // never rendered and the cloud freezes on the last small frame.
        if (pointsRef.current) pointsRef.current.geometry = g;
        old?.dispose();
      }

      const pos = posRef.current;
      const col = colRef.current;
      const r0 = cols > 1 ? 1 / (cols - 1) : 0.5;
      const r1 = rows > 1 ? 1 / (rows - 1) : 0.5;
      let idx = 0;

      for (let r = 0; r < rows; r++) {
        const oneMinus2yn = 1 - 2 * (r * r1);
        const rowOffset = r * cols;
        for (let c = 0; c < cols; c++) {
          const d = data[rowOffset + c];
          if (d < MIN_VALID_M) continue;

          const ly = d * tanH * (1 - 2 * (c * r0));
          const lz = d * tanV * oneMinus2yn;

          const wx = e[0] * d + e[4] * ly + e[8] * lz + ox;
          const wy = e[1] * d + e[5] * ly + e[9] * lz + oy;
          const wz = e[2] * d + e[6] * ly + e[10] * lz + oz;
          if (wz < GROUND_CLIP_M) continue;

          const i3 = idx * 3;
          pos[i3] = wx;
          pos[i3 + 1] = wy;
          pos[i3 + 2] = wz;

          const t = Math.min(1, Math.max(0, (d - cLo) * invSpan));
          writeDepthColor(col, i3, t);

          idx++;
        }
      }

      const g = geomRef.current;
      g.attributes.position.needsUpdate = true;
      g.attributes.color.needsUpdate = true;
      g.setDrawRange(0, idx);

      // Lazily attach mesh to group
      if (groupRef.current && !pointsRef.current) {
        matRef.current = new THREE.PointsMaterial({
          vertexColors: true,
          size: 3,
          sizeAttenuation: false,
          transparent: true,
          opacity: opacityRef.current,
          depthWrite: false,
        });
        const points = new THREE.Points(g, matRef.current);
        // Bounding sphere is stale as soon as the buffer is rewritten —
        // culling against it would blink the cloud in and out.
        points.frustumCulled = false;
        pointsRef.current = points;
        groupRef.current.add(points);
      }
      if (matRef.current) {
        matRef.current.opacity = opacityRef.current;
      }
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, []); // mount once — reads all data via refs

  // Cleanup GPU resources on unmount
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
