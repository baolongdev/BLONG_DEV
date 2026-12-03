"use client";

/**
 * MapPointCloud3D — 3D map from LiDAR SLAM + Depth Camera.
 *
 * Fetches the accumulated map from /slam/map và render.
 *
 * Binary format:
 *   [uint32 n]
 *   [float32 x,y,z, r,g,b, float32 label] × n
 *   label: 0=ground, 1=obstacle
 *
 * Ground = green, obstacle = intensity color (LiDAR) or blue (depth).
 *
 * CHỐNG LAG (map có thể tới hàng trăm nghìn điểm ~ nhiều MB mỗi lần tải):
 *   1. Gửi `?since=<version>` — backend trả 204 khi map chưa đổi (robot đứng
 *      yên) nên không tải lại gì cả.
 *   2. Poll bằng setTimeout đệ quy, KHÔNG dùng setInterval: request chậm hơn
 *      chu kỳ sẽ không chồng lên nhau rồi cuốn chiếu làm treo cả backend.
 *   3. `maxPoints` giảm mẫu phía server — mặc định 150k đủ mịn để nhìn.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { resolveApiBase } from "@/lib/resolveApiBase";

const POLL_MS = 700;
const MAX_RANGE_M = 30;
const MAX_RANGE_SQ = MAX_RANGE_M * MAX_RANGE_M;

// Ground color (green)
const GROUND_R = 0.15, GROUND_G = 0.55, GROUND_B = 0.15;

export default function MapPointCloud3D({ opacity = 0.7, pointSize = 2, maxPoints = 150000 }) {
  const groupRef = useRef(null);
  const geomRef = useRef(null);
  const matRef = useRef(null);
  const pointsRef = useRef(null);
  const rafRef = useRef(null);
  const pendingRef = useRef(null);

  const opacityRef = useRef(opacity);
  const pointSizeRef = useRef(pointSize);
  useEffect(() => { opacityRef.current = opacity; }, [opacity]);
  useEffect(() => { pointSizeRef.current = pointSize; }, [pointSize]);

  // Fetch map — tuần tự, chỉ tải khi version đổi
  useEffect(() => {
    let alive = true;
    let timer = null;
    let version = null;

    const tick = async () => {
      try {
        const since = version != null ? `&since=${version}` : "";
        const res = await fetch(
          `${resolveApiBase()}/api/sensors/livox/slam/map?max_points=${maxPoints}${since}`,
          { cache: "no-store" },
        );

        const header = res.headers.get("X-Map-Version");
        if (header != null) version = Number(header);

        // 204 = map chưa đổi (hoặc còn rỗng) → giữ nguyên buffer đang render.
        if (res.status !== 204 && res.ok) {
          const buf = await res.arrayBuffer();
          if (alive && buf.byteLength >= 4) {
            const n = new DataView(buf).getUint32(0, true);
            // 7 float32 = 28 byte mỗi điểm
            if (n > 0 && buf.byteLength >= 4 + n * 28) {
              pendingRef.current = new Float32Array(buf, 4, n * 7);
            }
          }
        }
      } catch {
        version = null; // mất kết nối → lần sau tải lại toàn bộ
      } finally {
        // Hẹn lần kế tiếp SAU KHI xong: request chậm không chồng lên nhau.
        if (alive) timer = setTimeout(tick, POLL_MS);
      }
    };

    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [maxPoints]);

  // rAF loop — render map points
  useEffect(() => {
    const loop = () => {
      rafRef.current = requestAnimationFrame(loop);

      const data = pendingRef.current;
      if (!data) return;
      pendingRef.current = null;

      const n = data.length / 7;

      // (Re)allocate GPU buffers if needed
      if (!geomRef.current || geomRef.current.attributes.position.count < n) {
        const cap = Math.max(n, 10000);
        const pos = new Float32Array(cap * 3);
        const col = new Float32Array(cap * 3);
        const g = new THREE.BufferGeometry();
        g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
        g.setAttribute("color", new THREE.BufferAttribute(col, 3));
        const old = geomRef.current;
        geomRef.current = g;
        if (pointsRef.current) pointsRef.current.geometry = g;
        old?.dispose();
      }

      const pos = geomRef.current.attributes.position.array;
      const col = geomRef.current.attributes.color.array;
      let idx = 0;

      for (let i = 0; i < n; i++) {
        const b = i * 7;
        const x = data[b], y = data[b + 1], z = data[b + 2];
        const r = data[b + 3], g = data[b + 4], bv = data[b + 5];
        const label = data[b + 6];

        if (!(isFinite(x) && isFinite(y) && isFinite(z))) continue;

        // So sánh bình phương — bỏ Math.sqrt cho mỗi điểm trong vòng lặp 150k.
        if (x * x + y * y + z * z > MAX_RANGE_SQ) continue;

        const i3 = idx * 3;
        pos[i3]     = x;
        pos[i3 + 1] = y;
        pos[i3 + 2] = z;

        if (label < 0.5) {
          col[i3]     = GROUND_R;
          col[i3 + 1] = GROUND_G;
          col[i3 + 2] = GROUND_B;
        } else {
          col[i3]     = r;
          col[i3 + 1] = g;
          col[i3 + 2] = bv;
        }
        idx++;
      }

      geomRef.current.attributes.position.needsUpdate = true;
      geomRef.current.attributes.color.needsUpdate = true;
      geomRef.current.setDrawRange(0, idx);

      // Lazily create mesh
      if (groupRef.current && !pointsRef.current) {
        matRef.current = new THREE.PointsMaterial({
          vertexColors: true,
          size: pointSizeRef.current,
          sizeAttenuation: false,
          transparent: true,
          opacity: opacityRef.current,
          depthWrite: false,
        });
        const points = new THREE.Points(geomRef.current, matRef.current);
        points.frustumCulled = false;
        pointsRef.current = points;
        groupRef.current.add(points);
      }
      if (matRef.current) {
        matRef.current.opacity = opacityRef.current;
        matRef.current.size = pointSizeRef.current;
      }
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
