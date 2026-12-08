# Arm IK tương tác, preview và áp dụng joint target

> Cập nhật 2026-12-08 · MAN-01/UI · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · chưa kiểm phần cứng đầy đủ

**English technical abstract.** Browser IK preview applies UI-level constraints before handing off a joint target to the backend.

`armIk.js` có `armForwardKinematics`, `solveArmIk`, `armTargetsOutsideReach`, `boxGripTargets` và `solveBoxGripIk`. Page giữ target, solution và preview rồi gửi `/api/joints/pose-target` trên đường apply. [Backend solver](BIMANUAL_INVERSE_KINEMATICS.md) phục vụ kịch bản. Cần review parity khi đổi hình học, joint limits hoặc tolerances.

| Knob trong browser | Code | Ý nghĩa |
| --- | ---: | --- |
| ARM_MAX_REACH_M | 0,54 m | Giới hạn sơ bộ từ vai trong mô hình |
| OPEN_GRIP_CLEARANCE_M | 0,09 m | Độ hở target hai bên trong open grip |
| IK_POSITION_TOLERANCE_M | 0,040 m | Ngưỡng nghiệm UI |
| IK_ORIENTATION_TOLERANCE_RAD | 40° quy đổi rad | Ngưỡng orientation UI |

Tầm với dưới tải, clearance thật và giới hạn actuator cần kiểm cơ khí. [Solver JS](../../web_dashboard/frontend/src/features/arm-ik/armIk.js) · [Apply UI](../../web_dashboard/frontend/src/features/arm-ik/ArmIkPage.jsx) · [API](../../web_dashboard/backend/api/joint_control_api.py).
