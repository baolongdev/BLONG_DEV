"use client";

import { Html, Line } from "@react-three/drei";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { resolveSensorPose } from "../lib/jointFrames";
import {
  PERCEPTION_COLORS,
  d435iFarM,
} from "@/features/pose/constants/perceptionSensorsDefaults";

const FLOOR_Z = 0.015;
/**
 * Trần kéo tia tới sàn (mét). Tia FOV chúc xuống được kéo dài TỚI SÀN kể cả
 * vượt far-plane — để cả 4 góc (①②③④) đều nằm trên mặt đất thành footprint
 * khép kín. Trần này chặn tia gần-ngang (tGround → ∞) phóng quá xa.
 */
const GROUND_CLIP_MAX_M = 6;
const CALIB_RINGS = [1, 2];

const _q = new THREE.Quaternion();
const _off = new THREE.Vector3();
/** world origin = pos + quat · offset(local cam frame) — tâm quang riêng RGB/Depth. */
function offsetOrigin(pos, quat, offset) {
  _q.set(quat[0], quat[1], quat[2], quat[3]);
  _off.set(offset[0], offset[1], offset[2]).applyQuaternion(_q);
  return [pos[0] + _off.x, pos[1] + _off.y, pos[2] + _off.z];
}

function horizontalRing(radius, segments = 64) {
  const pts = [];
  for (let i = 0; i <= segments; i++) {
    const a = (i / segments) * Math.PI * 2;
    pts.push([radius * Math.cos(a), radius * Math.sin(a), 0]);
  }
  return pts;
}

function floorRing(cx, cy, radius, segments = 64) {
  const pts = [];
  for (let i = 0; i <= segments; i++) {
    const a = (i / segments) * Math.PI * 2;
    pts.push([cx + radius * Math.cos(a), cy + radius * Math.sin(a), FLOOR_Z]);
  }
  return pts;
}

function FloorCalibRings({ sensorPos, opacity }) {
  if (!sensorPos) return null;
  const [cx, cy] = sensorPos;
  return (
    <group>
      {CALIB_RINGS.map((r) => (
        <Line
          key={r}
          points={floorRing(cx, cy, r)}
          color={PERCEPTION_COLORS.merged}
          lineWidth={r === 2 ? 1.5 : 1.25}
          transparent
          opacity={opacity * 0.55}
          depthWrite={false}
        />
      ))}
    </group>
  );
}

/**
 * SelfFilterRing — vòng tròn sàn = bán kính occupancy_2d.py's
 * SELF_FILTER_RADIUS_M quanh cảm biến MID360: mọi điểm point cloud RƠI VÀO
 * trong vòng này bị LOẠI khỏi bản đồ 2D (tránh vật đang cầm trên tay — vd
 * thùng gắp bằng box_grip_ik — bị vẽ nhầm thành "vật cản" ngay sát robot).
 * Màu đỏ/cam khác hẳn 2 vòng hiệu chỉnh 1m/2m (FloorCalibRings) để không
 * nhầm là mốc đo — đây là VÙNG CẤM đọc, không phải thước đo khoảng cách.
 */
function SelfFilterRing({ sensorPos, radiusM, opacity }) {
  if (!sensorPos || !(radiusM > 0)) return null;
  const [cx, cy] = sensorPos;
  const ring = floorRing(cx, cy, radiusM);
  return (
    <>
      <Line
        points={ring}
        color="#ef4444"
        lineWidth={1.5}
        dashed
        dashSize={0.08}
        gapSize={0.06}
        transparent
        opacity={Math.min(1, opacity * 1.3)}
        depthWrite={false}
      />
      <Html
        position={[cx, cy + radiusM, FLOOR_Z]}
        center
        distanceFactor={4}
        zIndexRange={[10, 0]}
        pointerEvents="none"
        style={{ pointerEvents: "none" }}
      >
        <div
          style={{
            whiteSpace: "nowrap",
            padding: "1px 6px",
            borderRadius: 4,
            fontSize: 10,
            fontWeight: 600,
            color: "#fff",
            background: "#ef4444cc",
            border: "1px solid #ef4444",
          }}
        >
          Loại LiDAR · {radiusM.toFixed(2)}m
        </div>
      </Html>
    </>
  );
}

/**
 * MID360 quét KHÔNG đối xứng quanh mặt phẳng ngang — trong frame mid360_link là
 * [-52°, +7°] (cảm biến gắn úp ngược). Vẽ nón đối xứng ±29.5° khiến point cloud
 * tràn hẳn ra ngoài nón, trông như cloud tách rời cảm biến.
 */
function LivoxFov({ position, quaternion, vUpDeg, vDownDeg, range, opacity }) {
  const ring = useMemo(() => horizontalRing(range), [range]);
  const up = THREE.MathUtils.degToRad(vUpDeg);
  const down = THREE.MathUtils.degToRad(vDownDeg);

  const wedges = useMemo(() => {
    const lines = [];
    const sectors = [
      { az: 0, up, down },
      { az: Math.PI / 2, up, down },
      { az: Math.PI, up, down },
      { az: (3 * Math.PI) / 2, up, down },
    ];

    for (const { az, up, down } of sectors) {
      const cx = Math.cos(az);
      const cy = Math.sin(az);
      const tipUp = (t) => [
        range * cx * Math.cos(t),
        range * cy * Math.cos(t),
        range * Math.sin(t),
      ];
      lines.push([[0, 0, 0], tipUp(up)]);
      lines.push([[0, 0, 0], tipUp(-down)]);
    }
    return lines;
  }, [range, up, down]);

  return (
    <group position={position} quaternion={quaternion}>
      <Line
        points={ring}
        color={PERCEPTION_COLORS.mid360}
        lineWidth={1.5}
        transparent
        opacity={opacity}
        depthWrite={false}
      />
      {wedges.map((pts, i) => (
        <Line
          key={i}
          points={pts}
          color={PERCEPTION_COLORS.mid360}
          lineWidth={1}
          transparent
          opacity={opacity * 0.85}
          depthWrite={false}
        />
      ))}
      <mesh rotation={[Math.PI / 2, 0, 0]}>
        <ringGeometry args={[range * 0.94, range, 64]} />
        <meshBasicMaterial
          color={PERCEPTION_COLORS.mid360}
          transparent
          opacity={opacity * 0.1}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
    </group>
  );
}

/**
 * CameraFrustum — chóp FOV pinhole được CẮT THEO MẶT ĐẤT (world Z = groundZ).
 *
 * Dựng trong world space: mỗi tia góc từ tâm quang, nếu chạm sàn trước far thì
 * lấy điểm giao sàn (per-ray clip), ngược lại lấy điểm far. Đáy = ground footprint,
 * không còn geometry dưới sàn. optical axis = +X (scene +X forward, +Y left, +Z up).
 */
function CameraFrustum({
  origin,
  quaternion,
  hFovDeg,
  vFovDeg,
  range,
  near = 0, // near-plane (m) từ live stats — >0 ⇒ chóp CỤT, cắt 0–near
  centerDist = null, // "Tâm" (m) từ live stats — vẽ vòng đánh dấu trên trục quang
  groundZ = 0,
  color,
  opacity,
  label,
  showFaces = true,
  showLabel = true,
  active = null, // null = không link HUD; true/false = highlight/mờ theo tab HUD
  onSelect, // click badge góc → đổi tab HUD tương ứng
}) {
  // Highlight theo tab HUD: frustum đang xem đậm lên, cái kia chìm xuống.
  const opacityMul = active == null ? 1 : active ? 1.45 : 0.4;
  const data = useMemo(() => {
    const q = new THREE.Quaternion(
      quaternion[0],
      quaternion[1],
      quaternion[2],
      quaternion[3],
    );
    const o = new THREE.Vector3(origin[0], origin[1], origin[2]);
    const hHalf = THREE.MathUtils.degToRad(hFovDeg / 2);
    const vHalf = THREE.MathUtils.degToRad(vFovDeg / 2);
    const forward = new THREE.Vector3(1, 0, 0).applyQuaternion(q);

    // Tia góc trong khung cam, NORMALIZE → t tính bằng MÉT thật: far cap là mặt
    // cầu bán kính `range`, mọi góc kết thúc đúng cùng khoảng cách (nhất quán với
    // vòng 1m/2m + bán kính LiDAR). Trước đây không normalize (far = mặt phẳng
    // X=range) làm góc chéo dài tới ~1.5× range — góc dưới trượt sàn vượt vòng 2m.
    // Cắt tại Z=groundZ nếu tia chạm sàn trước far (per-ray ground intersection).
    const rayDir = (ah, av) =>
      new THREE.Vector3(1, Math.tan(ah), Math.tan(av))
        .applyQuaternion(q)
        .normalize();
    const clip = (ah, av) => {
      const dir = rayDir(ah, av);
      let t = range;
      if (dir.z < -1e-6) {
        const tGround = (groundZ - o.z) / dir.z;
        // Tia chúc xuống: LUÔN kéo tới sàn (kể cả vượt far) — góc ③④ chạm đất
        // như ①②, đáy frustum = footprint khép kín trên mặt đất. Chỉ chặn bằng
        // GROUND_CLIP_MAX_M cho tia gần ngang.
        if (tGround > 1e-4) t = Math.min(tGround, GROUND_CLIP_MAX_M);
      }
      return o.clone().addScaledVector(dir, t);
    };

    // Thứ tự CCW: right-down → left-down → left-up → right-up (đa giác không tự cắt).
    const angles = [
      [-hHalf, -vHalf],
      [hHalf, -vHalf],
      [hHalf, vHalf],
      [-hHalf, vHalf],
    ];
    const corners = angles.map(([ah, av]) => clip(ah, av));
    const axisEnd = clip(0, 0);

    const apex = [o.x, o.y, o.z];
    const cornerPts = corners.map((c) => [c.x, c.y, c.z]);
    // Khoảng cách thật apex→góc (m) — hiện trên badge ①–④ ("Far · X.Xm")
    const cornerDist = corners.map((c) => c.distanceTo(o));

    // Near-plane (chóp CỤT): 4 điểm near trên CÙNG các tia góc — cùng nguồn
    // geometry với far corners, chỉ khác tham số t = near.
    const nearM = Math.max(0, Number(near) || 0);
    const nearCorners =
      nearM > 0.01
        ? angles.map(([ah, av]) => o.clone().addScaledVector(rayDir(ah, av), nearM))
        : null;
    const nearPts = nearCorners ? nearCorners.map((c) => [c.x, c.y, c.z]) : null;

    // Vòng "Tâm" (center distance) trên trục quang — live stats từ HUD.
    let centerRing = null;
    let centerPos = null;
    const centerM = Number(centerDist) || 0;
    if (centerM > 0.05) {
      const f = rayDir(0, 0);
      const cpt = o.clone().addScaledVector(f, centerM);
      const upv = new THREE.Vector3(0, 0, 1).applyQuaternion(q);
      const leftv = new THREE.Vector3(0, 1, 0).applyQuaternion(q);
      const R = 0.08;
      const ring = [];
      for (let k = 0; k <= 24; k++) {
        const a = (k / 24) * Math.PI * 2;
        ring.push([
          cpt.x + R * (Math.cos(a) * upv.x + Math.sin(a) * leftv.x),
          cpt.y + R * (Math.cos(a) * upv.y + Math.sin(a) * leftv.y),
          cpt.z + R * (Math.cos(a) * upv.z + Math.sin(a) * leftv.z),
        ]);
      }
      centerRing = ring;
      centerPos = [cpt.x, cpt.y, cpt.z];
    }

    let faces = null;
    let baseFaces = null;
    if (showFaces) {
      const tris = [];
      for (let i = 0; i < 4; i++) {
        const c0 = corners[i];
        const c1 = corners[(i + 1) % 4];
        if (nearCorners) {
          // Chóp cụt: mặt bên là quad near→far (2 tam giác)
          const n0 = nearCorners[i];
          const n1 = nearCorners[(i + 1) % 4];
          tris.push(n0.x, n0.y, n0.z, c0.x, c0.y, c0.z, c1.x, c1.y, c1.z);
          tris.push(n0.x, n0.y, n0.z, c1.x, c1.y, c1.z, n1.x, n1.y, n1.z);
        } else {
          tris.push(o.x, o.y, o.z, c0.x, c0.y, c0.z, c1.x, c1.y, c1.z);
        }
      }
      faces = new Float32Array(tris);
      // Đáy footprint trên sàn (tứ giác ①②③④) — fill kín từ CÙNG corners,
      // đậm hơn mặt bên một chút để đọc rõ "vùng sàn camera thấy".
      const [b0, b1, b2, b3] = corners;
      baseFaces = new Float32Array([
        b0.x, b0.y, b0.z, b1.x, b1.y, b1.z, b2.x, b2.y, b2.z,
        b0.x, b0.y, b0.z, b2.x, b2.y, b2.z, b3.x, b3.y, b3.z,
      ]);
    }

    // Nhãn bám theo TRỤC QUANG (không lọt trong lòng FOV), hơi nâng lên.
    const labelAt = o.clone().addScaledVector(forward, 0.55 * range);

    return {
      apex,
      cornerPts,
      baseLoop: [...cornerPts, cornerPts[0]],
      axisEnd: [axisEnd.x, axisEnd.y, axisEnd.z],
      labelPos: [labelAt.x, labelAt.y, labelAt.z + 0.05],
      faces,
      baseFaces,
      cornerDist,
      nearPts,
      nearLoop: nearPts ? [...nearPts, nearPts[0]] : null,
      nearM,
      centerRing,
      centerPos,
      centerM,
    };
  }, [origin, quaternion, hFovDeg, vFovDeg, range, near, centerDist, groundZ, showFaces]);

  // Face mesh build TỪ CÙNG mảng corners với line (data.faces ở trên) — một
  // nguồn geometry duy nhất. Dựng BufferGeometry thật thay vì <bufferAttribute>
  // khai báo: R3F không cấp phát lại attribute khi array đổi ⇒ mặt mờ bị kẹt
  // ở pose cũ, lệch khỏi khung dây (bug đã gặp). Geometry cũ dispose khi thay.
  const facesGeom = useMemo(() => {
    if (!data.faces) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(data.faces, 3));
    return g;
  }, [data]);
  useEffect(() => () => facesGeom?.dispose(), [facesGeom]);

  const baseGeom = useMemo(() => {
    if (!data.baseFaces) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(data.baseFaces, 3));
    return g;
  }, [data]);
  useEffect(() => () => baseGeom?.dispose(), [baseGeom]);

  return (
    <group>
      {data.cornerPts.map((c, i) => (
        <Line
          key={`edge${i}`}
          points={[data.nearPts ? data.nearPts[i] : data.apex, c]}
          color={color}
          lineWidth={1.5}
          transparent
          opacity={opacity * opacityMul}
          depthWrite={false}
        />
      ))}
      {/* Near-plane (chóp cụt) — hình chữ nhật cắt gần từ live "Khoảng" */}
      {data.nearLoop && (
        <Line
          points={data.nearLoop}
          color={color}
          lineWidth={1.5}
          transparent
          opacity={opacity * opacityMul}
          depthWrite={false}
        />
      )}
      {/* Vòng "Tâm" (center distance) trên trục quang */}
      {data.centerRing && (
        <Line
          points={data.centerRing}
          color="#fbbf24"
          lineWidth={1.5}
          transparent
          opacity={Math.min(1, opacity * 1.2) * opacityMul}
          depthWrite={false}
        />
      )}
      {/* Đáy = đa giác giao mặt đất (ground footprint) */}
      <Line
        points={data.baseLoop}
        color={color}
        lineWidth={1.5}
        transparent
        opacity={opacity * opacityMul}
        depthWrite={false}
      />
      {/* Trục quang (đường tâm) — cũng cắt tại sàn */}
      <Line
        points={[data.apex, data.axisEnd]}
        color={color}
        lineWidth={1}
        dashed
        dashSize={0.06}
        gapSize={0.05}
        transparent
        opacity={opacity * 0.85 * opacityMul}
        depthWrite={false}
      />
      {showFaces && facesGeom && (
        <mesh geometry={facesGeom}>
          <meshBasicMaterial
            color={color}
            transparent
            opacity={opacity * 0.13 * opacityMul}
            side={THREE.DoubleSide}
            depthWrite={false}
          />
        </mesh>
      )}
      {/* Vùng sàn camera thấy — đáy footprint fill kín, đậm hơn mặt bên */}
      {showFaces && baseGeom && (
        <mesh geometry={baseGeom}>
          <meshBasicMaterial
            color={color}
            transparent
            opacity={opacity * 0.28 * opacityMul}
            side={THREE.DoubleSide}
            depthWrite={false}
          />
        </mesh>
      )}
      {showLabel && label && (
        <Html
          position={data.labelPos}
          center
          distanceFactor={4}
          zIndexRange={[10, 0]}
          pointerEvents="none"
          style={{ pointerEvents: "none" }}
        >
          <div
            style={{
              whiteSpace: "nowrap",
              padding: "1px 6px",
              borderRadius: 4,
              fontSize: 11,
              fontWeight: 600,
              color: "#fff",
              background: `${color}cc`,
              border: `1px solid ${color}`,
            }}
          >
            {label}
          </div>
        </Html>
      )}
      {/* Đánh số 4 góc far để dễ trao đổi: theo thứ tự corners[]
          ① phải-dưới · ② trái-dưới · ③ trái-trên · ④ phải-trên
          (phải/trái theo hướng nhìn của CAMERA; trên/dưới theo ±vHalf). */}
      {showLabel &&
        data.cornerPts.map((c, i) => (
          <Html
            key={`corner${i}`}
            position={c}
            center
            distanceFactor={4}
            zIndexRange={[10, 0]}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 3,
                cursor: onSelect ? "pointer" : "default",
                opacity: opacityMul >= 1 ? 1 : 0.55,
              }}
              onClick={onSelect}
              role={onSelect ? "button" : undefined}
            >
              <div
                style={{
                  width: 16,
                  height: 16,
                  lineHeight: "14px",
                  textAlign: "center",
                  borderRadius: "50%",
                  fontSize: 10,
                  fontWeight: 700,
                  color: "#fff",
                  background: `${color}dd`,
                  border: "1px solid #fff",
                  flexShrink: 0,
                }}
              >
                {i + 1}
              </div>
              {/* Khoảng cách thật apex→góc từ geometry live */}
              <span
                style={{
                  whiteSpace: "nowrap",
                  fontSize: 9,
                  fontWeight: 600,
                  color,
                  background: "#ffffffcc",
                  borderRadius: 3,
                  padding: "0 3px",
                }}
              >
                Far · {data.cornerDist[i].toFixed(1)}m
              </span>
            </div>
          </Html>
        ))}
      {showLabel && data.nearPts && (
        <Html
          position={data.nearPts[0]}
          center
          distanceFactor={4}
          zIndexRange={[10, 0]}
          pointerEvents="none"
          style={{ pointerEvents: "none" }}
        >
          <span
            style={{
              whiteSpace: "nowrap",
              fontSize: 9,
              fontWeight: 600,
              color,
              background: "#ffffffcc",
              borderRadius: 3,
              padding: "0 3px",
            }}
          >
            Near · {data.nearM.toFixed(1)}m
          </span>
        </Html>
      )}
      {showLabel && data.centerPos && (
        <Html
          position={data.centerPos}
          center
          distanceFactor={4}
          zIndexRange={[10, 0]}
          pointerEvents="none"
          style={{ pointerEvents: "none" }}
        >
          <span
            style={{
              whiteSpace: "nowrap",
              fontSize: 9,
              fontWeight: 600,
              color: "#92600a",
              background: "#fbbf24cc",
              borderRadius: 3,
              padding: "0 3px",
            }}
          >
            Tâm {data.centerM.toFixed(2)}m
          </span>
        </Html>
      )}
    </group>
  );
}

const SENSOR_PARENTS = ["torso_link", "torso", "head"];

/**
 * SensorFov3D — LIVOX-MID360 + D435i FOV aligned to URDF mounts and floor 1m/2m scale.
 */
export default function SensorFov3D({
  joints,
  perception,
  showMid360 = true,
  showD435i = true,
  showD435iColor = true,
  showFovFaces = false,
  showFovLabels = true,
  showMerged = false,
  showFloorRings = true,
  displayRange = 2,
  opacity = 0.55,
  depthStats = null, // {min, max, center} (m) — live từ HUD stream (useD435iStream)
  activeStream = null, // "depth" | "color" — tab HUD đang xem → highlight frustum
  onSelectSensor, // click badge góc → đổi tab HUD
  // Bán kính loại điểm quanh MID360 (m) — occupancy_2d.py's SELF_FILTER_RADIUS_M
  // qua /occupancy2d/status (MappingViewer3D poll). 0/chưa có dữ liệu = không vẽ.
  selfFilterRadiusM = 0,
}) {
  const mid = perception?.livox_mid360;
  const cam = perception?.d435i;
  if (!mid || !cam) return null;

  const midPose = resolveSensorPose(joints, "mid360", SENSOR_PARENTS, mid.mount);
  if (!midPose) return null;

  const d435Pose = resolveSensorPose(joints, "d435", SENSOR_PARENTS, cam.mount);

  // Trong frame mid360_link, MID360 (gắn úp ngược) quét [-52°, +7°] — lệch
  // XUỐNG, không đối xứng.
  const vRange = mid.fov?.vertical_range_deg;
  const vDown = Math.abs(vRange?.[0] ?? -52);
  const vUp = vRange?.[1] ?? 7;

  // Depth (rộng) + RGB (hẹp) — mỗi frustum ở tâm quang riêng, chung hướng nghiêng.
  const depthH = cam.fov?.horizontal_fov_deg ?? 87;
  const depthV = cam.fov?.vertical_fov_deg ?? 58;
  const colorH = cam.color_fov?.horizontal_fov_deg ?? 69;
  const colorV = cam.color_fov?.vertical_fov_deg ?? 42;
  const optical = cam.optical || {};
  const depthOff = optical.depth_optical_offset || [0, 0, 0];
  const colorOff = optical.color_optical_offset || [0, 0, 0];

  const range = Math.max(0.5, displayRange);
  // Far camera (mét) — hằng số đặt tên + clamp theo tầm hiệu dụng D435i,
  // dùng chung với số "Far Plane" ở panel Debug FOV.
  const camRange = d435iFarM(displayRange);
  // Far/near/tâm frustum Depth = live stats (cùng source với HUD) — fallback
  // camRange khi chưa có frame. Far clamp bằng trần ground-clip.
  const depthFar = depthStats?.max
    ? Math.min(Math.max(0.8, depthStats.max), GROUND_CLIP_MAX_M)
    : camRange;
  const depthOrigin = d435Pose
    ? offsetOrigin(d435Pose.pos, d435Pose.quat, depthOff)
    : null;
  const colorOrigin = d435Pose
    ? offsetOrigin(d435Pose.pos, d435Pose.quat, colorOff)
    : null;
  return (
    <group>
      {showFloorRings && (
        <FloorCalibRings sensorPos={midPose.pos} opacity={opacity} />
      )}

      {/* Vòng loại điểm gần cảm biến (xem docstring SelfFilterRing). Caller ở
          MappingViewer3D truyền selfFilterRadiusM từ trước nhưng component này
          chưa từng render nó — nối vào để vòng đỏ hiện cùng FOV như dự định. */}
      <SelfFilterRing sensorPos={midPose.pos} radiusM={selfFilterRadiusM} opacity={opacity} />

      {showMid360 && (
        <LivoxFov
          position={midPose.pos}
          quaternion={midPose.quat}
          vUpDeg={vUp}
          vDownDeg={vDown}
          range={range}
          opacity={opacity}
        />
      )}

      {showD435i && d435Pose && depthOrigin && (
        <CameraFrustum
          origin={depthOrigin}
          quaternion={d435Pose.quat}
          hFovDeg={depthH}
          vFovDeg={depthV}
          range={depthFar}
          near={depthStats?.min || 0}
          centerDist={depthStats?.center || null}
          groundZ={FLOOR_Z}
          color={PERCEPTION_COLORS.d435i}
          opacity={opacity}
          label=""
          active={activeStream ? activeStream === "depth" : null}
          onSelect={onSelectSensor ? () => onSelectSensor("depth") : undefined}
          showFaces={showFovFaces}
          showLabel={showFovLabels}
        />
      )}

      {showD435iColor && d435Pose && colorOrigin && (
        <CameraFrustum
          origin={colorOrigin}
          quaternion={d435Pose.quat}
          hFovDeg={colorH}
          vFovDeg={colorV}
          range={camRange}
          groundZ={FLOOR_Z}
          color={PERCEPTION_COLORS.d435iRgb}
          opacity={opacity}
          label=""
          active={activeStream ? activeStream === "color" : null}
          onSelect={onSelectSensor ? () => onSelectSensor("color") : undefined}
          showFaces={showFovFaces}
          showLabel={showFovLabels}
        />
      )}

      {showMerged && (
        <LivoxFov
          position={midPose.pos}
          quaternion={midPose.quat}
          vUpDeg={vUp}
          vDownDeg={vDown}
          range={range * 1.02}
          opacity={opacity * 0.3}
        />
      )}

    </group>
  );
}