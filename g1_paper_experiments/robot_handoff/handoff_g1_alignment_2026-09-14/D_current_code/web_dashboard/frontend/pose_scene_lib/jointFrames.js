/**
 * jointFrames.js
 *
 * Helpers for joint pose payloads from G1Model.onPose:
 *   - legacy: [x, y, z]
 *   - extended: { pos: [x, y, z], quat: [qx, qy, qz, qw] }
 */

import * as THREE from "three";

const _offset = new THREE.Vector3();
const _mountQ = new THREE.Quaternion();
const _parentQ = new THREE.Quaternion();
const _euler = new THREE.Euler();

export function jointPosition(frame) {
  if (!frame) return null;
  if (Array.isArray(frame)) return frame;
  if (Array.isArray(frame.pos)) return frame.pos;
  return null;
}

export function jointQuaternion(frame) {
  if (!frame || Array.isArray(frame)) return null;
  const q = frame.quat;
  if (!Array.isArray(q) || q.length < 4) return null;
  if (!q.every((v) => typeof v === "number" && Number.isFinite(v))) return null;
  return q;
}

export function hasJointOrientation(frame) {
  return jointQuaternion(frame) !== null;
}

/** World pose of a fixed sensor mount: parent link/joint frame × URDF mount xyz/rpy. */
export function sensorPoseFromMount(parentFrame, mount) {
  if (!mount?.xyz) return null;
  const parentPos = jointPosition(parentFrame);
  if (!parentPos) return null;

  _offset.set(mount.xyz[0], mount.xyz[1], mount.xyz[2]);
  const pq = jointQuaternion(parentFrame);
  if (pq) {
    _parentQ.set(pq[0], pq[1], pq[2], pq[3]);
    _offset.applyQuaternion(_parentQ);
  }
  _offset.x += parentPos[0];
  _offset.y += parentPos[1];
  _offset.z += parentPos[2];

  const rpy = mount.rpy || [0, 0, 0];
  _euler.set(rpy[0], rpy[1], rpy[2], "XYZ");
  _mountQ.setFromEuler(_euler);
  if (pq) _mountQ.premultiply(_parentQ);

  return {
    pos: [_offset.x, _offset.y, _offset.z],
    quat: [_mountQ.x, _mountQ.y, _mountQ.z, _mountQ.w],
  };
}

/**
 * Resolve sensor world pose: prefer live URDF link frame, else mount on parent chain.
 */
export function resolveSensorPose(joints, sensorKey, parentKeys, mount) {
  const direct = joints?.[sensorKey];
  const pos = jointPosition(direct);
  const quat = jointQuaternion(direct);
  if (pos && quat) return { pos, quat };

  if (pos && mount?.rpy) {
    _euler.set(mount.rpy[0], mount.rpy[1], mount.rpy[2], "XYZ");
    _mountQ.setFromEuler(_euler);
    return { pos, quat: [_mountQ.x, _mountQ.y, _mountQ.z, _mountQ.w] };
  }

  for (const key of parentKeys) {
    const computed = sensorPoseFromMount(joints?.[key], mount);
    if (computed) return computed;
  }
  return null;
}