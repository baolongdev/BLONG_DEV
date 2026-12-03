/**
 * Skeleton3D
 * Renders the FK skeleton.
 */
import { Billboard, Line, Outlines, Text, useCursor } from "@react-three/drei";
import { useMemo, useState } from "react";
import * as THREE from "three";
import { jointPosition } from "../lib/jointFrames";

const LABEL_FONT_SIZE = 0.02;
// Offset của nhãn so với tâm khớp, tính trong KHÔNG GIAN MÀN HÌNH (billboard local):
//   x = phải, y = lên. Nhờ billboard nên các giá trị này luôn nhất quán trên màn
//   hình dù camera xoay thế nào (hết "quay sai hướng" + "sai vị trí").
const LABEL_DX = 0.05; // đẩy nhãn sang bên (trái/phải) để rời khỏi khớp
const LABEL_DX_CENTER = 0.045;

function labelSideForJoint(name) {
  if (/^l_/.test(name)) return "left";
  if (/^r_/.test(name)) return "right";
  return "center";
}

/**
 * Độ lệch dọc (theo màn hình) cho từng loại khớp để giãn các nhãn nằm sát nhau
 * (cụm vai, cột sống, cổ chân...) → giảm chồng chữ.
 */
function labelHeightForJoint(name) {
  if (name.includes("shoulder_pitch")) return 0.05;
  if (name.startsWith("waist_")) return 0.028;
  if (name.includes("ankle_roll")) return -0.03;
  if (name.includes("ankle_pitch")) return 0.03;
  if (name === "head" || name === "neck") return 0.05;
  if (name === "pelvis" || name === "torso") return 0.03;
  return 0.028;
}

/**
 * Nhãn billboard (luôn quay mặt về camera):
 *   - dx/dy: vị trí nhãn lệch theo màn hình (không phụ thuộc góc camera)
 *   - leader line: nối tâm khớp [0,0,0] → điểm đặt nhãn
 *   - anchorX: neo cạnh trong của chữ về phía khớp để đường nối gọn
 */
function computeJointLabelLayout(name) {
  const side = labelSideForJoint(name);
  const dy = labelHeightForJoint(name);

  let dx;
  let anchorX;
  if (side === "left") {
    dx = -LABEL_DX;
    anchorX = "right";
  } else if (side === "right") {
    dx = LABEL_DX;
    anchorX = "left";
  } else {
    dx = LABEL_DX_CENTER;
    anchorX = "left";
  }

  return {
    lineEnd: [dx, dy, 0],
    anchorX,
  };
}

function BoneSegment({ start, end, color, boneWidth = 1, boneGlow = true }) {
  const { points, length } = useMemo(() => {
    const s = jointPosition(start) || start;
    const e = jointPosition(end) || end;
    const sx = Array.isArray(s) ? s[0] : 0;
    const sy = Array.isArray(s) ? s[1] : 0;
    const sz = Array.isArray(s) ? s[2] : 0;
    const ex = Array.isArray(e) ? e[0] : 0;
    const ey = Array.isArray(e) ? e[1] : 0;
    const ez = Array.isArray(e) ? e[2] : 0;

    const ax = (typeof sx === "number" && isFinite(sx)) ? sx : 0;
    const ay = (typeof sy === "number" && isFinite(sy)) ? sy : 0;
    const az = (typeof sz === "number" && isFinite(sz)) ? sz : 0;
    const bx = (typeof ex === "number" && isFinite(ex)) ? ex : 0;
    const by = (typeof ey === "number" && isFinite(ey)) ? ey : 0;
    const bz = (typeof ez === "number" && isFinite(ez)) ? ez : 0;

    const a = new THREE.Vector3(ax, ay, az);
    const b = new THREE.Vector3(bx, by, bz);
    const len = a.distanceTo(b);
    return { points: [a.toArray(), b.toArray()], length: len };
  }, [start, end]);

  const safeLen = isFinite(length) ? length : 0;
  if (safeLen < 1e-6) return null;

  // Softer, thinner bones for engineering-overlay look (less harsh, less overlap artifacts)
  const thick = safeLen > 0.12 ? 2.2 : 1.6;
  const glow = safeLen > 0.12 ? 3.2 : 2.4;

  return (
    <group>
      {boneGlow && (
        <Line
          points={points}
          color={color}
          lineWidth={glow * boneWidth}
          transparent
          opacity={0.18}
          depthTest={false}
          renderOrder={10}
        />
      )}
      <Line
        points={points}
        color={color}
        lineWidth={thick * boneWidth}
        transparent
        opacity={0.95}
        depthTest={false}
        renderOrder={10}
      />
    </group>
  );
}

function JointSphere({
  name,
  position,
  color,
  highlighted,
  jointRadius = 0.009,
  onHover,
  onPointerMove,
}) {
  const [hovered, setHovered] = useState(false);
  const active = hovered || highlighted;
  useCursor(active);

  const handlers = {
    onPointerOver: (e) => {
      e.stopPropagation();
      setHovered(true);
      onHover?.(name, e.nativeEvent);
    },
    onPointerMove: (e) => {
      e.stopPropagation();
      onPointerMove?.(name, e.nativeEvent);
    },
    onPointerOut: (e) => {
      e.stopPropagation();
      setHovered(false);
      onHover?.(null);
    },
  };

  const scale = highlighted ? 1.22 : hovered ? 1.1 : 1;

  return (
    <group position={position}>
      <mesh scale={scale} renderOrder={10} {...handlers}>
        <sphereGeometry args={[jointRadius, 10, 10]} />
        <meshBasicMaterial
          color={color}
          transparent
          opacity={active ? 1 : 0.92}
          depthTest={false}
        />
        {active && (
          <Outlines thickness={0.014} color="#f8fbff" screenspace opacity={0.9} />
        )}
      </mesh>
      <mesh visible={false} {...handlers}>
        <sphereGeometry args={[jointRadius * 2.45, 8, 8]} />
        <meshBasicMaterial transparent opacity={0} />
      </mesh>
    </group>
  );
}

export default function Skeleton3D({
  joints,
  bones,
  colorForJoint,
  colorForBone,
  fallbackColor = "#94a3b8",
  highlightedJoint = null,
  jointRadius = 0.0065,
  boneWidth = 1,
  boneGlow = true,
  onHover,
  onPointerMove,
  showLabels = true,   // show node names in 3D
}) {
  const jointNames = useMemo(() => [...new Set(bones.flat())], [bones]);

  return (
    <group>
      {bones.map(([a, b], i) => {
        const start = jointPosition(joints[a]);
        const end = jointPosition(joints[b]);
        if (!start || !end) return null;
        const color = colorForBone?.(a, b) ?? colorForJoint?.(b) ?? fallbackColor;
        return (
          <BoneSegment
            key={`bone-${i}`}
            start={start}
            end={end}
            color={color}
            boneWidth={boneWidth}
            boneGlow={boneGlow}
          />
        );
      })}

      {jointNames.map((name) => {
        const pos = jointPosition(joints[name]);
        if (!pos) return null;
        const color = colorForJoint?.(name) ?? fallbackColor;
        const { lineEnd, anchorX } = computeJointLabelLayout(name);

        return (
          <group key={name} position={pos}>
            <JointSphere
              name={name}
              position={[0, 0, 0]}
              color={color}
              highlighted={highlightedJoint === name}
              jointRadius={jointRadius}
              onHover={onHover}
              onPointerMove={onPointerMove}
            />
            {showLabels && (
              <Billboard>
                <Line
                  points={[[0, 0, 0], lineEnd]}
                  color="#000000"
                  lineWidth={1.5}
                  transparent
                  opacity={0.9}
                  depthTest={false}
                  renderOrder={24}
                />
                <Text
                  position={lineEnd}
                  fontSize={LABEL_FONT_SIZE}
                  color="#000000"
                  anchorX={anchorX}
                  anchorY="middle"
                  renderOrder={25}
                  material-depthTest={false}
                  material-depthWrite={false}
                  outlineWidth={0.0015}
                  outlineColor="#ffffff"
                >
                  {name}
                </Text>
              </Billboard>
            )}
          </group>
        );
      })}
    </group>
  );
}

export function jointsToScene(joints, mapper) {
  const out = {};
  for (const [name, frame] of Object.entries(joints)) {
    const pos = jointPosition(frame);
    if (pos) out[name] = mapper(pos);
  }
  return out;
}