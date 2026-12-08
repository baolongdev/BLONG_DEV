# Tài liệu kỹ thuật và bàn giao Unitree G1

> Cập nhật 2026-12-08 · DOC-HOME · Revision `290c1b0fc1d32f7da332255745079185e215e235` · BẢN TÀI LIỆU 08/12/2026

Bộ tài liệu tiếng Việt mô tả nguyên mẫu nghiên cứu Unitree G1 EDU của ACLAB/HCMUT và HEINEKEN Vietnam. Dùng revision phía trên để đối chiếu source. Bằng chứng nêu theo ngày và điều kiện thử, ngoài các quan sát máy read-only ngày 08/12/2026.

| Người đọc | Bắt đầu |
| --- | --- |
| Kỹ sư tiếp quản | [Kiến trúc](01_system_architecture/README.md) → [module inventory](inventory/MODULE_INVENTORY.md) → [triển khai](19_operation_handover/DEPLOYMENT_GUIDE.md) |
| Operator | [Quick start](19_operation_handover/QUICK_START.md) → [safety checklist](19_operation_handover/PRE_OPERATION_SAFETY_CHECKLIST.md) → [demo](19_operation_handover/DEMO_PROCEDURE.md) |
| Giảng viên/người soạn báo cáo | [Chương báo cáo](report_sections/README.md) → [kết quả E02–E11](inventory/EVIDENCE_INDEX.md) → [giới hạn](18_limitations_future_work/TECHNICAL_LIMITATIONS.md) |
| Người duy trì hệ thống | [Trạng thái](SYSTEM_STATUS.md) → [hướng dẫn bảo trì tài liệu](MAINTENANCE_GUIDE.md) → [audit](DOCUMENTATION_AUDIT.md) |

[Toàn bộ tài liệu](DOCUMENTATION_INDEX.md) · [Changelog](CHANGELOG.md) · [Tiến độ và đầu mối xác nhận](DOCUMENTATION_PROGRESS.md). Tài liệu tổng quan hiện có nằm ở [TOM_TAT_CHUC_NANG_G1.md](../TOM_TAT_CHUC_NANG_G1.md).

## Lối đọc theo mục đích trong V2

| Mục đích | Bắt đầu | Hồ sơ tiếp nối |
| --- | --- | --- |
| Giảng viên và nhóm nghiên cứu | [Chương báo cáo](report_sections/README.md) | [Experiment register](16_testing_validation/EXPERIMENT_REGISTER.md), [metrics](16_testing_validation/EVALUATION_PROTOCOLS.md) và [lỗi](16_testing_validation/FAILURE_CASE_DATABASE.md) |
| Kỹ sư mới | [Luồng A–H](01_system_architecture/END_TO_END_WORKFLOWS.md) | [Technology index](TECHNOLOGY_INDEX.md), [Function index](FUNCTION_INDEX.md), [source locators](inventory/EVIDENCE_INDEX.md) |
| Operator | [Playbooks](19_operation_handover/DIAGNOSTIC_PLAYBOOKS.md) | [Startup](19_operation_handover/SYSTEM_STARTUP.md), [shutdown](19_operation_handover/SYSTEM_SHUTDOWN.md) và [demo](19_operation_handover/DEMO_PROCEDURE.md) |
| Maintainer | [Manifest tái lập](19_operation_handover/REPRODUCIBILITY_MANIFEST.md) | [Configuration](inventory/CONFIGURATION_INDEX.md), [safety](15_safety_reliability/SAFETY_ARCHITECTURE.md), [maintenance](MAINTENANCE_GUIDE.md) |
| Nghiên cứu tiếp theo | [ADR và debt](engineering_decisions/README.md) | [Questionnaire](DEVELOPER_KNOWLEDGE_QUESTIONNAIRE.md) và [depth matrix](DOCUMENTATION_DEPTH_MATRIX.md) |
| Báo cáo/bàn giao HEINEKEN | [Chương kết quả](report_sections/14_Experimental_Results.md) | Dùng nguồn công khai/đã được cấp quyền. Mục dữ liệu thô, internal corpus, external assets và thông tin site cần owner phê duyệt trước gửi. [Checklist](19_operation_handover/HANDOVER_CHECKLIST.md) |
