# Kết quả rà soát tài liệu bàn giao

> Cập nhật 2026-12-08 · DOC-AUDIT · Revision `290c1b0fc1d32f7da332255745079185e215e235` · ĐÃ RÀ SOÁT TĨNH

| Hạng mục | Phạm vi kiểm tra và kết quả |
| --- | --- |
| Coverage | 112 tệp Markdown, 31 mục inventory, 17 chương báo cáo và 15 hướng dẫn vận hành. Mỗi mục inventory dẫn đến tài liệu kỹ thuật tương ứng |
| Đường dẫn | Kiểm qua 700 liên kết tương đối, heading anchor, Markdown fence và metadata. Các nguồn từ repo gốc và checkout phụ được truy xuất theo đường tương đối |
| Tên symbol/interface | Đối chiếu có trọng điểm với ROS launch/code/YAML, backend routes, schema DDS, frontend IK, runner và từng handler MCP. Không gọi endpoint |
| Config | Đối chiếu phân biệt CLI default, supervisor flags, YAML, argv thực tế tại chỗ và giá trị đo. Không truy cập secret env/DB |
| Mermaid | Kiểm cấu trúc, cú pháp giới hạn và alias của 17 khối Mermaid, bao phủ 16 chủ đề kiến trúc. Chưa render bằng GitHub hoặc Mermaid CLI |
| Bằng chứng | Rà điều kiện mẫu E02–E06/E09/E10, đối chiếu từng số liệu quan trọng với báo cáo gốc và giữ rõ mức hồi cứu operator |
| Bí mật | Rà dạng token, key, địa chỉ IP, đường dẫn cá nhân và cấu hình dễ nhận dạng trong tài liệu mới. Không kết luận về độ an toàn của mã hoặc artifact cũ |
| Working tree | `git diff` và `git diff --cached` của root trống với tệp theo dõi trước đó. Nhóm mới nằm dưới `docs/`. Branch/HEAD các repo con giữ như snapshot và số thay đổi có sẵn được đối chiếu |
| Runtime | Chỉ liệt kê process/service, đọc cgroup/argv đã lọc, version và metadata host. Không khởi chạy/restart, thay cấu hình, cài dependency, phát lệnh robot hay thử phần cứng |
| Xuất bản | Không commit, push hoặc thay quyền repo. Tài liệu mới đang ở workspace local |

## Hạng mục chưa xác minh

- ROS graph, QoS negotiated và lifecycle đang hoạt động. Renderer Mermaid trên GitHub. Kết quả suite unit/integration chưa chạy trong audit.
- Firmware, SHA model/asset đã deploy, pin/thermal theo duty cycle, frame tool và calibration đa góc.
- Điều khiển mang tải và thả, mức an toàn cơ khí, kết quả voice phiên hiện tại và cấu hình server.
- Giấy phép, consent/phạm vi phát hành của asset ngoài Git và dữ liệu đối tác.

[Progress và câu hỏi bàn giao](DOCUMENTATION_PROGRESS.md) · [Chỉ mục](DOCUMENTATION_INDEX.md) · [Trạng thái hệ thống](SYSTEM_STATUS.md).

## Rà soát V2 và so sánh trước/sau

| Khu vực | Trước V2 | Sau V2 | Khoảng trống còn lại |
| --- | --- | --- | --- |
| Source traceability | Entry point và evidence ID ở cấp mô-đun | Source locator có symbol/source ranges, phân biệt type và revision evidence | Tài sản ngoài Git và revision capture cần pin |
| Perception | Tóm tắt RGB-D, detection và tracking | Chi tiết cặp ROS/legacy, reprojection, detector flags, registration, IPC, DDS JSON và metrics | Ground truth độc lập, dataset đa scene và hash checkpoint |
| Nav/motion | Mô tả pipeline khái quát | Dòng callback TF/cloud, ownership, behavior tree, profile rollback, timeout nhiều lớp | Runtime graph, stop latency, clearance khi mang tải |
| IK/box | Có công thức tổng quát và workflow | Có seed, active indices, orientation fallback, probe gap, trial contract và bằng chứng failure | Calibration deploy, endpoint/reference và grasp/lift/place thật |
| Application/voice | Overview REST/WS, runner và MCP | Lifecycle, hold/stop, sample clips, session locking, audio queue và retrieval provenance | VR/source bên ngoài, server profile, benchmark mic/loa và đa client |
| Research và báo cáo | 17 chương tóm tắt, bằng chứng phân tán | 17 chương mở rộng có abstract, sổ thí nghiệm/negative case và metric | Trial B0–B4 thô và thống kê độc lập còn thiếu |
| Handover | 15 guide cơ bản | Readiness gates, diagnostic/restore playbooks, ADR và debt | Version/licensing/authority đích và operator review |

### Phạm vi và checks

- Đối chiếu schema FoundationPose worker và DDS, camera stamp, Nav config/TF/costmap, IK defaults và callbacks, runner terminal, clip schema và MCP handler/permissions theo source locator.
- Kiểm tĩnh đạt trên 128 tệp Markdown, 1.208 liên kết tương đối, trong đó 68 liên kết có số dòng nguồn, và 24 khối Mermaid. Kiểm thêm heading anchors, fence, metadata, mẫu secret và đối chiếu 37 mã module giữa inventory và depth matrix. Không xác nhận renderer Mermaid CLI đã cài trong môi trường, nên render chưa được kiểm.
- Kiểm bảo toàn tệp theo dõi của root và so baseline 112 tệp tài liệu qua SHA-256. Giữ toàn bộ tệp baseline, 74 tệp có cập nhật và 16 tệp tài liệu mới, tất cả trong `docs/`.
- Không chạy test, inference, benchmark, startup hoặc thao tác motion. Không commit, push, chỉnh cấu hình hay tác động tới hệ thống đang chạy. Tra nguồn upstream chỉ với URL tài liệu công khai.

### Tệp V2 mới

- [01_system_architecture/END_TO_END_WORKFLOWS.md](01_system_architecture/END_TO_END_WORKFLOWS.md)
- [11_web_dashboard/POSE_RECORDING_AND_TELEOP_SCOPE.md](11_web_dashboard/POSE_RECORDING_AND_TELEOP_SCOPE.md)
- [16_testing_validation/EVALUATION_PROTOCOLS.md](16_testing_validation/EVALUATION_PROTOCOLS.md)
- [16_testing_validation/EXPERIMENT_REGISTER.md](16_testing_validation/EXPERIMENT_REGISTER.md)
- [16_testing_validation/FAILURE_CASE_DATABASE.md](16_testing_validation/FAILURE_CASE_DATABASE.md)
- [19_operation_handover/DIAGNOSTIC_PLAYBOOKS.md](19_operation_handover/DIAGNOSTIC_PLAYBOOKS.md)
- [19_operation_handover/REPRODUCIBILITY_MANIFEST.md](19_operation_handover/REPRODUCIBILITY_MANIFEST.md)
- [DEVELOPER_KNOWLEDGE_QUESTIONNAIRE.md](DEVELOPER_KNOWLEDGE_QUESTIONNAIRE.md)
- [DOCUMENTATION_DEPTH_MATRIX.md](DOCUMENTATION_DEPTH_MATRIX.md)
- [DOCUMENTATION_GAP_ANALYSIS.md](DOCUMENTATION_GAP_ANALYSIS.md)
- [FUNCTION_INDEX.md](FUNCTION_INDEX.md)
- [TECHNOLOGY_INDEX.md](TECHNOLOGY_INDEX.md)
- [assets/diagrams/ENGINEERING_SEQUENCES.md](assets/diagrams/ENGINEERING_SEQUENCES.md)
- [engineering_decisions/ARCHITECTURE_DECISIONS.md](engineering_decisions/ARCHITECTURE_DECISIONS.md)
- [engineering_decisions/README.md](engineering_decisions/README.md)
- [engineering_decisions/TECHNICAL_DEBT_REGISTER.md](engineering_decisions/TECHNICAL_DEBT_REGISTER.md)

### Tệp baseline có nội dung cập nhật

- [01_system_architecture/README.md](01_system_architecture/README.md)
- [02_hardware_platform/G1_EDU_AND_ROBOT_MODEL.md](02_hardware_platform/G1_EDU_AND_ROBOT_MODEL.md)
- [02_hardware_platform/JETSON_AND_SENSOR_INTEGRATION.md](02_hardware_platform/JETSON_AND_SENSOR_INTEGRATION.md)
- [03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md](03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md)
- [04_communication_middleware/ROBOT_TELEMETRY.md](04_communication_middleware/ROBOT_TELEMETRY.md)
- [04_communication_middleware/SDK2_DDS_ROS2.md](04_communication_middleware/SDK2_DDS_ROS2.md)
- [05_perception/FOUNDATIONPOSE_6D.md](05_perception/FOUNDATIONPOSE_6D.md)
- [05_perception/MARKERS_AND_CAMERA_TOOLS.md](05_perception/MARKERS_AND_CAMERA_TOOLS.md)
- [05_perception/REALSENSE_RGBD.md](05_perception/REALSENSE_RGBD.md)
- [05_perception/YOLOE_AND_SEGMENTATION.md](05_perception/YOLOE_AND_SEGMENTATION.md)
- [06_mapping_localization/LIVOX_POINT_CLOUD.md](06_mapping_localization/LIVOX_POINT_CLOUD.md)
- [06_mapping_localization/MAP_ASSETS_AND_DASHBOARD_GRIDS.md](06_mapping_localization/MAP_ASSETS_AND_DASHBOARD_GRIDS.md)
- [06_mapping_localization/SLAM_LOCALIZATION_TF.md](06_mapping_localization/SLAM_LOCALIZATION_TF.md)
- [07_navigation/COSTMAP_AND_CARRY_FOOTPRINT.md](07_navigation/COSTMAP_AND_CARRY_FOOTPRINT.md)
- [07_navigation/NAV2_PLANNER_CONTROLLER.md](07_navigation/NAV2_PLANNER_CONTROLLER.md)
- [08_motion_control/LOCOMOTION_AND_JOINT_CONTROL.md](08_motion_control/LOCOMOTION_AND_JOINT_CONTROL.md)
- [09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md](09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md)
- [09_manipulation/INSPIRE_AND_VACUUM.md](09_manipulation/INSPIRE_AND_VACUUM.md)
- [10_box_handling/BOX_ALIGNMENT.md](10_box_handling/BOX_ALIGNMENT.md)
- [10_box_handling/BOX_HANDLING_WORKFLOW.md](10_box_handling/BOX_HANDLING_WORKFLOW.md)
- [11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md](11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md)
- [11_web_dashboard/README.md](11_web_dashboard/README.md)
- [12_scenario_engine/VISUAL_SCENARIO_EXECUTION.md](12_scenario_engine/VISUAL_SCENARIO_EXECUTION.md)
- [13_xiaozhi_ai/AUDIO_TRANSPORT.md](13_xiaozhi_ai/AUDIO_TRANSPORT.md)
- [13_xiaozhi_ai/HEINEKEN_KNOWLEDGE_BASE.md](13_xiaozhi_ai/HEINEKEN_KNOWLEDGE_BASE.md)
- [13_xiaozhi_ai/MCP_INTEGRATION.md](13_xiaozhi_ai/MCP_INTEGRATION.md)
- [13_xiaozhi_ai/VOICE_INTERACTION_PIPELINE.md](13_xiaozhi_ai/VOICE_INTERACTION_PIPELINE.md)
- [13_xiaozhi_ai/XIAOZHI_ARCHITECTURE.md](13_xiaozhi_ai/XIAOZHI_ARCHITECTURE.md)
- [14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md](14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md)
- [15_safety_reliability/SAFETY_ARCHITECTURE.md](15_safety_reliability/SAFETY_ARCHITECTURE.md)
- [16_testing_validation/README.md](16_testing_validation/README.md)
- [18_limitations_future_work/TECHNICAL_LIMITATIONS.md](18_limitations_future_work/TECHNICAL_LIMITATIONS.md)
- [19_operation_handover/BACKUP_AND_RESTORE.md](19_operation_handover/BACKUP_AND_RESTORE.md)
- [19_operation_handover/CALIBRATION_CHECKLIST.md](19_operation_handover/CALIBRATION_CHECKLIST.md)
- [19_operation_handover/DEMO_PROCEDURE.md](19_operation_handover/DEMO_PROCEDURE.md)
- [19_operation_handover/DEPLOYMENT_GUIDE.md](19_operation_handover/DEPLOYMENT_GUIDE.md)
- [19_operation_handover/DEVELOPER_GUIDE.md](19_operation_handover/DEVELOPER_GUIDE.md)
- [19_operation_handover/EXTERNAL_DEPENDENCIES.md](19_operation_handover/EXTERNAL_DEPENDENCIES.md)
- [19_operation_handover/HANDOVER_CHECKLIST.md](19_operation_handover/HANDOVER_CHECKLIST.md)
- [19_operation_handover/KNOWN_ISSUES.md](19_operation_handover/KNOWN_ISSUES.md)
- [19_operation_handover/MAINTENANCE_CHECKLIST.md](19_operation_handover/MAINTENANCE_CHECKLIST.md)
- [19_operation_handover/MODEL_AND_DATA_ASSETS.md](19_operation_handover/MODEL_AND_DATA_ASSETS.md)
- [19_operation_handover/OPERATOR_MANUAL.md](19_operation_handover/OPERATOR_MANUAL.md)
- [19_operation_handover/PRE_OPERATION_SAFETY_CHECKLIST.md](19_operation_handover/PRE_OPERATION_SAFETY_CHECKLIST.md)
- [19_operation_handover/QUICK_START.md](19_operation_handover/QUICK_START.md)
- [19_operation_handover/README.md](19_operation_handover/README.md)
- [19_operation_handover/SYSTEM_SHUTDOWN.md](19_operation_handover/SYSTEM_SHUTDOWN.md)
- [19_operation_handover/SYSTEM_STARTUP.md](19_operation_handover/SYSTEM_STARTUP.md)
- [CHANGELOG.md](CHANGELOG.md)
- [DOCUMENTATION_AUDIT.md](DOCUMENTATION_AUDIT.md)
- [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)
- [DOCUMENTATION_PROGRESS.md](DOCUMENTATION_PROGRESS.md)
- [README.md](README.md)
- [assets/diagrams/README.md](assets/diagrams/README.md)
- [inventory/EVIDENCE_INDEX.md](inventory/EVIDENCE_INDEX.md)
- [inventory/MODULE_INVENTORY.md](inventory/MODULE_INVENTORY.md)
- [inventory/REPOSITORY_MAP.md](inventory/REPOSITORY_MAP.md)
- [report_sections/01_Project_Introduction.md](report_sections/01_Project_Introduction.md)
- [report_sections/02_Research_Objectives.md](report_sections/02_Research_Objectives.md)
- [report_sections/03_Hardware_and_Software_Architecture.md](report_sections/03_Hardware_and_Software_Architecture.md)
- [report_sections/04_Robot_Perception_System.md](report_sections/04_Robot_Perception_System.md)
- [report_sections/05_6D_Object_Pose_Estimation.md](report_sections/05_6D_Object_Pose_Estimation.md)
- [report_sections/06_Mapping_and_Localization.md](report_sections/06_Mapping_and_Localization.md)
- [report_sections/07_Autonomous_Navigation.md](report_sections/07_Autonomous_Navigation.md)
- [report_sections/08_Bimanual_Inverse_Kinematics.md](report_sections/08_Bimanual_Inverse_Kinematics.md)
- [report_sections/09_Robotic_Box_Handling.md](report_sections/09_Robotic_Box_Handling.md)
- [report_sections/10_Web_Monitoring_and_Control.md](report_sections/10_Web_Monitoring_and_Control.md)
- [report_sections/11_Visual_Scenario_Programming.md](report_sections/11_Visual_Scenario_Programming.md)
- [report_sections/12_Xiaozhi_AI_Interaction.md](report_sections/12_Xiaozhi_AI_Interaction.md)
- [report_sections/13_System_Integration.md](report_sections/13_System_Integration.md)
- [report_sections/14_Experimental_Results.md](report_sections/14_Experimental_Results.md)
- [report_sections/15_Technical_Limitations.md](report_sections/15_Technical_Limitations.md)
- [report_sections/16_Future_Development.md](report_sections/16_Future_Development.md)
- [report_sections/17_Conclusion.md](report_sections/17_Conclusion.md)
