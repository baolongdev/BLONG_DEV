# Kiến trúc phần cứng và phần mềm

> Cập nhật 2026-12-08 · RPT-03 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Hệ thống cần đồng bộ sensor, middleware và giao diện operator khi tài nguyên trên robot có giới hạn. Các lớp tích hợp được chia để bảo trì theo nguồn thiết bị.

## Cơ sở phương pháp và kiến trúc

G1 EDU cấp feedback qua DDS. Jetson chạy ROS 2/Nav2 và điều phối RGB-D, worker pose 6D, backend FastAPI và gateway. Next.js/React hiển thị trạng thái và URDF. SDK/vendor thực thi gait RPC và thiết bị ngoại vi qua driver. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E01 quan sát Jetson Orin NX và ba service active. E03 có các stream LowState và odometry. Điều này xác nhận một phần cấu hình host và đường dữ liệu lịch sử.

## Thảo luận và giới hạn

Phiên bản firmware, profile GPU/container, active service overrides, cơ cấu dừng và mạng máy đích vẫn cần người phụ trách xác nhận.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../01_system_architecture/SYSTEM_ARCHITECTURE.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The architecture separates vendor firmware from ROS 2 integration, perception, operator workflows and the conversation backend. Readiness is checked per data and command path.

## Thiết kế và phân bổ trách nhiệm

Jetson kết nối sensor USB và DDS robot, dùng ROS 2 chuẩn hóa thuật ngữ action/topic/TF. FoundationPose xử lý camera, supervisor công bố health và ma trận pose. Dashboard theo dõi nguồn dữ liệu, còn kịch bản chỉ dispatch driver khi thỏa quyền. Voice server là dependency ngoài snapshot, MCP handler thực thi trong backend.

## Kết luận chương và điều kiện trích dẫn

Kiến trúc triển khai cần ghi revision ROS overlay, profile, path map, hash weight và firmware. Trạng thái process active E01 cho phép mô tả deployment hiện diện. Nó không xác nhận data readiness hay command motion.

[Phương pháp và điểm nguồn](../01_system_architecture/END_TO_END_WORKFLOWS.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
