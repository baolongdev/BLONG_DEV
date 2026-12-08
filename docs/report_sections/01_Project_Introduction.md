# Giới thiệu dự án

> Cập nhật 2026-12-08 · RPT-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Dự án ACLAB/HCMUT và HEINEKEN Vietnam khảo sát khả năng tích hợp robot hình người G1 trong bài toán nhận biết và thao tác với thùng carton, kết hợp quan sát điều hành và hội thoại. Mục tiêu bàn giao là tạo nền tảng nghiên cứu có thể truy xuất và tái triển khai.

## Cơ sở phương pháp và kiến trúc

Thiết kế phân tách giao tiếp với firmware, nhận thức, điều hướng, thao tác và HMI. Mỗi tầng có vòng đời, giới hạn quyền và bằng chứng riêng. Jetson hợp nhất dữ liệu LiDAR/RGB-D, ROS 2, DDS và server dashboard. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E01 xác nhận nền tảng phần mềm đang hiện diện. E02 và E03 cung cấp capture cảm nhận và feedback lịch sử. Các kết quả cho thấy có cơ sở để kiểm từng module.

## Thảo luận và giới hạn

Đây là nguyên mẫu nghiên cứu. Điều kiện nghiệm thu sản xuất, hiệu quả vận hành tại nhà máy và độ an toàn dưới tải cần thử nghiệm theo hồ sơ được duyệt.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../00_project_overview/PROJECT_SCOPE.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The project investigates integration of robot perception, navigation and manipulation with supervised operation and voice interaction. Its evidence supports selected components under documented conditions.

## Phạm vi và biên chuyển giao

Đối tượng nghiên cứu là quá trình đưa một robot hình người đến tư thế phù hợp để thao tác với thùng, đồng thời giữ khả năng quan sát rõ ở mỗi tầng. Bài toán yêu cầu frame thống nhất, phân quyền motion, điều khiển hai tay và vật thể trong vùng cảm biến có thể bị che. Việc thiết kế thành các module cho phép thay cách định vị hoặc thoại mà vẫn kiểm hợp đồng đi xuống actuator.

## Kết luận chương và điều kiện trích dẫn

Khi trích báo cáo, giới thiệu Unitree G1 như research demonstrator. Nêu phép đo đã có theo RX, điều kiện tải và profile. Các kịch bản ngành chỉ mô tả use case nghiên cứu khi chưa có hồ sơ nghiệm thu.

[Phương pháp và điểm nguồn](../00_project_overview/PROJECT_SCOPE.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
