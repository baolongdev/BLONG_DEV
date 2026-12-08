# Trạng thái hiện thực và kiểm chứng

> Cập nhật 2026-12-08 · SYS-STATUS · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED theo điều kiện ghi trong bảng

Trạng thái hiện thực và phạm vi kiểm chứng được đánh giá riêng. **VERIFIED** chỉ cho phép quan sát/kết quả được nêu. **IMPLEMENTED** có source. **PARTIALLY IMPLEMENTED** mới có một phần hợp đồng. **EXPERIMENTAL** có đường thử phụ thuộc điều kiện. **PLANNED** là đề xuất. **BLOCKED** cần xử lý trở ngại trước khi kết luận. **UNKNOWN** cần thông tin. [Evidence matrix](inventory/EVIDENCE_INDEX.md) định nghĩa E01–E11.

| Module / chức năng | Source | Implementation status | Validation evidence | Hạn chế và bước tiếp |
| --- | --- | --- | --- | --- |
| MAP-02 / mapping, save/load, localization | [SLAM/TF](06_mapping_localization/SLAM_LOCALIZATION_TF.md) | IMPLEMENTED | E09 recovery lịch sử | Xác nhận firmware SLAM, map provenance và drift |
| NAV-01 / map-based navigation | [Nav2](07_navigation/NAV2_PLANNER_CONTROLLER.md) | IMPLEMENTED | E06 một số lượt giám sát, E07 test code | Tái lập theo map/tải/TF và profile hiện hành |
| MID-02 / feedback | [Telemetry](04_communication_middleware/ROBOT_TELEMETRY.md) | VERIFIED cho cửa sổ E03 | E03 có lowstate/odom và motor rows | Đo đồng bộ command/feedback dưới tải |
| PER-01/PER-03 / RGB-D và pose 6D | [RealSense](05_perception/REALSENSE_RGBD.md), [FoundationPose](05_perception/FOUNDATIONPOSE_6D.md) | VERIFIED cho capture tĩnh | E02 92/92 frame được ghi là valid | Tách repeatability khỏi accuracy |
| PER-02 / YOLOE hoặc fine-tuned detector | [Segmentation](05_perception/YOLOE_AND_SEGMENTATION.md) | EXPERIMENTAL | E02 pipeline, chưa pin weights | Vượt qua nghiệm thu model/điều kiện ảnh |
| BOX-01 / chỉnh stance | [Alignment](10_box_handling/BOX_ALIGNMENT.md) | EXPERIMENTAL | E05 dry-run, E06 probe | Tách Nav flow và ROS actions khi đo |
| MAN-01 / bimanual IK | [IK](09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md) | EXPERIMENTAL | E03 preflight/retest có giới hạn | Đo palm, collision clearance và workspace |
| MAN-02 / Inspire và hút | [Hands](09_manipulation/INSPIRE_AND_VACUUM.md) | IMPLEMENTED | E07 test code. E03 cửa sổ vắng Dex3 | Xác minh giữ thùng, wiring và feedback |
| BOX-02 / gắp, nâng, đặt, release | [Workflow](10_box_handling/BOX_HANDLING_WORKFLOW.md) | PARTIALLY IMPLEMENTED | E03 chưa có grasp/lift task-level | Thiết kế tiêu chí contact/hold/placement |
| NAV-02 / carrying và obstacle handling | [Costmap](07_navigation/COSTMAP_AND_CARRY_FOOTPRINT.md) | EXPERIMENTAL | E06 probe giám sát | Đo tải thật/vật cản thật sát biên, vùng mù |
| WEB-01 / dashboard | [Dashboard](11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md) | IMPLEMENTED | E07 fixtures, E08 browser lịch sử | Xác nhận build và origin deploy |
| SCN-01 / runner | [Scenario](12_scenario_engine/VISUAL_SCENARIO_EXECUTION.md) | IMPLEMENTED | E07 test | Ghi trace từng block trong phiên tích hợp |
| AI-01/02/03 / Xiaozhi và mic/loa | [Xiaozhi](13_xiaozhi_ai/README.md) | IMPLEMENTED | E08 browser lịch sử, E07 test. Physical live NOT VERIFIED | Xác nhận mode thực, upstream, noise/latency |
| AI-04 / MCP telemetry | [MCP](13_xiaozhi_ai/MCP_INTEGRATION.md) | IMPLEMENTED | E08 lịch sử, chín handler được review | Kiểm profile live và provenance |
| CAL-01 / extrinsic validated | [Calibration](14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md) | BLOCKED bởi holdout và reference hạn chế | E04 diagnostic | Đo đa pose độc lập và duyệt trước deploy |
| HW-01/HW-02 / thermal và pin | [Hạn chế](18_limitations_future_work/TECHNICAL_LIMITATIONS.md) | UNKNOWN về duty cycle | E03 feedback lịch sử | Thiết kế bench test và xác nhận giới hạn vendor |
