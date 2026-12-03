import { describe, it, expect } from "vitest";
import { fk } from "@/core/robot/kinematics";
import { ROBOT_BASE_HEIGHT } from "@/features/pose/scene/lib/coords";

const REST = Array.from({ length: 29 }, () => 0);
const RPY = [0, 0, 0];

describe("fk() forward kinematics", () => {
  it("trả về các khớp chính + ảo ở tư thế nghỉ", () => {
    const p = fk(REST, RPY);
    for (const key of ["pelvis", "torso", "head", "neck", "l_foot", "r_foot", "l_knee", "r_knee", "l_hand", "r_hand"]) {
      expect(p[key], `thiếu khớp ${key}`).toBeDefined();
      expect(p[key]).toHaveLength(3);
    }
  });

  it("pelvis nằm ở độ cao gốc (~0.793 m)", () => {
    const p = fk(REST, RPY);
    expect(p.pelvis[2]).toBeCloseTo(ROBOT_BASE_HEIGHT, 5);
  });

  it("mọi toạ độ là số hữu hạn", () => {
    const p = fk(REST, RPY);
    for (const [name, xyz] of Object.entries(p)) {
      for (const v of xyz) expect(Number.isFinite(v), `${name} có giá trị không hữu hạn`).toBe(true);
    }
  });

  it("trái/phải đối xứng theo trục Y ở tư thế nghỉ", () => {
    const p = fk(REST, RPY);
    expect(p.l_knee[1]).toBeCloseTo(-p.r_knee[1], 6); // y trái = -y phải
    expect(p.l_knee[0]).toBeCloseTo(p.r_knee[0], 6);
    expect(p.l_knee[2]).toBeCloseTo(p.r_knee[2], 6);
  });

  it("chống dữ liệu lỗi: null / mảng ngắn / NaN không làm vỡ", () => {
    expect(() => fk(null, null)).not.toThrow();
    const p1 = fk(null, null);
    expect(Number.isFinite(p1.pelvis[2])).toBe(true);

    const p2 = fk([0.5, NaN, 1], [NaN, 0, 0]); // thiếu phần tử + NaN
    for (const xyz of Object.values(p2)) {
      for (const v of xyz) expect(Number.isFinite(v)).toBe(true);
    }
  });

  it("tất định: cùng input cho cùng output", () => {
    expect(fk(REST, RPY)).toEqual(fk(REST, RPY));
  });
});
