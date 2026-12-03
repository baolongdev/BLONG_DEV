"use client";

/**
 * useCloudAlign — vị trí/hướng gốc cảm biến trong scene mapping, chỉnh được từ UI.
 *
 * Trang mapping không dựng mesh URDF nên không có joint frame thật từ
 * G1Model.onPose; phải tự khai frame torso_link để resolveSensorPose dựng được
 * pose cảm biến. Mặc định lấy đúng con số trang Pose tính ra (xem DEFAULT_ALIGN)
 * để cloud hai trang chồng khít, nhưng tư thế thật của robot lệch so với "mọi
 * khớp = 0" nên cần chỉnh tay — đó là lý do có hook này.
 *
 * Lưu/đồng bộ BACKEND (cloudAlign section) — căn xong một lần thì không bắt
 * căn lại sau mỗi lần F5, và dùng chung cho mọi trình duyệt.
 */
import { useCallback, useMemo } from "react";
import * as THREE from "three";
import { useBackendSection } from "@/core/state/useBackendSection";

/**
 * torso_link trong scene, tính từ g1_29dof.urdf theo đúng cách G1Model làm:
 * mọi joint = 0, nâng model cho bàn chân chạm sàn
 * (baseHeight = -minAnkleZ + FOOT_DOWN = 0.75686 + 0.03), căn giữa x/y theo
 * trung bình hai cổ chân (ra 0).
 *     torso_link thô [-0.00396, 0, 0.054] + 0.78686 -> [-0.00396, 0, 0.84086]
 * Chuỗi pelvis -> waist_* -> torso_link có rpy = 0 hết nên torso xoay identity.
 */
export const DEFAULT_ALIGN = {
  x: -0.00396, y: 0, z: 0.84086,
  rollDeg: 0, pitchDeg: 0, yawDeg: 0,
  // Bám IMU: lấy roll/pitch thật của thân robot từ rt/lowstate — ĐÚNG như
  // G1Model (bodyRpyNoYaw). Cloud gắn cứng vào thân nên phải nghiêng cùng thân,
  // không thì robot chúi/lắc là model và cloud lệch nhau.
  useImu: true,
};

const ALIGN_NUM_KEYS = ["x", "y", "z", "rollDeg", "pitchDeg", "yawDeg"];
const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

/**
 * @param {number[]|null|undefined} imuRpy [roll, pitch, yaw] RADIAN từ
 *   rt/lowstate (imu_state.rpy). Chỉ dùng khi align.useImu bật.
 */
export default function useCloudAlign(imuRpy) {
  // Nguồn sự thật là BACKEND (cloudAlign section) — không còn localStorage.
  // Khởi tạo bằng DEFAULT_ALIGN để render ngay, hook sẽ nạp giá trị thật từ
  // backend (stateService) khi sẵn sàng.
  const [align, setField, { reset }] = useBackendSection("cloudAlign", DEFAULT_ALIGN);

  const resetAll = useCallback(() => reset(), [reset]);

  const isDefault = useMemo(
    () =>
      align.useImu === DEFAULT_ALIGN.useImu &&
      ALIGN_NUM_KEYS.every((k) => Math.abs(align[k] - DEFAULT_ALIGN[k]) < 1e-9),
    [align],
  );

  // Roll/pitch đọc được từ IMU, đổi sang độ. null khi chưa có số liệu.
  const imuDeg = useMemo(() => {
    const r = imuRpy?.[0];
    const p = imuRpy?.[1];
    if (!Number.isFinite(r) || !Number.isFinite(p)) return null;
    return { rollDeg: r * RAD2DEG, pitchDeg: p * RAD2DEG };
  }, [imuRpy]);

  const imuActive = align.useImu && imuDeg != null;

  /** Frame khớp cho resolveSensorPose — chỉ cần torso_link, mount lo phần còn lại. */
  const joints = useMemo(() => {
    // Bật IMU thì roll/pitch gõ tay thành số TINH CHỈNH cộng thêm, không phải
    // giá trị tuyệt đối — vẫn bù được sai lệch lắp đặt mà IMU không thấy.
    const roll = align.rollDeg + (imuActive ? imuDeg.rollDeg : 0);
    const pitch = align.pitchDeg + (imuActive ? imuDeg.pitchDeg : 0);

    // KHÔNG lấy yaw của IMU: nó là hướng la bàn của thân robot, áp vào sẽ làm
    // cả scene quay theo mỗi lần robot xoay người, nhìn không bám được. Cloud ở
    // trang này là hệ quy chiếu thân — chỉ cần cân bằng theo trọng lực.
    const q = new THREE.Quaternion().setFromEuler(
      // Thứ tự "XYZ" khớp quy ước rpy của URDF và của jointFrames.sensorPoseFromMount,
      // nên số gõ ở đây cùng nghĩa với rpy trong file URDF.
      new THREE.Euler(roll * DEG2RAD, pitch * DEG2RAD, align.yawDeg * DEG2RAD, "XYZ"),
    );

    // Quay quanh ĐÚNG pivot G1Model dùng, không phải quanh thân:
    //
    //   <G1Model> = liftRef(tịnh tiến [mx, my, baseHeight] = tầm MẮT CÁ CHÂN)
    //               → orientRef(quay rpy) → URDF root → torso ở offset
    //               [-0.00396, 0, 0.054] so với root.
    //
    // Nên torso thế giới = [0, 0, baseHeight] + R·[-0.00396, 0, 0.054], với
    // baseHeight = align.z - 0.054 (0.78686). Quay quanh thân (cách cũ) làm
    // torso lệch ngang ~0.787·sin(tilt) m khi robot nghiêng — đủ thấy khi chúi.
    const torsoLocal = new THREE.Vector3(align.x, align.y, 0.054).applyQuaternion(q);
    const pivotZ = align.z - 0.054;
    return {
      torso_link: {
        pos: [torsoLocal.x, torsoLocal.y, pivotZ + torsoLocal.z],
        quat: [q.x, q.y, q.z, q.w],
      },
    };
  }, [align, imuActive, imuDeg]);

  return { align, joints, setField, reset: resetAll, isDefault, imuDeg, imuActive };
}
