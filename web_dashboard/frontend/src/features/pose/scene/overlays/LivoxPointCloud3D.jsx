"use client";

/**
 * LivoxPointCloud3D — LIVOX-MID360 point cloud, same rendering pipeline as
 * DepthPointCloud3D (binary fetch → rAF gating → buffer reuse → world transform).
 *
 * Wire format: [uint32 n][float32 x,y,z,intensity] × n
 * The uint32 header keeps the payload 4-byte aligned so it can be wrapped
 * zero-copy with `new Float32Array(buf, 4, n * 4)`.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useSequentialPoll } from "@/lib/useSequentialPoll";

const PARENTS = ["torso_link", "torso", "head"];
// LiDAR phát 10 Hz, nên poll nhanh hơn 10 Hz chỉ tải lại đúng dữ liệu cũ.
// 300 ms + cơ chế ?seq (backend trả 204 khi cloud chưa đổi) cắt phần lớn băng
// thông: trước đây 60k điểm × 5 Hz = 2.1 MB/s liên tục, kể cả khi robot đứng im.
const POLL_MS = 300;
const MIN_RANGE_M = 0.1;
const MAX_RANGE_M = 40;

const _q = new THREE.Quaternion();
const _m4 = new THREE.Matrix4();
const _color = new THREE.Color();

export default function LivoxPointCloud3D({ joints, perception, opacity = 0.8, onStats }) {
  const groupRef = useRef(null);
  const geomRef = useRef(null);
  const matRef = useRef(null);
  const pointsRef = useRef(null);
  const posRef = useRef(null);
  const colRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);
  const disconnectedRef = useRef(false);
  // seq của cloud đang giữ; null = chưa có gì, luôn xin frame đầy đủ.
  const seqRef = useRef(null);

  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  const opacityRef = useRef(opacity);
  const onStatsRef = useRef(onStats);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);
  useEffect(() => { onStatsRef.current = onStats; }, [onStats]);

  // Fetch binary point cloud
  useSequentialPoll(async (signal) => {
      try {
        // Gửi seq đang có: backend trả 204 rỗng nếu cloud chưa đổi, khỏi tải
        // lại vài trăm KB mỗi vòng.
        const q = seqRef.current === null ? "" : `?seq=${seqRef.current}`;
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/pointcloud${q}`,
          { cache: "no-store", signal },
        );
        if (res.status === 204) {
          // 204 có HAI nghĩa, phải phân biệt bằng header:
          //   có X-Cloud-Seq  -> cloud CHƯA ĐỔI, giữ nguyên đám mây đang vẽ
          //   không có header -> backend chưa có cloud nào => mất kết nối
          // Gộp chung sẽ làm point cloud nhấp nháy mỗi lần robot đứng yên.
          const hdr = res.headers.get("X-Cloud-Seq");
          if (hdr === null) {
            disconnectedRef.current = true;
            pendingRef.current = null;
          }
          return;
        }
        if (!res.ok) return;
        const buf = await res.arrayBuffer();
        if (buf.byteLength < 4) return;
        const n = new DataView(buf).getUint32(0, true);
        if (n === 0 || buf.byteLength < 4 + n * 16) return;
        const hdr = res.headers.get("X-Cloud-Seq");
        if (hdr !== null) seqRef.current = Number(hdr);
        disconnectedRef.current = false;
        pendingRef.current = new Float32Array(buf, 4, n * 4);
      } catch (error) {
        if (error?.name !== "AbortError") throw error;
      }
  }, POLL_MS);

  // rAF loop — transform sensor-local points into world space
  useEffect(() => {
    // Chỉ gọi onStats khi trạng thái đổi — loop chạy 60fps, gọi mỗi frame sẽ
    // ép React re-render liên tục và làm đứng scene.
    let lastStats = "";
    const report = (s) => {
      const key = `${s.state}|${s.received}|${s.rendered}`;
      if (key === lastStats) return;
      lastStats = key;
      onStatsRef.current?.(s);
    };

    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      if (disconnectedRef.current) {
        // LiDAR dropped — clear rendered points instead of freezing a stale frame
        if (geomRef.current) geomRef.current.setDrawRange(0, 0);
        report({ state: "offline", received: 0, rendered: 0 });
        return;
      }
      const raw = pendingRef.current;
      if (!raw) return; // between polls — keep last frame (no flicker)
      pendingRef.current = null;

      const mid = perceptionRef.current?.livox_mid360;
      if (!mid?.mount) {
        // Thiếu cấu hình mount → không dựng được transform, cloud sẽ không bao
        // giờ vẽ. Báo ra ngoài thay vì im lặng bỏ frame.
        report({ state: "no-mount", received: raw.length / 4, rendered: 0 });
        return;
      }
      const pose = resolveSensorPose(jointsRef.current, "mid360", PARENTS, mid.mount);
      if (!pose) {
        report({ state: "no-pose", received: raw.length / 4, rendered: 0 });
        return;
      }

      _q.set(pose.quat[0], pose.quat[1], pose.quat[2], pose.quat[3]);
      _m4.makeRotationFromQuaternion(_q);
      const e = _m4.elements;
      const ox = pose.pos[0], oy = pose.pos[1], oz = pose.pos[2];
      const n = raw.length / 4;

      // (Re)allocate buffers when the frame grows past capacity.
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
        // Swap the geometry on the existing mesh, else the grown buffers are
        // never rendered and the cloud freezes on the last small frame.
        if (pointsRef.current) pointsRef.current.geometry = g;
        old?.dispose();
      }

      const pos = posRef.current;
      const col = colRef.current;
      let idx = 0;

      for (let i = 0; i < n; i++) {
        const b = i * 4;
        const sx = raw[b], sy = raw[b + 1], sz = raw[b + 2], intens = raw[b + 3];
        if (!(isFinite(sx) && isFinite(sy) && isFinite(sz))) continue;
        const d = Math.sqrt(sx * sx + sy * sy + sz * sz);
        if (d < MIN_RANGE_M || d > MAX_RANGE_M) continue;

        const i3 = idx * 3;
        pos[i3]     = e[0] * sx + e[4] * sy + e[8]  * sz + ox;
        pos[i3 + 1] = e[1] * sx + e[5] * sy + e[9]  * sz + oy;
        pos[i3 + 2] = e[2] * sx + e[6] * sy + e[10] * sz + oz;

        const t = Math.min(1, Math.max(0, intens / 255));
        _color.setHSL(0.33 + 0.33 * (1 - t), 1.0, 0.4 + 0.3 * t);
        col[i3]     = _color.r;
        col[i3 + 1] = _color.g;
        col[i3 + 2] = _color.b;
        idx++;
      }

      const g = geomRef.current;
      g.attributes.position.needsUpdate = true;
      g.attributes.color.needsUpdate = true;
      g.setDrawRange(0, idx);
      report({ state: "live", received: n, rendered: idx });

      // Lazily attach mesh to group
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
        // Bounding sphere is stale as soon as the buffer is rewritten —
        // culling against it would blink the cloud in and out.
        points.frustumCulled = false;
        pointsRef.current = points;
        groupRef.current.add(points);
      }
      if (matRef.current) matRef.current.opacity = opacityRef.current;
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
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
