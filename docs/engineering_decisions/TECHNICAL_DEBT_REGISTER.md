# Technical debt register

> Cập nhật 2026-12-08 · DEC-DEBT · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Rà mã, không chỉnh implementation

| Debt | Module | Hậu quả | Evidence | Cải tiến đề xuất và cách xác minh | Ưu tiên |
| --- | --- | --- | --- | --- | --- |
| Nhánh IK JS/Python có config/gates riêng | MAN-01 | Preview và runner có thể khác nghiệm, giới hạn hoặc frame | [JS](../../web_dashboard/frontend/src/features/arm-ik/armIk.js) · [Python](../../web_dashboard/backend/drivers/box_grip_ik.py) | Fixture chung pose/size/seed, kiểm parity hoặc tách lý do khác biệt | P0 |
| Pose/status IPC replace từng file | PER-03 | Snapshot pose và diagnostic có thể khác epoch nếu đọc đúng biên chuyển | [Supervisor](../../unitreeg1_ws/scripts/foundationpose_service.py#L426) | Shared generation ID hoặc envelope atomically updated. Thử xen kẽ writer/reader offline | P0 |
| Cloud filter thay header stamp | MAP-01 | Dễ dùng nhầm normalized stamp làm source time | [Filter](../../unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp#L159) | Log raw stamp và augmentation metadata, test replay skew | P1 |
| Hoàn nguyên profile thất bại chỉ log trong wrapper | BOX-01 | Lỗi cleanup có thể tồn dù task trả thành công | [Managed motion](../../web_dashboard/backend/drivers/managed_motion.py#L315) | Structured cleanup result cho operator và giữ veto tới khi đã xác nhận | P0 |
| Path tuyệt đối với lattice/service và model | DEP-01, NAV-01 | Clone sang root mới chưa chạy lại | [Nav2 YAML](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml#L282) | Asset resolver dựa vào installed share/approved override, test staging path | P1 |
| Geometry calibration và tool offset chia nhiều profile | CAL-01 | Drift giữa TF ROS, browser, IK và approach | [Safety YAML](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml) · [Alignment YAML](../../unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml) | Manifest parent/child/axis và effective profile, holdout độc lập | P0 |
| Stop ack khác terminal | SCN-01 | Operator có thể tưởng xong dù driver thread chưa thoát | [Runner](../../web_dashboard/backend/drivers/script_runner.py#L1020) | Hiển thị stopping/finished rõ, test driver timeout và duplicate start | P0 |
| Counter clip dồn kích thước buffer | WEB-02 | Số frame UI có thể lệch file export sau nhiều flush | [usePoseClip](../../web_dashboard/frontend/src/features/pose/hooks/usePoseClip.js#L57) | Unit test counter/length, giữ sample cadence thật trong metadata | P2 |
| Thiếu metadata end-to-end | TEST-01 | Khó nối solver input với outcome và quan sát nhiệt/tải | [RX-06](../16_testing_validation/EXPERIMENT_REGISTER.md) | Invariant trial/pose/goal/joint command ID, đồng hồ và outcome tách riêng | P0 |
| Hash model và nguồn voice upstream còn mở | PER-02/03, AI-01 | Replay khó lặp và provenance câu trả lời chưa pin | E01 / [Asset manifest](../19_operation_handover/MODEL_AND_DATA_ASSETS.md) | Hồ sơ version/license/authority, test trong profile cô lập | P1 |

Mức ưu tiên định hướng review. Các hàng “có thể” là inference E9 chờ fixture trước khi coi là incident. Không sửa mã trong đợt này.
