# Chỉ mục bằng chứng và giới hạn suy diễn

> Cập nhật 2026-12-08 · INV-EVID · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED trong phạm vi từng bằng chứng

| Evidence ID | Nguồn | Khẳng định được | Không đủ để kết luận |
| --- | --- | --- | --- |
| E01 | [Ảnh chụp môi trường](ENVIRONMENT_SNAPSHOT.md) | Ubuntu aarch64, Orin NX, hiện diện các service tại thời điểm đọc | Graph live, profile tham số, lệnh robot hoặc kết quả tác vụ |
| E02 | [Capture 23/10](../../g1_paper_experiments/experiment_data_g1_2026-10-23/RGBD_SYNC_AND_TRACKING_2026-10-23.md) | 92/92 frame nguồn có pose hợp lệ và cặp RGB/depth cùng ID, trong cửa sổ 34,485 s | Accuracy tuyệt đối, độ bền tải hoặc tỉ lệ thành công dài hạn |
| E03 | [Kết quả đo và thống kê 23/10](../../g1_paper_experiments/experiment_data_g1_2026-10-23/PDF_MEASURED_RESULTS_2026-10-23.md) | Feedback lịch sử, timing worker, giới hạn thử nghiệm IK | Latency đến command, grasp/lift, accuracy end-effector toàn tập |
| E04 | [CAL05 holdout](../../g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md) | Residual chẩn đoán trên holdout bố trí khác | Extrinsic deploy 6-DoF hoặc ground truth |
| E05 | [Alignment dry-run](../../g1_paper_experiments/experiment_data_g1_2026-10-23/ALIGNMENT_DRY_RUN_2026-10-23.md) | Đánh giá kiểm tra và mục tiêu theo dry-run | Chuyển động approach hoặc gắp |
| E06 | [Log thử nghiệm payload](../../unitreeg1_ws/log/close_table_approach/README.md) | Một số trường hợp clearance, tốc độ và carry có giám sát | Tự động mang-đặt toàn bộ, chứng nhận an toàn hoặc tốc độ tối đa vật lý |
| E07 | [Bộ test ROS](../../unitreeg1_ws/src/g1_nav_bringup/test) và [bộ test backend](../../web_dashboard/backend/tests) | Có contract/unit tests kiểm tra các nhánh mã | Test suite pass trong audit hoặc kết quả với phần cứng |
| E08 | [Xiaozhi Phase 3](../../web_dashboard/XIAOZHI_PHASE3.md), [Phase 4](../../web_dashboard/XIAOZHI_PHASE4.md) | Lịch sử phase trình duyệt và MCP | Mic/loa vật lý đang dùng hôm nay |
| E09 | [SLAM recovery](../../g1_paper_experiments/experiment_data_g1_2026-10-23/SLAM_RECOVERY_2026-10-23.md) | Nhật ký tình huống phục hồi hệ định vị | Nguyên nhân gốc thuật toán vendor và tái lập mọi lỗi |
| E10 | [Tổng hợp operator B0–B4](../../g1_paper_experiments/exports/OPERATOR_AGGREGATE_B0_B4_2026-10-21.md) | Tổng hợp hồi cứu theo mức bằng chứng của operator | Kết quả từng trial hoặc phân loại nguyên nhân |
| E11 | [Nguồn thử nghiệm](../../g1_paper_experiments/README.md), [manifest dữ liệu](../../DU_LIEU_BAN_GIAO.txt) | Chỉ đường tới file và export lịch sử | Tính toàn vẹn của bản sao trên hệ thống nhận nếu chưa checksum |

Khi trích số liệu, giữ ngày, cửa sổ đo, người/thiết bị quan sát, đơn vị, cách loại trùng và giới hạn tập mẫu. [Mẫu kết quả báo cáo](../report_sections/14_Experimental_Results.md) dùng các ID trên.

## Kiểu bằng chứng V2 và locator

Giữ E01–E11 làm **ID cũ** để các tài liệu và báo cáo tiếp tục truy xuất. Hệ V2 thêm cột **loại E1–E10** và mã locator `V2-Sxx`. E1 source, E2 configuration, E3 capture runtime, E4 log lịch sử, E5 measurements, E6 operator observations, E7 tài liệu hãng, E8 upstream/paper, E9 engineering inference, E10 proposed development. E10 trong bảng ID cũ là operator aggregate, thuộc loại E6.

| Locator | Loại | Repository/revision và điểm xác minh | Claim và giới hạn |
| --- | --- | --- | --- |
| V2-S01 | E1 | BLONG_DEV @ 290c1b0, đọc 08/12 · [DdsRgbdSource.read](../../unitreeg1_ws/scripts/foundationpose_dds.py#L513) | Exact stamp pairing trong ROS branch, phép so tolerance ở legacy; cảnh live không được đo lại |
| V2-S02 | E1 | BLONG_DEV @ 290c1b0 · [FoundationPoseSupervisor._publish_pose_if_changed](../../unitreeg1_ws/scripts/foundationpose_service.py#L426) | DDS JSON matrix/valid khác stdout vector/quaternion |
| V2-S03 | E1/E2 | BLONG_DEV @ 290c1b0 · [LocalizationAdapter::on_slam_odom](../../unitreeg1_ws/src/g1_nav_safety/src/localization_adapter_node.cpp#L257) · [safety.yaml](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml#L61) | Cặp theo stamp, candidate jump và default/config. Không xác minh effective runtime |
| V2-S04 | E1 | BLONG_DEV @ 290c1b0 · [CloudFilterNode::on_cloud](../../unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp#L159) | Output stamp reissued ở node; cần raw stamp để đo latency |
| V2-S05 | E1/E2 | BLONG_DEV @ 290c1b0 · [Nav launch](../../unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py) · [profile](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml) | Graph profile và plugin đã cấu hình, không chứng minh lifecycle live |
| V2-S06 | E1 | BLONG_DEV @ 290c1b0 · [run_alignment](../../web_dashboard/backend/drivers/managed_motion.py#L259) | finally cố hoàn nguyên, log khi lỗi và reset ownership |
| V2-S07 | E1 | BLONG_DEV @ 290c1b0 · [_solve_from_seed](../../web_dashboard/backend/drivers/box_grip_ik.py#L473) | Damped least squares, clamp và seed; không chứng minh lực/clearance |
| V2-S08 | E1 | BLONG_DEV @ 290c1b0 · [script_runner.stop](../../web_dashboard/backend/drivers/script_runner.py#L1020) | Ack trả trước thread kết thúc khi còn blocking |
| V2-S09 | E1 | BLONG_DEV @ 290c1b0 · [usePoseClip](../../web_dashboard/frontend/src/features/pose/hooks/usePoseClip.js) · [Schema](../../web_dashboard/frontend/src/features/pose/constants/poseRecordingFormat.js) | Record/replay hiển thị và timer browser, không có đường command trong hook |
| V2-S10 | E1 | BLONG_DEV @ 290c1b0 · [ConnectionManager.connect](../../web_dashboard/backend/xiaozhi/connection_manager.py#L677) · [Dispatcher](../../web_dashboard/backend/xiaozhi/mcp/dispatcher.py) | State/locks/queue theo profile, MCP kiểm session và allowlist |
| V2-X01 | E3/E5 | BLONG_DEV @ 290c1b0 chứa artifact 23/10, runtime pin UNKNOWN · [RX-04](../16_testing_validation/EXPERIMENT_REGISTER.md) | 92 frame hợp lệ tĩnh, compute và skew. Không có reference độc lập |
| V2-X02 | E4/E6 | BLONG_DEV @ 290c1b0 chứa báo cáo 21–23/10 · [RX-05–07](../16_testing_validation/EXPERIMENT_REGISTER.md) | Recovery, pre-grasp pilot và hồi cứu tách theo provenance |
| V2-U01 | E7/E8 | [Unitree SDK2](https://github.com/unitreerobotics/unitree_sdk2), [FoundationPose](https://arxiv.org/abs/2312.08344), [YOLOE](https://arxiv.org/abs/2503.07465), [Nav2](https://docs.nav2.org/configuration/packages/configuring-mppic.html) | API/cơ sở lý thuyết upstream. Pin upstream triển khai chưa xác minh |
| V2-I01 | E9 | [Technical debt](../engineering_decisions/TECHNICAL_DEBT_REGISTER.md) | Hậu quả suy từ nhánh code cần fixture, không tự thành observed failure |
| V2-P01 | E10 | [Evaluation protocols](../16_testing_validation/EVALUATION_PROTOCOLS.md) | Thiết kế đánh giá, chưa chạy thử |

Locator chỉ revision snapshot có mã theo dõi. Checkout phụ có HEAD và dirty state riêng ở [repository map](REPOSITORY_MAP.md). Tài liệu V2 là working tree local chưa commit, không gán nội dung tài liệu mới vào revision source. Không dùng revision snapshot làm bằng chứng checkpoint/firmware đang cài.
