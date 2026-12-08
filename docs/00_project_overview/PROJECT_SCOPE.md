# Phạm vi dự án và biên bàn giao

> Cập nhật 2026-12-08 · SYS-00 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · trạng thái theo module

**English technical abstract.** This repository documents a G1 research demonstrator integrating supervised navigation, box perception and manipulation, web operation and voice interaction.

Dự án nghiên cứu ACLAB/HCMUT và HEINEKEN Vietnam dùng Unitree G1 EDU để nghiên cứu quan sát, di chuyển và tương tác với thùng carton, cùng trình diễn hội thoại. Hồ sơ bàn giao phục vụ ba nhóm người đọc: giảng viên lấy kết quả và giới hạn. Kỹ sư tiếp quản cần entry point và tài sản. Operator cần trạng thái, điều kiện dừng và hồ sơ demo.

Mã nhóm chịu trách nhiệm cho ROS integration, safety/mux, dashboard, calibration tools, tracker supervisor và MCP. SDK, firmware SLAM, cảm biến, Nav2, FoundationPose, YOLOE và Xiaozhi là nguồn công nghệ/thiết bị tích hợp. Trạng thái từng phần và bằng chứng ở [SYSTEM_STATUS](../SYSTEM_STATUS.md). Chương báo cáo ở [report_sections](../report_sections/README.md). Dùng [phạm vi kiểm chứng](../inventory/EVIDENCE_INDEX.md) trước khi đưa số liệu vào hồ sơ gửi đối tác.
