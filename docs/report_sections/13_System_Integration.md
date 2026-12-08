# Tích hợp hệ thống và ranh giới điều khiển

> Cập nhật 2026-12-08 · RPT-13 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Khi một platform có nhiều publisher, worker và consumer, lỗi tích hợp thường xuất hiện ở frame, timestamp, QoS hoặc quyền. Mục tiêu triển khai là có readiness độc lập cho mỗi tầng.

## Cơ sở phương pháp và kiến trúc

Unit template xác định ordering. Runtime owner nhận cloud và camera rồi phát dữ liệu qua DDS/ROS. Dashboard giữ đường command có auth và ownership. Voice dùng profile server riêng. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E01 xác nhận process/service hiện diện. E02/E03 xác nhận một phần payload hoặc feedback. E07 cho thấy các kiểm contract ở biên module.

## Thảo luận và giới hạn

Deployment cần manifest pins, quyền operator, hiệu chuẩn và handoff authorization. Kiểm lại đúng installed unit vì ordering và hoạt động dữ liệu phụ thuộc profile.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

Source and deployment evidence distinguish process existence, data readiness, control rights and observed task outcomes.

## Kiểm mỗi lớp tích hợp

Để chuyển hệ thống sang máy mới, profile cần reproducible ở mức package, venv/model, launch path, calibrations và scene assets. Startup order từ unit chỉ xác nhận dependency graph khai báo. App readiness cần theo dõi stamp, QoS/frame và các thiết bị downstream. Chỉ tham gia motion khi ownership, health và môi trường phần cứng được chốt.

## Kết luận chương và điều kiện trích dẫn

Kết quả tài liệu cho phép kỹ sư truy owner và failure gate theo 8 workflow. Kiểm staging và xây manifest current trước nghiệm thu trên cấu hình mới.

[Phương pháp và điểm nguồn](../19_operation_handover/REPRODUCIBILITY_MANIFEST.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
