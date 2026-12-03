import { describe, expect, it } from "vitest";
import {
  ARM_IK_JOINTS,
  ARM_MAX_REACH_M,
  ARM_RELEASE_Q,
  CLOSED_POSITION_TOLERANCE_M,
  CLOSE_SHOULDER_ROLL_FOLD_RAD,
  DEFAULT_BOX_SIZE,
  MAX_SHOULDER_ABDUCTION_RAD,
  OPEN_GRIP_CLEARANCE_M,
  armTargetDistanceFromShoulder,
  armTargetsOutsideReach,
  armForwardKinematics,
  boxGripTargets,
  buildRobotAngles,
  getDefaultBoxTarget,
  getDefaultIkTarget,
  getArmReleaseSolution,
  rotationFromRpy,
  rpyFromRotation,
  shoulderRollLimitsForBoxWidth,
  solveArmIk,
  solveBoxGripIk,
  targetMatrixFromPose,
} from "../armIk";
import { JOINT_LIMITS } from "@/core/robot/joints";

function wristZErrorRad(side, q) {
  const rotation = armForwardKinematics(side, q).rotation;
  return Math.acos(Math.max(-1, Math.min(1, rotation[2][2])));
}

function withWristRoll(q, angle) {
  return [...q.slice(0, 4), angle, ...q.slice(5)];
}

describe("arm IK", () => {
  it("uses the URDF rubber-hand palm frame as the IK endpoint", () => {
    for (const [side, expectedLocalOffset] of [
      ["left", [0.1074147, -0.0116273, 0.0102105]],
      ["right", [0.1074140, 0.0116273, 0.0102105]],
    ]) {
      const fk = armForwardKinematics(side, Array(7).fill(0));
      const wrist = fk.frames[fk.frames.length - 2];
      const worldDelta = fk.position.map((value, i) => value - wrist.t[i]);
      const localDelta = [0, 1, 2].map((col) => (
        wrist.R[0][col] * worldDelta[0]
        + wrist.R[1][col] * worldDelta[1]
        + wrist.R[2][col] * worldDelta[2]
      ));
      expectedLocalOffset.forEach((value, i) => {
        expect(localDelta[i]).toBeCloseTo(value, 8);
      });
    }
  });

  for (const side of ["left", "right"]) {
    it(`giải được target mặc định cho tay ${side}`, () => {
      const target = getDefaultIkTarget(side);
      const result = solveArmIk({
        side,
        targetPosition: target.position,
        targetRpy: target.rpy,
        mode: "point",
      });

      expect(result.success).toBe(true);
      expect(result.positionErrorM).toBeLessThan(0.02);
      expect(result.q).toHaveLength(7);
      result.q.forEach((q, index) => {
        const limit = JOINT_LIMITS[ARM_IK_JOINTS[side][index]];
        expect(q).toBeGreaterThanOrEqual(limit.min);
        expect(q).toBeLessThanOrEqual(limit.max);
      });
    });
  }

  it("chỉ dùng Release khi điểm nắm vượt vùng với hình học của vai", () => {
    const box = getDefaultBoxTarget();
    const reachableGrips = boxGripTargets({
      boxPosition: box.position,
      boxRpy: box.rpy,
      boxSize: box.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });
    expect(armTargetsOutsideReach(reachableGrips)).toBe(false);
    expect(armTargetDistanceFromShoulder(
      "left",
      reachableGrips.left.position,
    )).toBeLessThan(ARM_MAX_REACH_M);

    const unreachableGrips = {
      left: { position: [1, 1, 2] },
      right: { position: [1, -1, 2] },
    };
    expect(armTargetsOutsideReach(unreachableGrips)).toBe(true);
  });

  it("ưu tiên tới điểm nắm trước khi tối ưu hướng mặt thùng", () => {
    const box = getDefaultBoxTarget();
    const grips = boxGripTargets({
      boxPosition: box.position,
      boxRpy: [0, 0, Math.PI / 2],
      boxSize: box.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });
    const roll = shoulderRollLimitsForBoxWidth({
      side: "left",
      boxWidth: box.size[1],
      mode: "open",
    });
    const result = solveArmIk({
      side: "left",
      targetPosition: grips.left.position,
      targetRpy: grips.left.rpy,
      mode: "axis",
      controlledJointIds: [15, 16, 17, 18, 19],
      jointLimits: {
        16: roll,
        17: { min: -Math.PI / 3, max: Math.PI / 3 },
        19: { min: 0, max: 0 },
      },
      orientationWeight: 0.05,
      positionToleranceM: 0.025,
      orientationToleranceRad: 0.75,
    });

    expect(result.positionErrorM).toBeLessThanOrEqual(0.025);
    expect(result.orientationErrorRad).toBeGreaterThan(0.75);
    expect(result.success).toBe(false);
  });

  it("tạo đúng ma trận đồng nhất 4x4", () => {
    const matrix = targetMatrixFromPose([0.4, 0.2, 1.0], [0, 0, 0]);
    expect(matrix).toEqual([
      [1, 0, 0, 0.4],
      [0, 1, 0, 0.2],
      [0, 0, 1, 1.0],
      [0, 0, 0, 1],
    ]);
  });

  it("chuyển đổi RPY và ma trận xoay hai chiều", () => {
    const rpy = [0.35, -0.4, 1.1];
    const restored = rpyFromRotation(rotationFromRpy(rpy));
    restored.forEach((value, index) => {
      expect(value).toBeCloseTo(rpy[index], 8);
    });
  });

  it("chỉ ghi góc vào đúng tay được chọn", () => {
    const q = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7];
    const angles = buildRobotAngles("right", q);
    expect(angles).toHaveLength(29);
    expect(angles.slice(22, 29)).toEqual(q);
    expect(angles.slice(15, 22)).toEqual(Array(7).fill(0));
    expect(armForwardKinematics("right", q).position).toHaveLength(3);
  });

  for (const config of [
    {
      side: "left",
      controlled: [15, 16, 17, 18, 19],
      rollId: 16,
      yawId: 17,
      wristRollId: 19,
    },
    {
      side: "right",
      controlled: [22, 23, 24, 25, 26],
      rollId: 23,
      yawId: 24,
      wristRollId: 26,
    },
  ]) {
    it(`giải vai-khuỷu và căn Wrist roll song song Z khi tay ${config.side} bám thùng`, () => {
      const box = getDefaultBoxTarget();
      expect(box.size).toEqual(DEFAULT_BOX_SIZE);
      const grips = boxGripTargets({
        boxPosition: box.position,
        boxRpy: box.rpy,
        boxSize: box.size,
      });
      const result = solveArmIk({
        side: config.side,
        targetPosition: grips[config.side].position,
        targetRpy: grips[config.side].rpy,
        mode: "point",
        controlledJointIds: config.controlled,
        jointLimits: {
          [config.rollId]: { min: -15 * Math.PI / 180, max: 15 * Math.PI / 180 },
          [config.yawId]: { min: -Math.PI / 3, max: Math.PI / 3 },
          [config.wristRollId]: { min: 0, max: 0 },
        },
      });

      expect(result.controlledJointIds).toEqual(config.controlled);
      expect(result.controlledJointIndices).toEqual([0, 1, 2, 3, 4]);
      const wristLimit = JOINT_LIMITS[config.wristRollId];
      expect(result.q[4]).toBeGreaterThanOrEqual(wristLimit.min);
      expect(result.q[4]).toBeLessThanOrEqual(wristLimit.max);
      const baseline = wristZErrorRad(config.side, withWristRoll(result.q, 0));
      expect(result.wristZErrorRad).toBeLessThan(baseline - 0.01);
      expect(result.q.slice(5)).toEqual([0, 0]);
      expect(Math.abs(result.q[1])).toBeLessThanOrEqual(15 * Math.PI / 180);
      expect(Math.abs(result.q[2])).toBeLessThanOrEqual(Math.PI / 3);
      expect(result.success).toBe(true);
    });
  }

  for (const mode of [
    {
      name: "mở",
      wristYawLimits: { min: 0, max: 0 },
      orientationToleranceRad: 0.75,
    },
    {
      name: "đóng",
      wristYawLimits: { min: -Math.PI / 9, max: Math.PI / 9 },
      orientationToleranceRad: 1.0,
    },
  ]) {
    it(`căn hai tay theo mặt thùng ở chế độ ${mode.name}`, () => {
      const box = getDefaultBoxTarget();
      const grips = boxGripTargets({
        boxPosition: box.position,
        boxRpy: box.rpy,
        boxSize: box.size,
        gripClearance: mode.name === "mở" ? OPEN_GRIP_CLEARANCE_M : 0,
      });
      // Mốc "anchor" cho chế độ đóng LUÔN ở OPEN_GRIP_CLEARANCE_M (khớp đúng
      // solveBoxGripIk's anchorGripTargets) — KHÔNG dùng lại `grips` phía
      // trên (đó là mốc 0-clearance của bước đóng thật), dù cùng box. Từng
      // dùng nhầm `grips` làm openReference khiến nó tự giải theo đích 0-
      // clearance nhưng với jointLimits "mở" (roll rộng) — sai lệch mốc so
      // với thật, chỉ không lộ rõ khi CLOSE_SHOULDER_ROLL_FOLD_RAD còn nhỏ
      // (3°) nên sai số vẫn lọt qua ngưỡng cũ; khép rộng hơn thì lộ hẳn.
      const anchorGrips = boxGripTargets({
        boxPosition: box.position,
        boxRpy: box.rpy,
        boxSize: box.size,
        gripClearance: OPEN_GRIP_CLEARANCE_M,
      });
      const configs = [
        {
          side: "left",
          baseId: 15,
          controlled: [15, 16, 17, 18, 19, 21],
          rollId: 16,
          yawId: 17,
          wristRollId: 19,
          wristYawId: 21,
        },
        {
          side: "right",
          baseId: 22,
          controlled: [22, 23, 24, 25, 26, 28],
          rollId: 23,
          yawId: 24,
          wristRollId: 26,
          wristYawId: 28,
        },
      ];

      for (const config of configs) {
        const roll = shoulderRollLimitsForBoxWidth({
          side: config.side,
          boxWidth: DEFAULT_BOX_SIZE[1],
          mode: "open",
        });
        const openReference = mode.name === "đóng"
          ? solveArmIk({
              side: config.side,
              targetPosition: anchorGrips[config.side].position,
              targetRpy: anchorGrips[config.side].rpy,
              mode: "axis",
              controlledJointIds: config.controlled,
              jointLimits: {
                [config.rollId]: roll,
                [config.yawId]: { min: -Math.PI / 3, max: Math.PI / 3 },
                [config.wristRollId]: { min: 0, max: 0 },
                [config.wristYawId]: { min: 0, max: 0 },
              },
              orientationWeight: 0.05,
              positionToleranceM: 0.025,
              orientationToleranceRad: 0.75,
            })
          : null;
        const jointLimits = mode.name === "đóng"
          ? {
              [config.baseId]: {
                min: openReference.q[0],
                max: openReference.q[0],
              },
              [config.rollId]: {
                min: openReference.q[1] - (config.side === "left" ? 1 : -1) * CLOSE_SHOULDER_ROLL_FOLD_RAD,
                max: openReference.q[1] - (config.side === "left" ? 1 : -1) * CLOSE_SHOULDER_ROLL_FOLD_RAD,
              },
              [config.yawId]: {
                min: openReference.q[2],
                max: openReference.q[2],
              },
              [config.wristRollId]: {
                min: openReference.q[4],
                max: openReference.q[4],
              },
              [config.wristYawId]: mode.wristYawLimits,
            }
          : {
              [config.rollId]: roll,
              [config.yawId]: { min: -Math.PI / 3, max: Math.PI / 3 },
              [config.wristRollId]: { min: 0, max: 0 },
              [config.wristYawId]: mode.wristYawLimits,
            };
        // Chế độ đóng dùng CLOSED_POSITION_TOLERANCE_M (0.04) — ĐÚNG dung sai
        // solveBoxGripIk's bước "0-clearance thật" thật sự dùng (xem armIk.js),
        // không phải 0.025 của bước anchor/chế độ mở — khác nhau có chủ ý vì
        // đã đóng băng 4/6 khớp (vai+wrist-roll) theo anchor, chỉ còn elbow +
        // wrist-yaw bù vị trí, cần dung sai rộng hơn mới hội tụ được với mọi
        // góc khép.
        const positionToleranceM = mode.name === "đóng" ? CLOSED_POSITION_TOLERANCE_M : 0.025;
        const result = solveArmIk({
          side: config.side,
          targetPosition: grips[config.side].position,
          targetRpy: grips[config.side].rpy,
          mode: "axis",
          controlledJointIds: config.controlled,
          jointLimits,
          orientationWeight: 0.05,
          positionToleranceM,
          orientationToleranceRad: mode.orientationToleranceRad,
          // KHÔNG tự canh lòng bàn tay nằm ngang bằng wrist roll ở cả 2 chế độ
          // nữa (theo yêu cầu) — joint 19/26 đã "bất hoạt" (min=max=0) ở
          // jointLimitsForArmMode/frozen(4) nên không có cờ này thì tự về 0,
          // khớp đúng solveBoxGripIk (xem docstring alignWristRoll ở solveArmIk).
          alignWristRoll: false,
        });

        expect(result.controlledJointIndices).toEqual([0, 1, 2, 3, 4, 6]);
        expect(result.wristZErrorRad).toBeNull();
        if (mode.name === "đóng") {
          expect(result.q[0]).toBe(openReference.q[0]);
          const rollShift = (config.side === "left" ? 1 : -1) * CLOSE_SHOULDER_ROLL_FOLD_RAD;
          expect(result.q[1]).toBeCloseTo(openReference.q[1] - rollShift);
          expect(result.q[2]).toBe(openReference.q[2]);
          expect(result.q[4]).toBe(openReference.q[4]);
        } else {
          expect(result.q[1]).toBeGreaterThanOrEqual(roll.min);
          expect(result.q[1]).toBeLessThanOrEqual(roll.max);
        }
        expect(result.q[6]).toBeGreaterThanOrEqual(mode.wristYawLimits.min);
        expect(result.q[6]).toBeLessThanOrEqual(mode.wristYawLimits.max);
        expect(result.positionErrorM).toBeLessThanOrEqual(positionToleranceM);
        expect(result.orientationErrorRad).toBeLessThanOrEqual(mode.orientationToleranceRad);
        expect(result.success).toBe(true);
      }
    });
  }

  it("căn Wrist roll không tệ hơn góc 0 khi thùng xoay nhiều hướng", () => {
    const box = getDefaultBoxTarget();
    for (const yaw of [0, Math.PI / 4, Math.PI / 2, Math.PI]) {
      const grips = boxGripTargets({
        boxPosition: box.position,
        boxRpy: [0, 0, yaw],
        boxSize: box.size,
        gripClearance: OPEN_GRIP_CLEARANCE_M,
      });
      for (const side of ["left", "right"]) {
        const roll = shoulderRollLimitsForBoxWidth({
          side,
          boxWidth: box.size[1],
          mode: "open",
        });
        const baseId = side === "left" ? 15 : 22;
        const result = solveArmIk({
          side,
          targetPosition: grips[side].position,
          targetRpy: grips[side].rpy,
          mode: "axis",
          controlledJointIds: [baseId, baseId + 1, baseId + 2, baseId + 3, baseId + 4],
          jointLimits: {
            [baseId + 1]: roll,
            [baseId + 2]: { min: -Math.PI / 3, max: Math.PI / 3 },
            [baseId + 4]: { min: 0, max: 0 },
          },
          orientationWeight: 0.05,
          positionToleranceM: 0.025,
          orientationToleranceRad: 0.75,
        });
        const wristLimit = JOINT_LIMITS[baseId + 4];
        expect(result.q[4]).toBeGreaterThanOrEqual(wristLimit.min);
        expect(result.q[4]).toBeLessThanOrEqual(wristLimit.max);
        const baseline = wristZErrorRad(side, withWristRoll(result.q, 0));
        expect(result.wristZErrorRad).toBeLessThanOrEqual(baseline + 1e-6);
      }
    }
  });

  it("tăng góc Shoulder roll khi chiều rộng Y của thùng tăng", () => {
    const narrowLeft = shoulderRollLimitsForBoxWidth({
      side: "left",
      boxWidth: 0.2,
      mode: "open",
    });
    const defaultLeft = shoulderRollLimitsForBoxWidth({
      side: "left",
      boxWidth: 0.36,
      mode: "open",
    });
    const wideLeft = shoulderRollLimitsForBoxWidth({
      side: "left",
      boxWidth: 0.6,
      mode: "open",
    });
    const wideRight = shoulderRollLimitsForBoxWidth({
      side: "right",
      boxWidth: 0.6,
      mode: "open",
    });

    expect(narrowLeft.min * 180 / Math.PI).toBeCloseTo(-8);
    expect(defaultLeft.min * 180 / Math.PI).toBeCloseTo(2.4);
    expect(defaultLeft.max * 180 / Math.PI).toBeCloseTo(42.4);
    expect(wideLeft.max * 180 / Math.PI).toBeCloseTo(58);
    expect(wideRight.min).toBeCloseTo(-wideLeft.max);
    expect(wideRight.max).toBeCloseTo(-wideLeft.min);
  });

  it("đặt trục tiến của hai tay song song với hai mặt bên thùng", () => {
    const box = getDefaultBoxTarget();
    const grips = boxGripTargets({
      boxPosition: box.position,
      boxRpy: box.rpy,
      boxSize: box.size,
    });

    const localXAxis = (rotation) => [rotation[0][0], rotation[1][0], rotation[2][0]];
    expect(localXAxis(grips.left.rotation)).toEqual([1, 0, 0]);
    expect(localXAxis(grips.right.rotation)).toEqual([1, 0, 0]);
  });

  it("bù tâm bàn tay ra ngoài mặt thùng khi mở rộng Shoulder roll", () => {
    const box = getDefaultBoxTarget();
    const grips = boxGripTargets({
      boxPosition: box.position,
      boxRpy: box.rpy,
      boxSize: box.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });

    // Tự tính từ hằng số thay vì hardcode — 0.28 (nửa rộng thùng 0.18 +
    // OPEN_GRIP_CLEARANCE_M cũ 0.10) đã gãy khi OPEN_GRIP_CLEARANCE_M đổi
    // (0.10 → 0.07) do tinh chỉnh thực nghiệm trên robot thật.
    const expectedOffset = box.size[1] / 2 + OPEN_GRIP_CLEARANCE_M;
    expect(grips.left.position[1] - box.position[1]).toBeCloseTo(expectedOffset);
    expect(grips.right.position[1] - box.position[1]).toBeCloseTo(-expectedOffset);
  });

  it("không đổi bên tay khi thùng xoay 180° (tránh vươn tay chéo qua người)", () => {
    const box = getDefaultBoxTarget();
    const grips = boxGripTargets({
      boxPosition: box.position,
      boxRpy: [0, 0, Math.PI],
      boxSize: box.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });

    // Xoay 180° làm mặt +Y CỤC BỘ đổi hẳn sang phía world -Y (bên phải
    // người) — nếu boxGripTargets() không tự đổi bên cho khớp, tay trái sẽ
    // bị gán điểm nắm bên world -Y (phải vươn CHÉO qua người). Bất kể góc
    // xoay, tay trái PHẢI luôn ở world +Y (trái người), tay phải ở world -Y.
    expect(grips.left.position[1] - box.position[1]).toBeGreaterThan(0);
    expect(grips.right.position[1] - box.position[1]).toBeLessThan(0);
  });

  it("nghiệm IK giống hệt 0° khi thùng xoay 180° (thùng đối xứng nhìn y hệt, chỉ đổi bên tay)", () => {
    // Trước fix: targetRotation dùng thẳng boxRotation nên ở 180° trục X cục
    // bộ mục tiêu bị lật ngược hẳn so với 0°, solver ráng canh theo hướng đó
    // ra tư thế vẹo (orientationErrorRad tăng gấp ~4 lần, success false) dù
    // thùng đối xứng nhìn y hệt lúc 0° — xem docstring boxGripTargets().
    const box = getDefaultBoxTarget();
    const at = (yaw) => solveBoxGripIk({
      boxPosition: box.position,
      boxRpy: [0, 0, yaw],
      boxSize: box.size,
      armMode: "open",
    }).solutions;

    const flat = at(0);
    const rotated = at(Math.PI);
    for (const side of ["left", "right"]) {
      expect(rotated[side].success).toBe(true);
      expect(rotated[side].orientationErrorRad).toBeCloseTo(flat[side].orientationErrorRad, 3);
      expect(rotated[side].positionErrorM).toBeCloseTo(flat[side].positionErrorM, 3);
    }
  });

  it("thu điểm nắm vào trong khi thùng ở gần vai (tránh vai dang quá rộng/IK không hội tụ)", () => {
    // Trước fix: offset trái-phải LUÔN CỐ ĐỊNH (nửa rộng thùng + khoảng hở),
    // không quan tâm thùng gần/xa vai — thùng sát ngực (đo thật ~0.1875m tới
    // vai) đòi hỏi góc dang vai ~56° để với đúng offset đó, IK KHÔNG HỘI TỤ
    // (positionErrorM vượt hẳn tolerance, success=false) — đúng lỗi người
    // dùng báo ("hai tay dang sang hai bên quá nhiều", "chưa tới điểm nắm").
    const closeBox = { position: [0.1875, 0, 0.9352], size: [0.24, 0.36, 0.15] };
    const farBox = { position: [0.3682, 0, 0.9352], size: closeBox.size };

    const closeTargets = boxGripTargets({
      boxPosition: closeBox.position, boxRpy: [0, 0, 0], boxSize: closeBox.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });
    const farTargets = boxGripTargets({
      boxPosition: farBox.position, boxRpy: [0, 0, 0], boxSize: farBox.size,
      gripClearance: OPEN_GRIP_CLEARANCE_M,
    });
    const closeOffsetY = closeTargets.left.position[1] - closeBox.position[1];
    const farOffsetY = farTargets.left.position[1] - farBox.position[1];
    const desiredOffset = closeBox.size[1] / 2 + OPEN_GRIP_CLEARANCE_M;

    // Thùng gần → offset bị CO LẠI (nhỏ hơn nửa rộng+hở mong muốn); thùng xa
    // hơn (trong tầm góc dang cho phép) → giữ nguyên offset mong muốn.
    expect(closeOffsetY).toBeLessThan(desiredOffset);
    expect(farOffsetY).toBeCloseTo(desiredOffset, 3);

    const shoulderPosition = armForwardKinematics("left", Array(7).fill(0)).frames[0].t;
    const reachM = Math.hypot(...closeBox.position.map((v, i) => v - shoulderPosition[i]));
    // Offset đã co đúng bằng góc dang trần cho phép (không co ít hơn/nhiều hơn).
    expect(closeOffsetY).toBeCloseTo(reachM * Math.tan(MAX_SHOULDER_ABDUCTION_RAD), 3);

    const { solutions } = solveBoxGripIk({
      boxPosition: closeBox.position, boxRpy: [0, 0, 0], boxSize: closeBox.size, armMode: "open",
    });
    expect(solutions.left.success).toBe(true);
    expect(solutions.right.success).toBe(true);
  });

  it("wrist roll tự canh nằm ngang ở chế độ mở (alignWristRoll bật lại theo yêu cầu)", () => {
    const box = getDefaultBoxTarget();
    const { solutions } = solveBoxGripIk({
      boxPosition: box.position, boxRpy: [0, 0, 0], boxSize: box.size, armMode: "open",
    });
    // q[4] = wrist roll (19/26) — canh nằm ngang thật sự phải LỆCH khỏi 0
    // (khác 0 nghĩa là đang tự chỉnh, không còn bị khoá cứng như trước).
    expect(Math.abs(solutions.left.q[4])).toBeGreaterThan(0.01);
    expect(solutions.left.wristZErrorRad).not.toBeNull();
    expect(solutions.left.q[4]).toBeCloseTo(-solutions.right.q[4]);
  });

  it("solveBoxGripIk({armMode:'close'}) thật sự hội tụ ở box mặc định — OPEN_GRIP_CLEARANCE_M và CLOSE_SHOULDER_ROLL_FOLD_RAD RÀNG BUỘC lẫn nhau", () => {
    // Bài học thật: bản test "căn hai tay theo mặt thùng ở chế độ đóng" phía
    // trên tự DỰNG LẠI pipeline (không gọi solveBoxGripIk) nên từng không bắt
    // được lúc hai hằng số trên đổi lệch nhau khiến chế độ đóng THẬT fail
    // (OPEN_GRIP_CLEARANCE_M 0.07m + CLOSE_SHOULDER_ROLL_FOLD_RAD 17° từng ra
    // positionErrorM 0.049m > CLOSED_POSITION_TOLERANCE_M — vẫn "xanh" ở test
    // kia vì nó không đi qua đúng hàm này). Gọi THẲNG hàm thật để khoá lại.
    const box = getDefaultBoxTarget();
    const { solutions } = solveBoxGripIk({
      boxPosition: box.position, boxRpy: [0, 0, 0], boxSize: box.size, armMode: "close",
    });
    for (const side of ["left", "right"]) {
      expect(solutions[side].success).toBe(true);
      expect(solutions[side].positionErrorM).toBeLessThanOrEqual(CLOSED_POSITION_TOLERANCE_M);
    }
  });

  for (const side of ["left", "right"]) {
    it(`hạ tay ${side} xuống pose Release an toàn`, () => {
      const release = getArmReleaseSolution(side);
      const holding = armForwardKinematics(side, [
        -0.55,
        side === "left" ? 0.15 : -0.15,
        side === "left" ? -0.15 : 0.15,
        1.0,
        0,
        0.15,
        0,
      ]);

      expect(release.isRelease).toBe(true);
      expect(release.q).toEqual(ARM_RELEASE_Q[side]);
      expect(release.controlledJointIds).toEqual(
        side === "left" ? [15, 16, 17, 18, 19] : [22, 23, 24, 25, 26],
      );
      release.q.forEach((q, index) => {
        const limit = JOINT_LIMITS[ARM_IK_JOINTS[side][index]];
        expect(q).toBeGreaterThanOrEqual(limit.min);
        expect(q).toBeLessThanOrEqual(limit.max);
      });
      expect(release.current.position[2]).toBeLessThan(holding.position[2]);
    });
  }
});
