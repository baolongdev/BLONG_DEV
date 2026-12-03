import { describe, it, expect } from "vitest";
import { fk } from "@/core/robot/kinematics";
import {
  JOINT_INDEX,
  JOINT_LIMITS,
  JOINT_NAMES,
  JOINT_SDK_NAMES,
  BONES,
  fkMotorIndex,
  fkDisplayLabel,
  formatJointLimit,
  getJointLimit,
  isJointWithinLimit,
} from "@/core/robot/joints";

describe("joints helpers", () => {
  it("fkMotorIndex ánh xạ đúng tên → chỉ số motor", () => {
    expect(fkMotorIndex("l_knee")).toBe(3);
    expect(fkMotorIndex("waist_yaw")).toBe(12);
    expect(fkMotorIndex("r_wrist_yaw")).toBe(28);
    expect(fkMotorIndex("khong_ton_tai")).toBeNull();
  });

  it("fkDisplayLabel: khớp motor kèm chỉ số, khớp ảo tên đẹp", () => {
    expect(fkDisplayLabel("l_knee")).toContain("3");
    expect(fkDisplayLabel("pelvis")).toBe("Pelvis");
  });

  it("JOINT_INDEX có đủ 29 motor, chỉ số 0..28 duy nhất", () => {
    const idx = Object.values(JOINT_INDEX);
    expect(idx).toHaveLength(29);
    expect(new Set(idx).size).toBe(29);
    expect(Math.min(...idx)).toBe(0);
    expect(Math.max(...idx)).toBe(28);
  });

  it("JOINT_LIMITS và JOINT_SDK_NAMES khớp 29 khớp", () => {
    expect(JOINT_LIMITS).toHaveLength(29);
    expect(JOINT_SDK_NAMES).toHaveLength(29);
    expect(JOINT_NAMES).toHaveLength(29);
    expect(getJointLimit(16)).toEqual({ min: -1.5882, max: 2.2515 });
    expect(JOINT_SDK_NAMES[16]).toBe("L_SHOULDER_ROLL");
  });

  it("formatJointLimit và isJointWithinLimit", () => {
    expect(formatJointLimit(16, 2)).toBe("-1.59 ~ 2.25 rad");
    expect(isJointWithinLimit(16, 0)).toBe(true);
    expect(isJointWithinLimit(16, 3)).toBe(false);
    expect(isJointWithinLimit(16, -1.5882)).toBe(true);
  });
});

describe("BONES toàn vẹn với FK", () => {
  const rest = fk(Array.from({ length: 29 }, () => 0), [0, 0, 0]);

  it("mỗi bone là cặp tên hợp lệ và có vị trí FK tương ứng", () => {
    expect(BONES.length).toBeGreaterThan(0);
    for (const bone of BONES) {
      expect(bone).toHaveLength(2);
      const [a, b] = bone;
      expect(typeof a).toBe("string");
      expect(typeof b).toBe("string");
      expect(rest[a], `bone tham chiếu khớp không có trong FK: ${a}`).toBeDefined();
      expect(rest[b], `bone tham chiếu khớp không có trong FK: ${b}`).toBeDefined();
    }
  });
});
