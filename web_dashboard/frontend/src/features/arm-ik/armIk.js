import { JOINT_LIMITS } from "@/core/robot/joints";
import { ROBOT_BASE_HEIGHT } from "@/features/pose/scene/lib/coords";

export const ARM_IK_JOINTS = {
  left: [15, 16, 17, 18, 19, 20, 21],
  right: [22, 23, 24, 25, 26, 27, 28],
};

export const ARM_IK_LABELS = [
  "Shoulder pitch",
  "Shoulder roll",
  "Shoulder yaw",
  "Elbow",
  "Wrist roll",
  "Wrist pitch",
  "Wrist yaw",
];

export const DEFAULT_BOX_SIZE = [0.24, 0.36, 0.15];
// (2026-08-20) 0.05m → 0.10m: đo thật trên robot thấy tay vẫn gần như chạm
// sát mặt thùng ở chế độ "mở" (open) — tăng gấp đôi khoảng hở cho rõ ràng
// không chạm.
// (2026-08-21) 0.10m → 0.09m: test thật lại thấy 10cm hơi rộng — hạ nhẹ.
// KHÔNG hạ sâu hơn (thử 0.07m trước, phải revert): giá trị này CŨNG là bán
// kính "anchor" cho chế độ đóng (solveBoxGripIk's close mode) — hạ xuống
// 0.07m làm anchor co lại, ăn vào đúng phần dư mà CLOSE_SHOULDER_ROLL_FOLD_RAD
// (17°, xem bên dưới) cần để bù vị trí khi khép — 0.07m+17° làm chế độ đóng
// FAIL THẬT (positionErrorM 0.049m > CLOSED_POSITION_TOLERANCE_M=0.04m, đã đo
// bằng solveBoxGripIk({armMode:"close"}) trực tiếp, không phải qua bản test
// tự dựng lại pipeline). 0.09m+17° có biên an toàn ~19% (0.0326m). Đổi 1 hằng
// số này thì PHẢI quét lại chế độ đóng cùng CLOSE_SHOULDER_ROLL_FOLD_RAD —
// hai hằng số này ràng buộc lẫn nhau, không tune độc lập.
export const OPEN_GRIP_CLEARANCE_M = 0.09;
export const ARM_RELEASE_Q = {
  left: [0.3, 0.2, 0, 1.0, 0, 0, 0],
  right: [0.3, -0.2, 0, 1.0, 0, 0, 0],
};
export const ARM_MAX_REACH_M = 0.54;
export const ARM_SIDES = ["left", "right"];

// (2026-08-21) Giới hạn góc dang vai khi thùng ở gần thân — theo yêu cầu.
// boxGripTargets() (bên dưới) offset điểm nắm ra ±Y CỤC BỘ một lượng CỐ ĐỊNH
// (nửa rộng thùng + khoảng hở), không quan tâm thùng đang xa/gần vai bao
// nhiêu — cùng lượng lệch trái-phải đó, thùng càng gần vai thì góc dang vai
// cần để với tới càng LỚN (hình học đơn giản: atan(offset / khoảng_cách)).
// Đo thật: box mặc định (~0.31m tới vai) → ~41°, box sát ngực hơn (~0.18m,
// đúng ca người dùng báo lỗi) → ~56° và IK KHÔNG HỘI TỤ ("chưa tới điểm
// nắm"), tay bị "banh ngang" nhìn không tự nhiên dù trước đó vẫn chấp nhận
// được. Chọn 40° làm trần — giữ gần nguyên hành vi ở khoảng cách mặc định
// (~41°, nhỉnh hơn chút không đáng kể), chỉ THỰC SỰ co offset lại khi thùng
// tiến gần hơn — cùng ý "box càng gần torso → hand targets càng thu vào
// trong" người dùng mô tả.
export const MAX_SHOULDER_ABDUCTION_RAD = (40 * Math.PI) / 180;

// Cấu hình solveBoxGripIk() (cuối file) — DUY NHẤT một bản (ArmIkPage.jsx
// import lại từ đây, không tự định nghĩa riêng nữa) để mọi nơi giải IK theo
// thùng (ArmIkPage.jsx, JointControl.jsx's "Giải IK theo thùng detect") dùng
// CHUNG — tránh lệch nhau như đã gặp thật (Mapping từng gọi solveArmIk() trần,
// thiếu mode="axis"/jointLimits/dung sai/seed liên tục nên ra nghiệm khác hẳn
// trang Arm IK cho CÙNG một thùng).
// Exploratory solver-dispatch limit widened to 40 mm on 2026-10-23 at operator
// request. Physical approach success is evaluated separately from this gate.
export const IK_POSITION_TOLERANCE_M = 0.040;
// Axis error is measured at the palm task frame. Exploratory IK gate widened
// to 40 deg on 2026-10-23 at operator request. This is not the paper's physical
// approach-success threshold (10 deg in the frozen outcome contract).
export const IK_ORIENTATION_TOLERANCE_RAD = 40 * Math.PI / 180;
export const CLOSED_POSITION_TOLERANCE_M = 0.04;
export const CONTROLLED_JOINTS = {
  left: [15, 16, 17, 18, 19, 21],
  right: [22, 23, 24, 25, 26, 28],
};
const SHOULDER_YAW_LIMIT_RAD = Math.PI / 3;

const DEG_TO_RAD = Math.PI / 180;
// (2026-08-20) Tăng — chế độ "đóng" khép vai lại từ tư thế anchor (mở) trước
// khi giải nghiệm 0-clearance thật (xem solveBoxGripIk bên dưới), nhưng 3°
// (PI/60 cũ) gần như không thấy khác biệt — hai tay vẫn "banh to" như tư thế
// mở, không giống đang ôm/khép sát thùng. ĐÃ QUÉT SỐ với thùng mặc định
// (DEFAULT_BOX_SIZE): sai số vị trí KHÔNG tăng đơn điệu theo độ khép — giảm
// dần rồi mới tăng lại (elbow/wrist-yaw, 2 khớp còn tự do, bù hình học khác
// nhau ở mỗi góc khép) — 14° là đáy của đường cong.
//
// (2026-08-21) Khép thêm theo yêu cầu (test thật thấy hai tay vẫn chưa đủ sát
// thùng) — QUÉT LẠI SỐ ở box mặc định trước khi tăng (đúng cảnh báo ở trên),
// TẠI OPEN_GRIP_CLEARANCE_M lúc đo (0.10m, xem hằng số đó — SỐ NÀY PHỤ THUỘC
// giá trị đó, hai hằng số ràng buộc lẫn nhau, đổi một cái phải quét lại cả
// hai): 17° → positionErrorM 0.0245 (còn dư ~40% so với
// CLOSED_POSITION_TOLERANCE_M=0.04), 19° → 0.038 (chỉ còn dư ~5%, sát ngưỡng),
// 20° → 0.0445 ĐÃ FAIL. Chọn 17° (đầu dưới của khoảng 3-5° yêu cầu) để còn
// biên an toàn — nếu thử trên robot vẫn thấy chưa đủ khép, có thể tăng tới
// ~19° nhưng đang rất sát ngưỡng hội tụ, không nên vượt quá nếu chưa quét lại.
// Retuned from 17° to 10° after moving the IK endpoint from the palm-joint
// origin to the center of the complete rubber-hand mesh. The longer terminal
// link changes the elbow/shoulder compensation geometry substantially.
export const CLOSE_SHOULDER_ROLL_FOLD_RAD = 10 * DEG_TO_RAD;
// (2026-08-20) Nới rộng — dải cũ (band ±8°, tâm 17-32°) quá hẹp, khiến IK
// "chưa hội tụ"/"ngoài tầm với" với nhiều thùng detect thật (tâm/hướng lệch
// khỏi giả định "thùng đặt ngay ngắn trước mặt"). Band ±20° (rộng gấp 2.5
// lần) + tâm 12-38° (rộng hơn cả 2 đầu) cho solver nhiều chỗ xoay vai hơn
// để thực sự chạm điểm nắm, thay vì kẹt cứng ở một dải góc hẹp "tư thế đẹp".
const OPEN_SHOULDER_ROLL_BAND_DEG = 20;
const OPEN_SHOULDER_ROLL_MIN_WIDTH_M = 0.2;
const OPEN_SHOULDER_ROLL_MAX_WIDTH_M = 0.6;
const OPEN_SHOULDER_ROLL_MIN_DEG = 12;
const OPEN_SHOULDER_ROLL_MAX_DEG = 38;

export function shoulderRollLimitsForBoxWidth({ side, boxWidth }) {
  const safeWidth = Number.isFinite(boxWidth)
    ? boxWidth
    : DEFAULT_BOX_SIZE[1];
  const widthRatio = Math.max(0, Math.min(
    1,
    (safeWidth - OPEN_SHOULDER_ROLL_MIN_WIDTH_M)
      / (OPEN_SHOULDER_ROLL_MAX_WIDTH_M - OPEN_SHOULDER_ROLL_MIN_WIDTH_M),
  ));
  const centerDeg = OPEN_SHOULDER_ROLL_MIN_DEG
    + widthRatio * (OPEN_SHOULDER_ROLL_MAX_DEG - OPEN_SHOULDER_ROLL_MIN_DEG);
  const low = (centerDeg - OPEN_SHOULDER_ROLL_BAND_DEG) * DEG_TO_RAD;
  const high = (centerDeg + OPEN_SHOULDER_ROLL_BAND_DEG) * DEG_TO_RAD;

  return side === "right"
    ? { min: -high, max: -low }
    : { min: low, max: high };
}

const I3 = [
  [1, 0, 0],
  [0, 1, 0],
  [0, 0, 1],
];

// Chuỗi URDF giống frontend/src/core/robot/kinematics.js. Solver giữ chân và
// eo ở 0 rad, nên torso là frame cố định của robot đứng thẳng.
const ARM_CHAIN = {
  left: [
    { xyz: [0.0039563, 0.10022, 0.23778], rpy: [0.27931, 0, 0], axis: [0, 1, 0] },
    { xyz: [0, 0.038, -0.013831], rpy: [-0.27925, 0, 0], axis: [1, 0, 0] },
    { xyz: [0, 0.00624, -0.1032], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.015783, 0, -0.080518], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.1, 0.00188791, -0.01], rpy: [0, 0, 0], axis: [1, 0, 0] },
    { xyz: [0.038, 0, 0], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.046, 0, 0], rpy: [0, 0, 0], axis: [0, 0, 1] },
    // Fixed joint from g1_29dof.urdf: wrist-yaw link -> rubber-hand palm.
    // This makes the palm, rather than the wrist, the IK task frame.
    // Wrist -> palm fixed joint plus the center of the rubber-hand mesh.
    { xyz: [0.1074147, -0.0116273, 0.0102105], rpy: [0, 0, 0], axis: null },
  ],
  right: [
    { xyz: [0.0039563, -0.10021, 0.23778], rpy: [-0.27931, 0, 0], axis: [0, 1, 0] },
    { xyz: [0, -0.038, -0.013831], rpy: [0.27925, 0, 0], axis: [1, 0, 0] },
    { xyz: [0, -0.00624, -0.1032], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.015783, 0, -0.080518], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.1, -0.00188791, -0.01], rpy: [0, 0, 0], axis: [1, 0, 0] },
    { xyz: [0.038, 0, 0], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.046, 0, 0], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.1074140, 0.0116273, 0.0102105], rpy: [0, 0, 0], axis: null },
  ],
};

const cloneR = (R) => R.map((row) => [...row]);
const transform = (R = I3, t = [0, 0, 0]) => ({ R: cloneR(R), t: [...t] });

function matmul(A, B) {
  return A.map((row) => B[0].map((_, j) =>
    row[0] * B[0][j] + row[1] * B[1][j] + row[2] * B[2][j],
  ));
}

function transpose(A) {
  return A[0].map((_, i) => A.map((row) => row[i]));
}

function matvec(A, v) {
  return A.map((row) => row[0] * v[0] + row[1] * v[1] + row[2] * v[2]);
}

function compose(A, B) {
  const bt = matvec(A.R, B.t);
  return {
    R: matmul(A.R, B.R),
    t: [A.t[0] + bt[0], A.t[1] + bt[1], A.t[2] + bt[2]],
  };
}

const trans = (x, y, z) => transform(I3, [x, y, z]);

function rotX(a) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return transform([[1, 0, 0], [0, c, -s], [0, s, c]]);
}

function rotY(a) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return transform([[c, 0, s], [0, 1, 0], [-s, 0, c]]);
}

function rotZ(a) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return transform([[c, -s, 0], [s, c, 0], [0, 0, 1]]);
}

function rotAxis(axis, angle) {
  if (axis[0]) return rotX(angle);
  if (axis[1]) return rotY(angle);
  return rotZ(angle);
}

export function rotationFromRpy([roll = 0, pitch = 0, yaw = 0]) {
  return matmul(rotZ(yaw).R, matmul(rotY(pitch).R, rotX(roll).R));
}

export function rpyFromRotation(R) {
  const pitch = Math.asin(Math.max(-1, Math.min(1, -R[2][0])));
  const cp = Math.cos(pitch);
  if (Math.abs(cp) > 1e-7) {
    return [
      Math.atan2(R[2][1], R[2][2]),
      pitch,
      Math.atan2(R[1][0], R[0][0]),
    ];
  }
  return [0, pitch, Math.atan2(-R[0][1], R[1][1])];
}

function fixedRpy(rpy) {
  return transform(rotationFromRpy(rpy));
}

function rotationLog(R) {
  const cosAngle = Math.max(-1, Math.min(1, (R[0][0] + R[1][1] + R[2][2] - 1) / 2));
  const angle = Math.acos(cosAngle);
  const skew = [
    R[2][1] - R[1][2],
    R[0][2] - R[2][0],
    R[1][0] - R[0][1],
  ];
  if (angle < 1e-7) return skew.map((v) => v / 2);
  const sinAngle = Math.sin(angle);
  if (Math.abs(sinAngle) < 1e-7) {
    return skew.map((v) => (angle / 2) * Math.sign(v || 1));
  }
  const scale = angle / (2 * sinAngle);
  return skew.map((v) => v * scale);
}

function norm(v) {
  return Math.hypot(...v);
}

function dot(a, b) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross(a, b) {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function rotationXAxis(R) {
  return [R[0][0], R[1][0], R[2][0]];
}

function orientationErrorMagnitude(mode, orientationError) {
  if (mode === "axis") {
    return 2 * Math.asin(Math.min(1, norm(orientationError) / 2));
  }
  return norm(orientationError);
}

function resolvedJointLimit(jointId, solverJointLimits = null) {
  const mechanical = JOINT_LIMITS[jointId] || { min: -Math.PI, max: Math.PI };
  const requested = solverJointLimits?.[jointId];
  return requested
    ? {
      min: Math.max(mechanical.min, requested.min),
      max: Math.min(mechanical.max, requested.max),
    }
    : mechanical;
}

function clampJoint(jointId, q, solverJointLimits = null) {
  const limit = resolvedJointLimit(jointId, solverJointLimits);
  return Math.max(limit.min, Math.min(limit.max, q));
}

function torsoFrame() {
  let frame = transform(I3, [0, 0, ROBOT_BASE_HEIGHT]);
  frame = compose(frame, trans(-0.0039635, 0, 0.035));
  frame = compose(frame, trans(0, 0, 0.019));
  return frame;
}

export function armForwardKinematics(side, q) {
  const chain = ARM_CHAIN[side] || ARM_CHAIN.left;
  let frame = torsoFrame();
  const frames = [];

  for (let i = 0; i < chain.length; i++) {
    const part = chain[i];
    frame = compose(frame, trans(...part.xyz));
    frame = compose(frame, fixedRpy(part.rpy));
    if (part.axis) frame = compose(frame, rotAxis(part.axis, q[i] || 0));
    frames.push({ R: cloneR(frame.R), t: [...frame.t] });
  }

  return {
    position: [...frame.t],
    rotation: cloneR(frame.R),
    frames,
  };
}

export function wristRollToAlignZ(side, q) {
  const ids = ARM_IK_JOINTS[side];
  const chain = ARM_CHAIN[side];
  let frame = torsoFrame();

  for (let i = 0; i < 4; i++) {
    const part = chain[i];
    frame = compose(frame, trans(...part.xyz));
    frame = compose(frame, fixedRpy(part.rpy));
    if (part.axis) frame = compose(frame, rotAxis(part.axis, q[i] || 0));
  }

  const wrist = chain[4];
  frame = compose(frame, trans(...wrist.xyz));
  frame = compose(frame, fixedRpy(wrist.rpy));
  const axis = matvec(frame.R, wrist.axis);
  const currentZ = matvec(matmul(frame.R, rotAxis(wrist.axis, q[4] || 0).R), [0, 0, 1]);
  const worldZ = [0, 0, 1];
  const axisLen = norm(axis);

  // Delta rotation about the wrist-roll axis needed to align currentZ with
  // worldZ; 0 means "stay put" when the axis is (near-)parallel to worldZ and
  // the projection degenerates, since `current + target` below is a delta add.
  let target = 0;
  if (axisLen > 1e-9) {
    const axisHat = axis.map((value) => value / axisLen);
    const zPerp = currentZ.map((value, index) => value - dot(axisHat, currentZ) * axisHat[index]);
    const wPerp = worldZ.map((value, index) => value - dot(axisHat, worldZ) * axisHat[index]);
    const zPerpLen = norm(zPerp);
    const wPerpLen = norm(wPerp);
    if (zPerpLen > 1e-9 && wPerpLen > 1e-9) {
      target = Math.atan2(
        dot(cross(axisHat, currentZ), wPerp) / (zPerpLen * wPerpLen),
        dot(zPerp, wPerp) / (zPerpLen * wPerpLen),
      );
    }
  }

  const limit = JOINT_LIMITS[ids[4]] || { min: -Math.PI, max: Math.PI };
  const current = q[4] || 0;
  const candidates = [target, target + Math.PI, target - Math.PI]
    .map((value) => Math.max(limit.min, Math.min(limit.max, current + value)));

  let bestAngle = current;
  let bestError = Infinity;
  let bestTravel = Infinity;
  for (const candidate of candidates) {
    const rotatedZ = matvec(
      matmul(frame.R, rotAxis(wrist.axis, candidate).R),
      [0, 0, 1],
    );
    const error = Math.acos(Math.max(-1, Math.min(1, dot(rotatedZ, worldZ))));
    const travel = Math.abs(candidate - current);
    if (
      error < bestError - 1e-9
      || (Math.abs(error - bestError) <= 1e-9 && travel < bestTravel)
    ) {
      bestAngle = candidate;
      bestError = error;
      bestTravel = travel;
    }
  }

  return { angle: bestAngle, errorRad: bestError };
}

export function armTargetDistanceFromShoulder(side, targetPosition) {
  const shoulderPosition = armForwardKinematics(side, Array(7).fill(0)).frames[0].t;
  return norm(targetPosition.map((value, index) => value - shoulderPosition[index]));
}

export function armTargetsOutsideReach(gripTargets) {
  return ["left", "right"].some((side) => {
    const targetPosition = gripTargets?.[side]?.position;
    return !Array.isArray(targetPosition)
      || armTargetDistanceFromShoulder(side, targetPosition) > ARM_MAX_REACH_M;
  });
}

export function targetMatrixFromPose(position, rpy) {
  const R = rotationFromRpy(rpy);
  return [
    [R[0][0], R[0][1], R[0][2], position[0]],
    [R[1][0], R[1][1], R[1][2], position[1]],
    [R[2][0], R[2][1], R[2][2], position[2]],
    [0, 0, 0, 1],
  ];
}

function solveLinearSystem(A, b) {
  const n = b.length;
  const aug = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let row = col + 1; row < n; row++) {
      if (Math.abs(aug[row][col]) > Math.abs(aug[pivot][col])) pivot = row;
    }
    if (Math.abs(aug[pivot][col]) < 1e-10) return null;
    [aug[col], aug[pivot]] = [aug[pivot], aug[col]];
    const div = aug[col][col];
    for (let j = col; j <= n; j++) aug[col][j] /= div;
    for (let row = 0; row < n; row++) {
      if (row === col) continue;
      const factor = aug[row][col];
      for (let j = col; j <= n; j++) aug[row][j] -= factor * aug[col][j];
    }
  }
  return aug.map((row) => row[n]);
}

function taskError(current, targetPosition, targetRotation, mode) {
  const positionError = targetPosition.map((v, i) => v - current.position[i]);
  let orientationError = [];
  if (mode === "pose") {
    orientationError = rotationLog(matmul(targetRotation, transpose(current.rotation)));
  } else if (mode === "axis") {
    const targetAxis = rotationXAxis(targetRotation);
    const currentAxis = rotationXAxis(current.rotation);
    orientationError = targetAxis.map((value, index) => value - currentAxis[index]);
  }
  return { positionError, orientationError };
}

function scoreSolution(
  current,
  targetPosition,
  targetRotation,
  mode,
  orientationWeight,
) {
  const { positionError, orientationError } = taskError(
    current,
    targetPosition,
    targetRotation,
    mode,
  );
  const orientationErrorRad = orientationErrorMagnitude(mode, orientationError);
  return {
    positionErrorM: norm(positionError),
    orientationErrorRad,
    score: norm(positionError)
      + (mode === "point" ? 0 : orientationWeight * orientationErrorRad),
  };
}

function solveFromSeed({
  side,
  seed,
  activeJointIndices,
  jointLimits,
  targetPosition,
  targetRotation,
  mode,
  orientationWeight,
  maxIterations,
  damping,
}) {
  const ids = ARM_IK_JOINTS[side];
  const q = seed.map((v, i) => clampJoint(ids[i], v, jointLimits));
  const dimension = mode === "point" ? 3 : 6;
  const eps = 1e-4;

  for (let iteration = 0; iteration < maxIterations; iteration++) {
    const current = armForwardKinematics(side, q);
    const { positionError, orientationError } = taskError(
      current,
      targetPosition,
      targetRotation,
      mode,
    );
    const positionErrorM = norm(positionError);
    const orientationErrorRad = orientationErrorMagnitude(mode, orientationError);
    if (positionErrorM < 0.004 && (mode === "point" || orientationErrorRad < 0.035)) break;

    const error = mode !== "point"
      ? [...positionError, ...orientationError.map((v) => v * orientationWeight)]
      : positionError;
    const J = Array.from(
      { length: dimension },
      () => Array(activeJointIndices.length).fill(0),
    );

    for (let activeIndex = 0; activeIndex < activeJointIndices.length; activeIndex++) {
      const joint = activeJointIndices[activeIndex];
      const perturbed = [...q];
      perturbed[joint] += eps;
      const next = armForwardKinematics(side, perturbed);
      for (let row = 0; row < 3; row++) {
        J[row][activeIndex] = (next.position[row] - current.position[row]) / eps;
      }
      if (mode !== "point") {
        const deltaRotation = mode === "axis"
          ? rotationXAxis(next.rotation).map(
            (value, row) => value - rotationXAxis(current.rotation)[row],
          )
          : rotationLog(matmul(next.rotation, transpose(current.rotation)));
        for (let row = 0; row < 3; row++) {
          J[row + 3][activeIndex] = (deltaRotation[row] / eps) * orientationWeight;
        }
      }
    }

    const A = Array.from({ length: dimension }, (_, row) =>
      Array.from({ length: dimension }, (_, col) => {
        let value = 0;
        for (let joint = 0; joint < activeJointIndices.length; joint++) {
          value += J[row][joint] * J[col][joint];
        }
        if (row === col) value += damping * damping;
        return value;
      }),
    );
    const y = solveLinearSystem(A, error);
    if (!y) break;

    const dq = Array.from({ length: activeJointIndices.length }, (_, joint) => {
      let value = 0;
      for (let row = 0; row < dimension; row++) value += J[row][joint] * y[row];
      return value;
    });
    const maxStep = Math.max(...dq.map(Math.abs));
    const scale = maxStep > 0.18 ? 0.18 / maxStep : 1;
    for (let activeIndex = 0; activeIndex < activeJointIndices.length; activeIndex++) {
      const joint = activeJointIndices[activeIndex];
      q[joint] = clampJoint(
        ids[joint],
        q[joint] + dq[activeIndex] * scale,
        jointLimits,
      );
    }
  }

  const current = armForwardKinematics(side, q);
  return {
    q,
    current,
    ...scoreSolution(
      current,
      targetPosition,
      targetRotation,
      mode,
      orientationWeight,
    ),
  };
}

export function solveArmIk({
  side = "left",
  targetPosition,
  targetRpy = [0, 0, 0],
  mode = "point",
  initialRobotAngles = null,
  controlledJointIds = null,
  jointLimits = null,
  orientationWeight = 0.35,
  positionToleranceM = 0.02,
  orientationToleranceRad = 0.15,
  maxIterations = 140,
  damping = 0.055,
  continuityWeight = 0.004,
  // "axis" mode CANH LẠI wrist roll (q[4]) sau vòng lặp chính để lòng bàn tay
  // nằm ngang (canAlignZ ở dưới) — CHỈ khi wrist yaw đang ~0, nên bình thường
  // KHÔNG đụng q[4] đã bị đóng băng (jointLimits min=max) ở bước "đóng" của
  // solveBoxGripIk. Nhưng nếu box khiến wrist yaw giải ra ~0 (đúng ngay ngưỡng
  // 1e-6), bước canh lại này vẫn chạy và GHI ĐÈ q[4] — phá vỡ đúng ý "đóng
  // băng wrist roll theo anchor" mà solveBoxGripIk's close mode định làm. Đặt
  // false ở lời gọi close-mode's bước "0-clearance thật" để chặn hẳn, không
  // phụ thuộc may rủi wrist yaw có đúng bằng 0 hay không.
  alignWristRoll = true,
}) {
  const ids = ARM_IK_JOINTS[side];
  const initial = ids.map((id) => initialRobotAngles?.[id] ?? 0);
  const controlledJointIndices = controlledJointIds
    ? controlledJointIds.map((jointId) => ids.indexOf(jointId)).filter((index) => index >= 0)
    : ids.map((_, index) => index);
  if (!controlledJointIndices.length) {
    throw new Error(`Không có controlledJointIds hợp lệ cho tay ${side}`);
  }
  const activeJointIndices = controlledJointIndices.filter((index) => {
    const limit = resolvedJointLimit(ids[index], jointLimits);
    return limit.max - limit.min > 1e-9;
  });
  const activeSet = new Set(activeJointIndices);
  const sign = side === "left" ? 1 : -1;
  const seeds = [
    initial,
    [0, 0, 0, 0.7, 0, 0, 0],
    [-0.55, sign * 0.25, 0, 1.0, 0, 0, 0],
    [0.35, sign * 0.45, -sign * 0.35, 1.25, 0, 0.2, 0],
    [-1.2, sign * 0.3, 0, 1.3, 0, 0, 0],
    [-1.5, sign * 0.35, 0, 1.5, 0, 0, 0],
  ].map((seed) => seed.map((value, index) => (
    activeSet.has(index) ? value : initial[index]
  )));
  const targetRotation = rotationFromRpy(targetRpy);
  let best = null;

  const withSelectionScore = (result) => {
    const continuityDistance = initialRobotAngles
      ? Math.hypot(...activeJointIndices.map((index) => result.q[index] - initial[index]))
      : 0;
    return {
      ...result,
      selectionScore: result.score + continuityWeight * continuityDistance,
      positionSelectionScore:
        result.positionErrorM + continuityWeight * continuityDistance,
    };
  };

  for (const seed of seeds) {
    const result = withSelectionScore(solveFromSeed({
      side,
      seed,
      activeJointIndices,
      jointLimits,
      targetPosition,
      targetRotation,
      mode,
      orientationWeight,
      maxIterations,
      damping,
    }));
    if (!best || result.selectionScore < best.selectionScore) {
      best = result;
    }
  }

  // Với bài toán 4 khớp nhưng có 3 ràng buộc vị trí + 3 ràng buộc hướng,
  // nghiệm axis đôi khi hy sinh quá nhiều vị trí để giảm lỗi hướng. Nếu chưa
  // chạm được điểm nắm, chạy thêm nhánh position-only và ưu tiên điểm XYZ
  // trước; hướng chỉ là mục tiêu thứ cấp.
  if (mode !== "point" && best.positionErrorM > positionToleranceM) {
    let bestPosition = null;
    for (const seed of seeds) {
      const pointResult = solveFromSeed({
        side,
        seed,
        activeJointIndices,
        jointLimits,
        targetPosition,
        targetRotation,
        mode: "point",
        orientationWeight,
        maxIterations,
        damping,
      });
      const rescored = withSelectionScore({
        ...pointResult,
        ...scoreSolution(
          pointResult.current,
          targetPosition,
          targetRotation,
          mode,
          orientationWeight,
        ),
      });
      if (
        !bestPosition
        || rescored.positionSelectionScore < bestPosition.positionSelectionScore
      ) {
        bestPosition = rescored;
      }
      if (rescored.positionErrorM < 0.004) break;
    }
    if (bestPosition?.positionErrorM <= positionToleranceM) {
      const refinement = solveFromSeed({
        side,
        seed: bestPosition.q,
        activeJointIndices,
        jointLimits,
        targetPosition,
        targetRotation,
        mode,
        orientationWeight: Math.min(orientationWeight, 0.015),
        maxIterations,
        damping,
      });
      const refined = withSelectionScore({
        ...refinement,
        ...scoreSolution(
          refinement.current,
          targetPosition,
          targetRotation,
          mode,
          orientationWeight,
        ),
      });
      if (
        refined.positionErrorM <= positionToleranceM
        && refined.orientationErrorRad < bestPosition.orientationErrorRad
      ) {
        bestPosition = refined;
      }
    }
    if (
      bestPosition
      && (
        bestPosition.positionErrorM <= positionToleranceM
        || bestPosition.positionErrorM < best.positionErrorM
      )
    ) {
      best = bestPosition;
    }
  }

  const q = [...best.q];
  const canAlignZ = alignWristRoll
    && controlledJointIndices.includes(4)
    && Math.abs(q[5]) < 1e-6
    && Math.abs(q[6]) < 1e-6;
  let wristAlign = null;
  if (canAlignZ) {
    wristAlign = wristRollToAlignZ(side, q);
    q[4] = wristAlign.angle;
  }
  const current = armForwardKinematics(side, q);
  const alignedResult = {
    ...best,
    q,
    current,
    wristZErrorRad: canAlignZ ? wristAlign.errorRad : null,
    ...scoreSolution(
      current,
      targetPosition,
      targetRotation,
      mode,
      orientationWeight,
    ),
  };

  return {
    ...alignedResult,
    success: alignedResult.positionErrorM <= positionToleranceM
      && (mode === "point" || alignedResult.orientationErrorRad <= orientationToleranceRad),
    side,
    jointIds: ids,
    controlledJointIds: controlledJointIndices.map((index) => ids[index]),
    controlledJointIndices,
    targetMatrix: targetMatrixFromPose(targetPosition, targetRpy),
  };
}

export function buildRobotAngles(side, q, baseAngles = null) {
  const angles = Array.from({ length: 29 }, (_, i) => baseAngles?.[i] ?? 0);
  ARM_IK_JOINTS[side].forEach((id, index) => {
    angles[id] = q[index];
  });
  return angles;
}

function defaultArmConfiguration(side) {
  const sign = side === "left" ? 1 : -1;
  return [-0.55, sign * 0.15, -sign * 0.15, 1.0, 0, 0.15, 0];
}

export function getDefaultIkTarget(side = "left") {
  const pose = armForwardKinematics(side, defaultArmConfiguration(side));
  return {
    position: pose.position.map((v) => Number(v.toFixed(4))),
    rpy: rpyFromRotation(pose.rotation).map((v) => Number(v.toFixed(4))),
  };
}

export function getArmReleaseSolution(side = "left") {
  const q = [...ARM_RELEASE_Q[side]];
  const jointIds = ARM_IK_JOINTS[side];
  return {
    q,
    current: armForwardKinematics(side, q),
    positionErrorM: 0,
    orientationErrorRad: 0,
    score: 0,
    success: false,
    isRelease: true,
    side,
    jointIds,
    wristZErrorRad: wristRollToAlignZ(side, q).errorRad,
    controlledJointIds: jointIds.slice(0, 5),
    controlledJointIndices: [0, 1, 2, 3, 4],
    targetMatrix: null,
  };
}

export function getDefaultBoxTarget() {
  const left = armForwardKinematics("left", defaultArmConfiguration("left"));
  const right = armForwardKinematics("right", defaultArmConfiguration("right"));
  const position = left.position.map((value, index) =>
    Number(((value + right.position[index]) / 2).toFixed(4)));
  return {
    position,
    rpy: [0, 0, 0],
    size: [...DEFAULT_BOX_SIZE],
  };
}

export function boxGripTargets({
  boxPosition,
  boxRpy = [0, 0, 0],
  boxSize,
  gripClearance = 0,
}) {
  const boxRotation = rotationFromRpy(boxRpy);
  const halfWidth = boxSize[1] / 2;
  const safeGripClearance = Math.max(0, gripClearance);

  // Thùng xoay quanh Z (vd 180°) làm mặt +Y CỤC BỘ đổi hẳn sang phía world
  // -Y (bên phải người, xem ARM_CHAIN's shoulder y<0 cho tay phải) — nếu cứ
  // cố định "tay trái luôn bám +Y cục bộ" như trước, ở góc xoay đó tay trái
  // phải vươn CHÉO qua người sang bên phải hộp (world), rất gượng/dễ va,
  // trong khi tay phải lại vươn sang trái — đúng hiện tượng cần sửa khi
  // thùng xoay 180°. Chọn mặt cục bộ nào đang THẬT SỰ nằm bên world +Y (trái
  // người) làm mặt cho tay trái, mặt còn lại cho tay phải — luôn đúng bên
  // robot thật bất kể thùng xoay bao nhiêu độ, không còn vươn chéo tay ở góc
  // xoay lớn. Ở góc xoay 0° (mặc định) kết quả giống hệt trước (không đổi
  // hành vi hiện có).
  const localPlusYWorld = matvec(boxRotation, [0, 1, 0]);
  const plusYIsLeft = localPlusYWorld[1] >= 0;

  // Thùng đối xứng 2 chiều quanh trục Z CỤC BỘ của nó (2 mặt ±Y song song,
  // gắp mặt nào cũng như nhau — đúng lý do plusYIsLeft ở trên tồn tại) — khi
  // thùng xoay đủ để đổi mặt +Y sang bên world khác (plusYIsLeft đổi dấu),
  // HƯỚNG mục tiêu (targetRotation, dùng canh trục X cục bộ bàn tay ở mode
  // "axis") cũng PHẢI xoay bù thêm 180° quanh Z của chính thùng — không thì
  // nghiệm IK ở góc xoay đó ráng canh tay theo trục X đã bị lật ngược hẳn so
  // với lúc 0°, dù thùng nhìn y hệt (đối xứng), ra tư thế vẹo/kẹt (đo thật:
  // orientationErrorRad 34.8°→126.1°, success true→false ở box mặc định xoay
  // 180°, xem armIk.test.js's test tương ứng).
  const targetRotationBase = plusYIsLeft ? boxRotation : matmul(boxRotation, rotZ(Math.PI).R);

  const desiredOffset = halfWidth + safeGripClearance;

  return Object.fromEntries(["left", "right"].map((side) => {
    const wantsPlusY = side === "left" ? plusYIsLeft : !plusYIsLeft;
    const sign = wantsPlusY ? 1 : -1;

    // Co offset lại khi thùng gần vai — xem docstring MAX_SHOULDER_ABDUCTION_RAD.
    // shoulderPosition = vai THẬT (q=0) của side này, không phải hằng số
    // tách rời — không lệch nếu ARM_CHAIN đổi sau này.
    const shoulderPosition = armForwardKinematics(side, Array(7).fill(0)).frames[0].t;
    const reachM = norm(boxPosition.map((value, index) => value - shoulderPosition[index]));
    const cappedOffset = Math.min(desiredOffset, reachM * Math.tan(MAX_SHOULDER_ABDUCTION_RAD));

    const localOffset = [0, sign * cappedOffset, 0];
    const worldOffset = matvec(boxRotation, localOffset);
    const targetRotation = cloneR(targetRotationBase);
    return [side, {
      position: boxPosition.map((value, index) => value + worldOffset[index]),
      rotation: targetRotation,
      rpy: rpyFromRotation(targetRotation),
    }];
  }));
}

// jointLimitsForArmMode — COPY NGUYÊN VĂN từ ArmIkPage.jsx (xem ghi chú ở
// CONTROLLED_JOINTS phía trên).
function jointLimitsForArmMode(mode, boxWidth) {
  const leftRoll = shoulderRollLimitsForBoxWidth({ side: "left", boxWidth });
  const rightRoll = shoulderRollLimitsForBoxWidth({ side: "right", boxWidth });
  // (2026-08-21) Theo yêu cầu — không cần solver tự xoay Wrist yaw (21/28) ở
  // chế độ đóng nữa, giữ mặc định 0 luôn bất kể mode (TRƯỚC ĐÂY chế độ đóng
  // cho phép ±CLOSED_WRIST_YAW_LIMIT_RAD=20° để bù hình học khi khép vai).
  const wristYawLimits = { min: 0, max: 0 };
  return {
    16: leftRoll,
    17: { min: -SHOULDER_YAW_LIMIT_RAD, max: SHOULDER_YAW_LIMIT_RAD },
    19: { min: 0, max: 0 },
    21: wristYawLimits,
    23: rightRoll,
    24: { min: -SHOULDER_YAW_LIMIT_RAD, max: SHOULDER_YAW_LIMIT_RAD },
    26: { min: 0, max: 0 },
    28: wristYawLimits,
  };
}

/**
 * solveBoxGripIk — nghiệm IK CHO CẢ HAI TAY gắp 1 thùng, ĐÚNG pipeline mà
 * ArmIkPage.jsx dùng (mode="axis", CONTROLLED_JOINTS giới hạn khớp chủ động,
 * jointLimitsForArmMode theo bề rộng thùng, dung sai/trọng số hướng riêng
 * cho open/close, "close" còn giải 2 bước: anchor ở +OPEN_GRIP_CLEARANCE_M
 * trước rồi ĐÓNG BĂNG vai/wrist-roll của anchor đó khi giải nghiệm 0-clearance
 * thật). Export dùng CHUNG cho mọi nơi cần "giải IK theo thùng" (không chỉ
 * ArmIkPage.jsx) — tránh lệch nhau như đã gặp thật (xem docstring
 * CONTROLLED_JOINTS phía trên).
 *
 * Trả {gripTargets, anchorGripTargets, solutions} — anchorGripTargets chỉ
 * khác gripTargets khi armMode==="close" (dùng để kiểm armTargetsOutsideReach
 * cho anchor, xem ArmIkPage.jsx's positionOutOfReach).
 */
export function solveBoxGripIk({
  boxPosition,
  boxRpy = [0, 0, 0],
  boxSize,
  armMode = "open",
  initialRobotAngles = null,
}) {
  const gripClearance = armMode === "open" ? OPEN_GRIP_CLEARANCE_M : 0;
  const gripTargets = boxGripTargets({ boxPosition, boxRpy, boxSize, gripClearance });
  const ikJointLimits = jointLimitsForArmMode(armMode, boxSize[1]);

  if (armMode !== "close") {
    const solutions = Object.fromEntries(ARM_SIDES.map((side) => [side, solveArmIk({
      side,
      targetPosition: gripTargets[side].position,
      targetRpy: gripTargets[side].rpy,
      mode: "axis",
      initialRobotAngles,
      controlledJointIds: CONTROLLED_JOINTS[side],
      jointLimits: ikJointLimits,
      orientationWeight: 0.05,
      positionToleranceM: IK_POSITION_TOLERANCE_M,
      orientationToleranceRad: IK_ORIENTATION_TOLERANCE_RAD,
      // (2026-08-21) Bật lại theo yêu cầu — lòng bàn tay tự canh nằm ngang
      // (song song mặt phẳng vuông góc trục Z) qua wrist roll (19/26) SAU
      // vòng lặp Jacobian chính (xem wristRollToAlignZ()); joint 19/26 vẫn
      // "bất hoạt" trong chính vòng lặp (min=max=0 ở jointLimitsForArmMode)
      // — bước canh này ghi đè giá trị 0 đó bằng góc thật sự làm lòng bàn
      // tay ngang, không đụng gì tới XYZ/hướng đã giải.
      alignWristRoll: true,
    })]));
    return { gripTargets, anchorGripTargets: gripTargets, solutions };
  }

  const openJointLimits = jointLimitsForArmMode("open", boxSize[1]);
  const anchorGripTargets = boxGripTargets({ boxPosition, boxRpy, boxSize, gripClearance: OPEN_GRIP_CLEARANCE_M });
  const solutions = Object.fromEntries(ARM_SIDES.map((side) => {
    const anchor = solveArmIk({
      side,
      targetPosition: anchorGripTargets[side].position,
      targetRpy: anchorGripTargets[side].rpy,
      mode: "axis",
      initialRobotAngles,
      controlledJointIds: CONTROLLED_JOINTS[side],
      jointLimits: openJointLimits,
      orientationWeight: 0.05,
      positionToleranceM: IK_POSITION_TOLERANCE_M,
      orientationToleranceRad: 0.75,
      // (2026-08-21) THỬ bật true (đồng bộ với nhánh "mở") — ĐO ĐƯỢC hỏng
      // thật: wrist roll lúc đó lệch hẳn khỏi 0 (~-18.8° ở thùng mặc định),
      // giá trị bị đóng băng (frozen(4) dưới) cho bước đóng thật, ăn vào đúng
      // 2 khớp còn tự do (elbow/wrist-yaw) đang bù vị trí — positionErrorM
      // tăng từ ~0.02m lên ~0.049m, VƯỢT CLOSED_POSITION_TOLERANCE_M=0.04m
      // (solveBoxGripIk({armMode:"close"}) thật sự fail, dù armIk.test.js's
      // test "chế độ đóng" vẫn xanh — test đó tự dựng lại pipeline riêng,
      // KHÔNG gọi hàm này, nên không bắt được). Giữ false ở đây — muốn bật
      // cho chế độ đóng thì phải quét lại CLOSE_SHOULDER_ROLL_FOLD_RAD/dung
      // sai trước, không đổi cùng lúc với nhánh "mở".
      alignWristRoll: false,
    });
    const frozen = (qIndex) => ({ min: anchor.q[qIndex], max: anchor.q[qIndex] });
    const rollShift = (side === "left" ? 1 : -1) * CLOSE_SHOULDER_ROLL_FOLD_RAD;
    const shiftedRoll = { min: anchor.q[1] - rollShift, max: anchor.q[1] - rollShift };
    const solution = solveArmIk({
      side,
      targetPosition: gripTargets[side].position,
      targetRpy: gripTargets[side].rpy,
      mode: "axis",
      initialRobotAngles,
      controlledJointIds: CONTROLLED_JOINTS[side],
      jointLimits: {
        ...ikJointLimits,
        15: frozen(0),
        16: shiftedRoll,
        17: frozen(2),
        19: frozen(4),
        22: frozen(0),
        23: shiftedRoll,
        24: frozen(2),
        26: frozen(4),
      },
      orientationWeight: 0.05,
      positionToleranceM: CLOSED_POSITION_TOLERANCE_M,
      orientationToleranceRad: 1.0,
      // wrist roll (19/26) đã đóng băng đúng bằng anchor.q[4] ở jointLimits
      // trên (frozen(4), anchor cũng dùng alignWristRoll:false — xem docstring
      // ở đó, chế độ đóng CHƯA bật lại canh-nằm-ngang, đã đo thấy hỏng thật
      // nếu bật). Giữ false ở ĐÂY để không cho bước canh tự động của "axis"
      // mode tính lại theo tư thế đóng (vai/khuỷu đã khác anchor) rồi ghi đè
      // mất giá trị đã đóng băng — muốn đúng nghĩa "đóng băng" thì q[4] phải
      // giữ NGUYÊN xuyên suốt bước này.
      alignWristRoll: false,
    });
    return [side, solution];
  }));
  return { gripTargets, anchorGripTargets, solutions };
}

