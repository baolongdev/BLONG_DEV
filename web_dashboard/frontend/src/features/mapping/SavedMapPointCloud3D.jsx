"use client";

/**
 * SavedMapPointCloud3D — render một bản đồ ĐÃ LƯU (tĩnh, không poll).
 *
 * Cùng binary format với /slam/map:
 *   [uint32 n][float32 x,y,z, r,g,b, float32 label] × n
 *
 * Khác MapPointCloud3D ở chỗ chỉ tải một lần cho mỗi mapId — map lưu trữ
 * không thay đổi nên không cần polling.
 */
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { mapService } from "@/core/maps/mapService";

// Cùng mật độ với map live — 500k điểm chỉ nặng GPU chứ mắt không thấy hơn.
const MAX_POINTS = 250000;

export default function SavedMapPointCloud3D({ mapId, opacity = 0.85, pointSize = 2, onError }) {
  const groupRef = useRef(null);
  const geomRef = useRef(null);
  const matRef = useRef(null);
  const pointsRef = useRef(null);
  const [data, setData] = useState(null);

  // Tải một lần cho mỗi map
  useEffect(() => {
    if (!mapId) {
      setData(null);
      return undefined;
    }
    let alive = true;
    (async () => {
      try {
        const res = await fetch(mapService.pointsUrl(mapId, MAX_POINTS), { cache: "no-store" });
        if (res.status === 204) {
          if (alive) setData(null);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const buf = await res.arrayBuffer();
        if (!alive || buf.byteLength < 4) return;
        const n = new DataView(buf).getUint32(0, true);
        if (n === 0 || buf.byteLength < 4 + n * 28) return; // 7 float32 = 28 byte
        setData(new Float32Array(buf, 4, n * 7));
      } catch (e) {
        if (alive) onError?.(e.message || String(e));
      }
    })();
    return () => { alive = false; };
  }, [mapId, onError]);

  // Dựng buffer khi có dữ liệu mới
  useEffect(() => {
    const group = groupRef.current;
    if (!group) return undefined;

    // Dọn mesh cũ
    if (pointsRef.current) {
      group.remove(pointsRef.current);
      pointsRef.current = null;
    }
    geomRef.current?.dispose();
    geomRef.current = null;
    matRef.current?.dispose();
    matRef.current = null;

    if (!data) return undefined;

    const n = data.length / 7;
    const pos = new Float32Array(n * 3);
    const col = new Float32Array(n * 3);
    let idx = 0;

    for (let i = 0; i < n; i++) {
      const b = i * 7;
      const x = data[b], y = data[b + 1], z = data[b + 2];
      if (!(isFinite(x) && isFinite(y) && isFinite(z))) continue;
      const i3 = idx * 3;
      pos[i3] = x;
      pos[i3 + 1] = y;
      pos[i3 + 2] = z;
      col[i3] = data[b + 3];
      col[i3 + 1] = data[b + 4];
      col[i3 + 2] = data[b + 5];
      idx++;
    }

    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geom.setAttribute("color", new THREE.BufferAttribute(col, 3));
    geom.setDrawRange(0, idx);

    const mat = new THREE.PointsMaterial({
      vertexColors: true,
      size: pointSize,
      sizeAttenuation: false,
      transparent: true,
      opacity,
      depthWrite: false,
    });

    const points = new THREE.Points(geom, mat);
    points.frustumCulled = false;
    group.add(points);

    geomRef.current = geom;
    matRef.current = mat;
    pointsRef.current = points;

    return () => {
      group.remove(points);
      geom.dispose();
      mat.dispose();
      if (pointsRef.current === points) pointsRef.current = null;
    };
    // opacity/pointSize được cập nhật ở effect dưới, không dựng lại buffer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // Đổi opacity / kích thước điểm không cần dựng lại geometry
  useEffect(() => {
    if (matRef.current) {
      matRef.current.opacity = opacity;
      matRef.current.size = pointSize;
    }
  }, [opacity, pointSize]);

  return <group ref={groupRef} />;
}
