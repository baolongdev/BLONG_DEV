# Chỉ mục tài liệu kỹ thuật

> Cập nhật 2026-12-08 · DOC-INDEX · Revision `290c1b0fc1d32f7da332255745079185e215e235` · CHỈ MỤC

| Phần | Nội dung |
| --- | --- |
| [Tổng quan dự án](00_project_overview/README.md) | Bối cảnh, độc giả và biên chức năng. |
| [Kiến trúc hệ thống](01_system_architecture/README.md) | Các miền phần mềm, phần cứng và sơ đồ tích hợp. |
| [Nền tảng phần cứng](02_hardware_platform/README.md) | G1 EDU, model 29 khớp, Orin NX và cảm biến. |
| [Môi trường và triển khai](03_environment_deployment/README.md) | Workspace, package catalog, startup profile và phụ thuộc. |
| [Middleware và telemetry](04_communication_middleware/README.md) | DDS, ROS 2 và contract phản hồi thiết bị. |
| [Cảm nhận và định vị vật thể](05_perception/README.md) | Căn RGB-D, segmentation, FoundationPose và công cụ camera/marker. |
| [Mapping, localization và LiDAR](06_mapping_localization/README.md) | Cloud, SLAM vendor, bản đồ và biến đổi TF. |
| [Dẫn đường](07_navigation/README.md) | Nav2, behavior tree, planner/controller, costmap và carry footprint. |
| [Điều khiển chuyển động](08_motion_control/README.md) | Gait RPC, lệnh khớp và nội suy pose. |
| [Thao tác hai tay](09_manipulation/README.md) | IK, preview/apply, Inspire và tay hút. |
| [Xử lý thùng carton](10_box_handling/README.md) | Alignment và workflow bán tự động, các cổng xác nhận vật lý. |
| [Dashboard](11_web_dashboard/README.md) | Web UI, REST/WS, mô hình robot và dữ liệu operator. |
| [Kịch bản trực quan](12_scenario_engine/README.md) | Editor, graph validation, driver dispatch và trạng thái lỗi. |
| [Xiaozhi và tương tác](13_xiaozhi_ai/README.md) | Profile, mic/loa, Opus, voice pipeline, MCP và tri thức. |
| [Hiệu chuẩn](14_calibration/README.md) | Camera/TF, tool frame, holdout và sai số cơ khí. |
| [An toàn và tin cậy](15_safety_reliability/README.md) | Phân quyền, mux, guard, robot interface và giới hạn bằng chứng. |
| [Kiểm thử và xác minh](16_testing_validation/README.md) | Thiết kế phép đo, liên kết capture và tiêu chí cập nhật kết quả. |
| [Chẩn đoán](17_troubleshooting/README.md) | Triệu chứng theo domain, dữ liệu cần đọc và cách khoanh vùng. |
| [Hạn chế và phát triển](18_limitations_future_work/README.md) | Câu hỏi chưa rõ và kế hoạch thu bằng chứng. |
| [Vận hành và bàn giao](19_operation_handover/README.md) | Hướng dẫn theo vai trò, startup, safety, demo và tài sản. |
| [Chương đưa vào báo cáo](report_sections/README.md) | Các chương đọc độc lập, dẫn về phương pháp và evidence. |
| [Inventory](inventory/README.md) | Danh mục module, repository, môi trường, dependency, cấu hình và bằng chứng. |
| [Sơ đồ Mermaid](assets/diagrams/README.md) | 16 chủ đề kiến trúc, luồng tích hợp và trạng thái. |

[Dữ liệu gốc](../README.md) · [Trạng thái](SYSTEM_STATUS.md) · [Glossary](GLOSSARY.md) · [Audit](DOCUMENTATION_AUDIT.md).

## Lối truy cập V2

- [Technology index](TECHNOLOGY_INDEX.md) và [Function index](FUNCTION_INDEX.md)
- [Gap analysis](DOCUMENTATION_GAP_ANALYSIS.md) và [depth matrix](DOCUMENTATION_DEPTH_MATRIX.md)
- [Engineering decisions và technical debt](engineering_decisions/README.md)
- [Câu hỏi developer](DEVELOPER_KNOWLEDGE_QUESTIONNAIRE.md)
- [Workflow A–H](01_system_architecture/END_TO_END_WORKFLOWS.md), [sơ đồ kỹ thuật](assets/diagrams/ENGINEERING_SEQUENCES.md) và [evidence](inventory/EVIDENCE_INDEX.md)
- [Manifest tái lập](19_operation_handover/REPRODUCIBILITY_MANIFEST.md) và [playbooks](19_operation_handover/DIAGNOSTIC_PLAYBOOKS.md)
