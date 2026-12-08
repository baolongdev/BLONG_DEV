# Giám sát và điều khiển qua web

> Cập nhật 2026-12-08 · RPT-10 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Giao diện tập trung giảm chi phí chuyển đổi giữa trạng thái robot, map, thao tác và kịch bản. Mục tiêu là thông tin và quyền tác nghiệp nhất quán theo phiên.

## Cơ sở phương pháp và kiến trúc

Dashboard dùng Next.js/React và URDF renderer để hiển thị pose. FastAPI định tuyến REST/media, tách dữ liệu transient và cấu hình. Các cửa nhận lệnh theo operator auth, CSRF và quyền riêng của driver. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E07 chỉ ra các test cho security/driver và E08 có browser gateway lịch sử. E03 cung cấp dữ liệu tham chiếu độc lập cho telemetry.

## Thảo luận và giới hạn

Cần gắn build fingerprint và đo nhiều stream/người đọc song song, kể cả mất kết nối và refresh auth.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The web stack offers coordinated observation, authorization and command dispatch. Browser recording is treated as visualization rather than robot trajectory data.

## Thiết kế authority trong HMI

Nguồn DDS và ROS đi qua cache chuẩn hóa sang frontend. Backend kiểm quyền REST/WS và chặn các driver yêu cầu operator ownership khi không có phiên hợp lệ. State lưu bền khác state telemetry. Browser preview/recording dùng mốc thời gian local và có normalization, phù hợp xem lại mô hình.

## Kết luận chương và điều kiện trích dẫn

Đánh giá HMI nên phân tầng stale, disconnected, unauthorized và physical fault. Định lượng tải đồng thời bằng volume media, drop, queue và sample age, chưa có số đo đa client phù hợp để báo cáo.

[Phương pháp và điểm nguồn](../11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
