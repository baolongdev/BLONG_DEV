# Tạo bản đồ và định vị

> Cập nhật 2026-12-08 · RPT-06 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Điều hướng theo pose bản đồ đòi hỏi phối hợp odometry cục bộ và tham chiếu toàn cục. Mount LiDAR, độ trễ và frame là nguồn sai lệch quan trọng.

## Cơ sở phương pháp và kiến trúc

Adapter kết hợp odometry local, SLAM mapping và relocation để xuất odometry và TF phục vụ Nav2. Dashboard giữ goal, plan, costmap và trạng thái robot theo map frame. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E09 có sự kiện phục hồi cụ thể. Các dữ liệu này hỗ trợ khoanh vùng theo source/TF và thời điểm hồi phục.

## Thảo luận và giới hạn

Thuật toán SLAM trong firmware chưa có mã nguồn trong snapshot. Drift, transform đầu theo góc và accuracy so với mốc survey cần đánh giá có giám sát.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../06_mapping_localization/SLAM_LOCALIZATION_TF.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

Odometry and SLAM pose are combined into a map-to-odom correction with timestamp pairing and persistence-based jump validation.

## Authority của localization

Odometry local mang tính liên tục, còn SLAM vendor đưa pose tương đối bản đồ. Adapter chọn mẫu local gần stamp SLAM, kiểm clock và áp LiDAR mount. Một jump correction cần candidate nhất quán theo thời gian trước ghi baseline mới. Từ map đến goal, kiểm cùng origin, resolution và frame.

## Kết luận chương và điều kiện trích dẫn

E09 ghi tình huống SLAM odom trở lại nhưng Nav lifecycle còn unconfigured. Việc phục hồi localization không thể dùng thay bằng chứng có thể chạy goal. Sai lệch mount theo góc đầu cần dữ liệu khảo sát đa pose.

[Phương pháp và điểm nguồn](../06_mapping_localization/SLAM_LOCALIZATION_TF.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
