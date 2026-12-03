"use client";

/**
 * FoundationPoseObject3D — vẽ vật thể FoundationPose đang bám vào scene 3D
 * (world frame), CÙNG scene với robot/point cloud (MappingViewer3D). Chỉ hiện
 * khi backend báo pose còn MỚI (foundationpose_reader.py's get_pose().running)
 * — không vẽ vị trí cũ khi tiến trình đã dừng/mất dấu vật thể.
 *
 * Poll /api/perception/foundationpose/pose (~300ms, khớp nhịp ghi file
 * --print-period 0.25s của foundationpose_dds.py). Pose thế giới tính qua
 * resolveFoundationPoseWorld() (foundationPoseWorld.js) — DÙNG CHUNG với
 * JointControl.jsx's "Giải IK theo thùng detect" để 2 nơi luôn khớp nhau, xem
 * docstring module đó (từng lệch nhau vì mỗi nơi tự tính một kiểu).
 *
 * (2026-08-19) boxSize mặc định giờ đọc từ @/core/robot/boxTargetSize.js —
 * DÙNG CHUNG với "Kích thước hộp" ở ArmIkPage.jsx và khung wireframe 2D ở
 * CameraPanel.jsx (trước đây 3 chỗ này mỗi nơi hardcode 1 giá trị khác
 * nhau). Prop `boxSize` vẫn nhận được để override nếu cần, không truyền thì
 * dùng giá trị dùng chung — qua meshLocalSize() vì hệ trục ArmIkPage KHÁC hệ
 * trục local mesh CAD (.obj) mà pose bên dưới rotate theo (lệch 90° quanh Z,
 * xem docstring meshLocalSize()) — thiếu bước đổi trục này box hiện lệch
 * hướng so với thùng thật.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { resolveFoundationPoseWorld } from "../lib/foundationPoseWorld";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { meshLocalSize, useSharedBoxTargetSizeInputs } from "@/core/robot/boxTargetSize";

const POLL_MS = 300;

export default function FoundationPoseObject3D({ joints, perception, boxSize }) {
  // Group LUÔN tồn tại (ref hợp lệ ngay từ frame đầu) — chỉ ẩn/hiện MESH bên
  // trong qua state, không unmount cả group: nếu return null khi chưa có
  // pose thì effect bên dưới sẽ ghi vào groupRef.current lúc nó vẫn null.
  const groupRef = useRef(null);
  const [visible, setVisible] = useState(false);
  const [sharedSizeInputs] = useSharedBoxTargetSizeInputs();
  const effectiveBoxSize = useMemo(
    () => boxSize || meshLocalSize(sharedSizeInputs.map(Number)),
    [boxSize, sharedSizeInputs],
  );

  // joints/perception là prop MỚI MỖI LẦN RENDER (bodyJoints tính lại theo FK
  // sống, per-frame) — đưa effect polling PHỤ THUỘC thẳng vào chúng sẽ huỷ +
  // dựng lại vòng lặp fetch liên tục, nhanh hơn cả một round-trip, nên hầu
  // hết response tới nơi thì "alive" của lần effect đó đã bị set false từ
  // trước (bị effect SAU huỷ) — applyPose gần như không bao giờ chạy. ĐÚNG
  // NGUYÊN NHÂN "không cập nhật realtime". Sửa giống DepthPointCloud3D.jsx:
  // giữ giá trị mới nhất qua ref (cập nhật bằng effect [joints]/[perception]
  // RIÊNG, rẻ), còn effect polling chính chỉ chạy đúng MỘT LẦN ([] deps).
  const jointsRef = useRef(joints);
  const perceptionRef = useRef(perception);
  useEffect(() => { jointsRef.current = joints; }, [joints]);
  useEffect(() => { perceptionRef.current = perception; }, [perception]);

  useEffect(() => {
    let alive = true;
    let timer = null;

    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/perception/foundationpose/pose`, { cache: "no-store" });
        if (alive && r.ok) applyPose(await r.json());
      } catch { /* mất một nhịp — poll tiếp theo bù */ }
      finally { if (alive) timer = setTimeout(tick, POLL_MS); }
    };

    const applyPose = (d) => {
      const group = groupRef.current;
      const cam = perceptionRef.current?.d435i;
      const world = cam ? resolveFoundationPoseWorld(d, jointsRef.current, cam.mount) : null;
      if (!group || !world) {
        setVisible(false);
        return;
      }
      group.position.set(...world.position);
      group.quaternion.set(...world.quaternion);
      setVisible(true);
    };

    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, []); // mount once — đọc joints/perception hiện tại qua ref, xem trên

  return (
    <group ref={groupRef}>
      {visible && (
        <>
          <mesh>
            <boxGeometry args={effectiveBoxSize} />
            <meshStandardMaterial color="#f59e0b" transparent opacity={0.5} />
          </mesh>
          <lineSegments>
            <edgesGeometry args={[new THREE.BoxGeometry(...effectiveBoxSize)]} />
            <lineBasicMaterial color="#fde68a" />
          </lineSegments>
          {/* Trục toạ độ nhỏ tại tâm vật thể — giúp thấy HƯỚNG (không chỉ vị
              trí), cùng quy ước màu đỏ/lục/lam=X/Y/Z quen thuộc trong scene. */}
          <axesHelper args={[Math.max(...effectiveBoxSize) * 0.8]} />
        </>
      )}
    </group>
  );
}
