/**
 * kinematics.js
 *
 * PURPOSE:
 *   Forward kinematics for Unitree G1 29-DOF.
 *   Computes 3D positions of all joints given motor angles (pos) and IMU (rpy).
 *
 * COORDINATE SYSTEM (ROS remap removed):
 *   Native URDF frame used directly: x = forward, y = left, z = up.
 *   Matches the loaded model in scene (no fkToScene remap).
 *
 * IMPORTANT:
 *   This must stay in sync with the URDF joint order used in G1Model.
 */

import { NECK_BIAS } from "@/features/pose/scene/lib/coords";

// frame: x = forward, y = left, z = up

const I3 = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

const rotX = (a) => {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return { R: [[1, 0, 0], [0, c, -s], [0, s, c]], t: [0, 0, 0] };
};

const rotY = (a) => {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return { R: [[c, 0, s], [0, 1, 0], [-s, 0, c]], t: [0, 0, 0] };
};

const rotZ = (a) => {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return { R: [[c, -s, 0], [s, c, 0], [0, 0, 1]], t: [0, 0, 0] };
};

const trans = (x, y, z) => ({ R: I3, t: [x, y, z] });

/** URDF fixed origin rotation: R = Rz(yaw) · Ry(pitch) · Rx(roll) */
const fixedRpy = (roll, pitch, yaw) => compose(rotZ(yaw), compose(rotY(pitch), rotX(roll)));

const rotAxis = (axis, angle) => {
  const [ax, ay] = axis;
  if (ax !== 0) return rotX(angle);
  if (ay !== 0) return rotY(angle);
  return rotZ(angle);
};

/** URDF revolute joint: fixed origin then rotation about axis */
const urdfJoint = (xyz, rpy, axis, angle) =>
  compose(trans(...xyz), compose(fixedRpy(...rpy), rotAxis(axis, angle)));

// g1_body29_hand14.urdf — shoulder/elbow/wrist chain (torso_link frame)
// Keep in sync with actual URDF joint origins for skeleton/FK consistency.
const ARM_URDF = {
  l: [
    { xyz: [0.0039563, 0.10022, 0.23778], rpy: [0.27931, 0, 0], axis: [0, 1, 0] },
    { xyz: [0, 0.038, -0.013831], rpy: [-0.27925, 0, 0], axis: [1, 0, 0] },
    { xyz: [0, 0.00624, -0.1032], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.015783, 0, -0.080518], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.100, 0.00188791, -0.010], rpy: [0, 0, 0], axis: [1, 0, 0] },
    { xyz: [0.038, 0, 0], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.046, 0, 0], rpy: [0, 0, 0], axis: [0, 0, 1] },
    // Exact fixed palm joint from g1_29dof.urdf.
    { xyz: [0.1074147, -0.0116273, 0.0102105], rpy: [0, 0, 0], axis: null },
  ],
  r: [
    { xyz: [0.0039563, -0.10021, 0.23778], rpy: [-0.27931, 0, 0], axis: [0, 1, 0] },
    { xyz: [0, -0.038, -0.013831], rpy: [0.27925, 0, 0], axis: [1, 0, 0] },
    { xyz: [0, -0.00624, -0.1032], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.015783, 0, -0.080518], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.100, -0.00188791, -0.010], rpy: [0, 0, 0], axis: [1, 0, 0] },
    { xyz: [0.038, 0, 0], rpy: [0, 0, 0], axis: [0, 1, 0] },
    { xyz: [0.046, 0, 0], rpy: [0, 0, 0], axis: [0, 0, 1] },
    { xyz: [0.1074140, 0.0116273, 0.0102105], rpy: [0, 0, 0], axis: null },
  ],
};

const ARM_JOINT_KEYS = [
  "shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow",
  "wrist_roll", "wrist_pitch", "wrist_yaw", "hand",
];

function matmul(A, B) {
  const C = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      let s = 0;
      for (let k = 0; k < 3; k++) s += A[i][k] * B[k][j];
      C[i][j] = s;
    }
  }
  return C;
}

function matvec(A, v) {
  return [
    A[0][0] * v[0] + A[0][1] * v[1] + A[0][2] * v[2],
    A[1][0] * v[0] + A[1][1] * v[1] + A[1][2] * v[2],
    A[2][0] * v[0] + A[2][1] * v[1] + A[2][2] * v[2],
  ];
}

function compose(A, B) {
  const t = matvec(A.R, B.t);
  return { R: matmul(A.R, B.R), t: [A.t[0] + t[0], A.t[1] + t[1], A.t[2] + t[2]] };
}

const origin = (T) => T.t;

/**
 * fk(q, rpy)
 *
 * PURPOSE:
 *   Compute forward kinematics for all major links of the G1 robot.
 *
 * PARAMETERS:
 *   q   - Array of 29 joint angles (in radians), in JOINT_INDEX order
 *   rpy - Array of 3 IMU values [roll, pitch, yaw]
 *
 * RETURNS:
 *   Object mapping link names (e.g. "torso", "l_knee") to [x, y, z] positions.
 *
 * KEY SAFEGUARDS:
 *   - Always returns exactly 29 angles (fills missing with 0)
 *   - Guards against NaN / short arrays from sensor stream
 *   - Matches the joint order used by the URDF model in G1Model.jsx
 */
export function fk(q, rpy) {
  // Always produce exactly 29 motor angles and 3 IMU values.
  // Protects against short/partial/malformed data from the server.
  const angles = Array.from({ length: 29 }, (_, i) =>
    Array.isArray(q) && typeof q[i] === 'number' && isFinite(q[i]) ? q[i] : 0
  );
  const imu = Array.isArray(rpy)
    ? [0, 1, 2].map((i) => (typeof rpy[i] === 'number' && isFinite(rpy[i]) ? rpy[i] : 0))
    : [0, 0, 0];

  const root = compose(rotZ(imu[2]), compose(rotY(imu[1]), rotX(imu[0])));
  // Root height (no ROS remap).
  root.t = [0, 0, 0.793];

  const P = {};
  P.pelvis = origin(root);

  // === EXACT WAIST CHAIN (from g1_29dof.urdf) ===
  // Joint *positions* are the fixed <origin> (trans + rpy), rotation applied only for the *child/next* frame.
  // This matches URDFLoader joint node positions used for onPose.
  const waist0 = compose(root, trans(0, 0, 0));
  P.waist = origin(waist0);

  const wyJoint = compose(waist0, compose(trans(0, 0, 0), fixedRpy(0, 0, 0))); // waist_yaw_joint origin
  P.waist_yaw = origin(wyJoint);
  const afterWy = compose(wyJoint, rotZ(angles[12]));

  const wrJoint = compose(afterWy, compose(trans(-0.0039635, 0, 0.035), fixedRpy(0, 0, 0)));
  P.waist_roll = origin(wrJoint);
  const afterWr = compose(wrJoint, rotX(angles[13]));

  const wpJoint = compose(afterWr, compose(trans(0, 0, 0.019), fixedRpy(0, 0, 0)));
  P.waist_pitch = origin(wpJoint); // joint pivot location (used for "torso" skeleton marker)
  const torso = compose(wpJoint, rotY(angles[14])); // apply waist_pitch rotation so arms/head inherit correct torso orientation
  P.torso = origin(torso); // position remains the pivot; R includes pitch for children chains

  // NOTE: previous waist/head/neck visual tweaks DISABLED.
  // Raw URDF positions used for skeleton. Mesh moved to fit (see MESH_VISUAL_OFFSET in G1Model).
  // (Head raw is the attachment; visual mesh will be shifted to match if needed.)
  const headAttach = compose(torso, trans(0.0039635, 0, -0.054));
  P.head = origin(headAttach);
  const nb = NECK_BIAS;
  P.neck = [
    P.torso[0] * (1 - nb) + P.head[0] * nb,
    P.torso[1] * (1 - nb) + P.head[1] * nb,
    P.torso[2] * (1 - nb) + P.head[2] * nb,
  ];

  // === EXACT LEG CHAINS (from g1_29dof.urdf joint <origin> + rpy + axis) ===
  // Joint positions = fixed <origin> transform only (no angle). Rotation moves the *next* frame/child.
  // Matches exactly what robot.joints[xx_joint].getWorldPosition() returns from the loaded URDF.
  function leg(side, hpIdx, hrIdx, hyIdx, knIdx, apIdx) {
    const sgn = side === "l" ? 1 : -1;

    // Hip pitch joint location
    const hpXyz = [0, sgn * 0.064452, -0.1027];
    const hpRpy = [0, 0, 0];
    const hpJoint = compose(root, compose(trans(...hpXyz), fixedRpy(...hpRpy)));
    P[`${side}_hip_pitch`] = origin(hpJoint);
    const afterHp = compose(hpJoint, rotY(angles[hpIdx]));

    // Hip roll joint
    const hrXyz = [0, sgn * 0.052, -0.030465];
    const hrRpy = [0, -0.1749, 0]; // rpy as written in URDF for both sides
    const hrJoint = compose(afterHp, compose(trans(...hrXyz), fixedRpy(...hrRpy)));
    P[`${side}_hip_roll`] = origin(hrJoint);
    const afterHr = compose(hrJoint, rotX(angles[hrIdx]));

    // Hip yaw joint
    const hyXyz = [0.025001, 0, -0.12412];
    const hyRpy = [0, 0, 0];
    const hyJoint = compose(afterHr, compose(trans(...hyXyz), fixedRpy(...hyRpy)));
    P[`${side}_hip_yaw`] = origin(hyJoint);
    const afterHy = compose(hyJoint, rotZ(angles[hyIdx]));

    // Knee joint
    const knXyz = [-0.078273, sgn * 0.0021489, -0.17734];
    const knRpy = [0, 0.1749, 0]; // rpy literal from URDF (sign handled via y in xyz)
    const knJoint = compose(afterHy, compose(trans(...knXyz), fixedRpy(...knRpy)));
    P[`${side}_knee`] = origin(knJoint);
    const afterKn = compose(knJoint, rotY(angles[knIdx]));

    // Ankle pitch joint
    const apXyz = [0, sgn * -9.4445e-5, -0.30001];
    const apRpy = [0, 0, 0];
    const apJoint = compose(afterKn, compose(trans(...apXyz), fixedRpy(...apRpy)));
    P[`${side}_ankle_pitch`] = origin(apJoint);
    const afterAp = compose(apJoint, rotY(angles[apIdx]));

    // Ankle roll joint
    const arXyz = [0, 0, -0.017558];
    const arRpy = [0, 0, 0];
    const arJoint = compose(afterAp, compose(trans(...arXyz), fixedRpy(...arRpy)));
    P[`${side}_ankle_roll`] = origin(arJoint);
    // Foot (synthesized). G1Model applies full world quat * local offset for live data.
    // For FK rest we use similar constant. Live mesh always wins for accuracy.
    P[`${side}_ankle`] = origin(arJoint);
    P[`${side}_foot`] = origin(compose(arJoint, trans(0.12, 0, -0.028)));
  }
  leg("l", 0, 1, 2, 3, 4);
  leg("r", 6, 7, 8, 9, 10);

  function arm(side, sp, sr, sy, el, wr, wp, wy) {
    const idx = [sp, sr, sy, el, wr, wp, wy];
    const chain = ARM_URDF[side];
    let frame = torso;

    for (let i = 0; i < chain.length; i++) {
      const { xyz, rpy, axis } = chain[i];
      const key = ARM_JOINT_KEYS[i];
      if (axis) {
        const angle = angles[idx[i]];
        frame = compose(frame, urdfJoint(xyz, rpy, axis, angle));
      } else {
        frame = compose(frame, compose(trans(...xyz), fixedRpy(...rpy)));
      }
      P[`${side}_${key}`] = origin(frame);
      if (key === "shoulder_yaw") P[`${side}_shoulder`] = origin(frame);
      if (key === "wrist_yaw") P[`${side}_wrist`] = origin(frame);
    }
  }
  arm("l", 15, 16, 17, 18, 19, 20, 21);
  arm("r", 22, 23, 24, 25, 26, 27, 28);

  return P;
}
