# Hệ thống cảm nhận robot

> Cập nhật 2026-12-08 · RPT-04 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Perception cần đồng bộ ảnh màu, depth và thông số chiếu để ước lượng vị trí vật. LiDAR hỗ trợ mô tả môi trường cho dẫn đường.

## Cơ sở phương pháp và kiến trúc

D435i được chia sẻ qua publisher aligned RGB-D. Depth được đưa về lưới ảnh màu và phát CameraInfo. YOLOE hoặc model fine-tuned tạo mask thùng. LiDAR được chuẩn hóa và lọc theo footprint để đưa vào costmap. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E02 có 85 cặp raw và 84 cặp compressed ở cửa sổ đo khoảng 8 s, cùng header stamp. Skew callback có dấu và độ lớn khác giữa các mode.

## Thảo luận và giới hạn

Skew callback là đại lượng vận chuyển/điều phối. Cần đo dưới che khuất, motion blur và các chế độ băng thông khác trước diễn giải tác vụ.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../05_perception/REALSENSE_RGBD.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

RGB-D alignment creates a color-grid depth image and preserves a pairing timestamp. Source timing and arrival timing are evaluated separately.

## Từ sensor tới cặp ảnh

Node RealSense dùng intrinsics depth, extrinsic depth-to-color và intrinsics color. Từng pixel raw được unproject sang điểm 3D, đổi frame và projected lại vào ảnh màu. Hai điểm chiếu cùng ô ưu tiên bề mặt gần nhất. CameraInfo, encoding, step và source timestamp là phần hợp đồng. Tại consumer schema ROS, ID lấy từ stamp nano giây để ghép exact; legacy có logic tolerance riêng.

## Kết luận chương và điều kiện trích dẫn

Khác biệt callback arrival giữa ảnh nén và raw có thể xảy ra ngay khi cặp source stamp bằng nhau. Đo cả hai đại lượng để tránh quy chung thành cảm biến lệch pha.

[Phương pháp và điểm nguồn](../05_perception/RGBD_REPROJECTION_AND_PREPROCESSING.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
