# Động học nghịch hai tay

> Cập nhật 2026-12-08 · RPT-08 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Hai tay phải cùng tiếp cận hai mặt bên của thùng theo hình học và tư thế hiện tại của robot. Mục tiêu là cung cấp nghiệm joint trong giới hạn với residual có thể kiểm.

## Cơ sở phương pháp và kiến trúc

Ứng dụng dùng FK cho chuỗi khớp và solver damped least squares dùng Jacobian sai phân. Mục tiêu được biến đổi từ camera sang robot, rồi giải riêng hai tay và đánh giá lỗi vị trí/hướng. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E03 có preflight và một số thử nghiệm IK, gồm kiểm vị trí tay. Kết quả được đọc theo entry point, profile và mốc đo của trial.

## Thảo luận và giới hạn

Sai số camera, tool frame, độ rơ hoặc trạng thái tải có thể khiến pose thật lệch. Chưa chứng minh trajectory không va chạm hoặc thao tác grasp/lift.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

Per-arm damped least squares generates bounded joint targets from carton-relative geometry. Physical palm error requires independent measurement.

## Giải số và kiểm nghiệm

Với FK tay từ góc q, tạo sai số vị trí và hướng, ước lượng Jacobian bằng sai phân. Damping điều tiết bước giữa vùng gần singularity, sau đó giới hạn bước và clamp từng q. Hai tay có target từ hai vùng của cùng một mesh và pose. Đây là hai bài toán có chung đầu vào hình học, còn tương tác thân/va chạm và vật giữ phụ thuộc điều kiện cơ khí.

## Kết luận chương và điều kiện trích dẫn

Trial 40 mm/40° báo gap 12/8 mm theo operator, thiếu mốc thước 3D. Ghi tách threshold solver, residual và error vật lý. Không chuyển gap thành endpoint error hoặc claim grasp.

[Phương pháp và điểm nguồn](../09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
