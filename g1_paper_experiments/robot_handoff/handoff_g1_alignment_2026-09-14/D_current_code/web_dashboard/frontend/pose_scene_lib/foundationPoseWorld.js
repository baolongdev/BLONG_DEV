/**
 * foundationPoseWorld.js — MỘT nguồn DUY NHẤT tính pose vật thể FoundationPose
 * trong hệ world/scene (KHÔNG phải hệ torso tĩnh armIk.js dùng cho mô phỏng
 * Arm IK) — dùng chung cho FoundationPoseObject3D.jsx (vẽ box) VÀ
 * JointControl.jsx's "Giải IK theo thùng detect" (Mapping).
 *
 * (2026-08-19) TRƯỚC ĐÂY 2 nơi này tính "vị trí thùng" bằng 2 luồng KHÁC
 * NHAU: FoundationPoseObject3D.jsx dùng resolveSensorPose() qua
 * useCloudAlign's torso_link SỐNG (phản ánh IMU tilt + căn chỉnh tay thật —
 * ĐÚNG với hình vẽ thùng trên màn hình Mapping), còn JointControl.jsx dùng
 * foundationPoseToTorso() (core/robot/foundationPoseTorso.js — phép TĨNH chỉ
 * cộng mount D435I_MOUNT, gốc là torso_link, KHÔNG cộng ROBOT_BASE_HEIGHT lẫn
 * tilt sống — vốn viết cho ArmIkPage.jsx's mô phỏng đứng hardcode). Kết quả:
 * điểm gắp IK tính từ thùng lệch hẳn so với thùng thật vẽ trên scene Mapping.
 * Gộp về một hàm DÙNG CHUNG ở đây để 2 nơi luôn khớp nhau — foundationPoseTorso.js
 * giờ CHỈ còn dùng cho mô phỏng tĩnh riêng của ArmIkPage (không đụng tới).
 */
import * as THREE from "three";
import { resolveSensorPose } from "./jointFrames";

// Chuỗi parent ưu tiên khi resolveSensorPose() cần dựng pose theo mount (xem
// docstring resolveSensorPose) — CÙNG danh sách FoundationPoseObject3D.jsx
// từng khai riêng, gộp về đây cho 2 nơi dùng luôn giống nhau.
export const FOUNDATIONPOSE_SENSOR_PARENTS = ["torso_link", "torso", "head"];

// Ma trận đổi trục CỐ ĐỊNH optical → local (+X phải/+Y xuống/+Z tới trước ở
// optical, thành +X tới trước/+Y trái/+Z lên ở local) — xem docstring cũ ở
// FoundationPoseObject3D.jsx, tính quaternion một lần, không đụng lại mỗi khung.
const _permMatrix = new THREE.Matrix4().set(
  0, 0, 1, 0,
  -1, 0, 0, 0,
  0, -1, 0, 0,
  0, 0, 0, 1,
);
const _permQuat = new THREE.Quaternion().setFromRotationMatrix(_permMatrix);

// (2026-08-19) Hiệu chỉnh CỐ ĐỊNH quanh trục Z CỦA CHÍNH VẬT THỂ (Z không đổi
// giữa 2 quy ước mesh/armIk, xem meshLocalSize() ở boxTargetSize.js — nên
// "trục Z của vật thể" là DUY NHẤT, không mơ hồ). Áp TRƯỚC phép đổi trục
// optical→local (nhân bên PHẢI objQuatOptical = xoay vật thể trong hệ
// mesh-local CỦA NÓ trước, rồi mới quy đổi cả pose sang world).
// 2026-08-29: bỏ correction này đi làm box quay lệch 90° trở lại trên
// camera thật — khôi phục lại -90° (giá trị đã xác nhận đúng sống trước đó,
// giữ đồng bộ với OBJECT_Z_CORRECTION_QUAT ở CameraPanel.jsx).
const _objZCorrectionQuat = new THREE.Quaternion().setFromAxisAngle(
  new THREE.Vector3(0, 0, 1),
  -Math.PI / 2,
);

/**
 * Pose thế giới (hệ scene Mapping — CÙNG hệ <G1Model>/robotPos dùng, KHÔNG
 * phải hệ torso tĩnh armIk.js) của vật thể FoundationPose đang bám, hoặc null
 * nếu thiếu pose/frame cảm biến (chưa track vật thể / perception chưa tải).
 *
 * @param {object} pose - từ /api/perception/foundationpose/pose (running,
 *   position_m, quaternion_xyzw — hệ OPTICAL của camera).
 * @param {object} joints - frame khớp sống (bodyJoints từ useCloudAlign, xem
 *   MappingViewer3D.jsx) để resolveSensorPose() dựng pose camera trong scene.
 * @param {object} mount - perception.d435i.mount (xyz/rpy CỐ ĐỊNH camera so
 *   với torso_link, xem backend/drivers/perception_sensors.py's D435I_MOUNT).
 * @returns {{position: number[], quaternion: number[]} | null}
 */
export function resolveFoundationPoseWorld(pose, joints, mount) {
  if (!pose?.running || !pose.position_m || !pose.quaternion_xyzw) return null;
  const camPose = resolveSensorPose(joints, "d435", FOUNDATIONPOSE_SENSOR_PARENTS, mount);
  if (!camPose) return null;

  const [ox, oy, oz] = pose.position_m;
  const objPosLocal = new THREE.Vector3(oz, -ox, -oy); // optical → local

  const [qx, qy, qz, qw] = pose.quaternion_xyzw;
  const objQuatOptical = new THREE.Quaternion(qx, qy, qz, qw).multiply(_objZCorrectionQuat);
  const objQuatLocal = _permQuat.clone().multiply(objQuatOptical);

  const camQuat = new THREE.Quaternion(...camPose.quat);
  const camPos = new THREE.Vector3(...camPose.pos);

  const worldPos = objPosLocal.applyQuaternion(camQuat).add(camPos);
  const worldQuat = camQuat.clone().multiply(objQuatLocal);

  return { position: worldPos.toArray(), quaternion: worldQuat.toArray() };
}

/** [x,y,z,w] → ma trận xoay 3x3 row-major (R[row][col]) — khớp quy ước
 * rotationFromRpy()/rpyFromRotation() của armIk.js. */
export function quaternionToRotationMatrix([x, y, z, w]) {
  const e = new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion(x, y, z, w)).elements;
  return [
    [e[0], e[4], e[8]],
    [e[1], e[5], e[9]],
    [e[2], e[6], e[10]],
  ];
}
