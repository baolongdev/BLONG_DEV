# Mục tiêu nghiên cứu

> Cập nhật 2026-12-08 · RPT-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Bài toán yêu cầu chuyển từ mục tiêu trong bản đồ tới tư thế phù hợp để thao tác với thùng. Mục tiêu là đánh giá tính khả thi của tích hợp perception–navigation–manipulation và cho phép người vận hành giám sát từng quyết định.

## Cơ sở phương pháp và kiến trúc

Tách chỉ số thành sensing, localization, alignment, IK và task-level. Hệ đo dùng reference độc lập, cửa sổ timestamp và phép so khớp frame. Bộ công cụ thêm dashboard/kịch bản và thoại để điều phối demo. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E02 đo timing/dispersion perception. E03 và E05 bổ sung preflight IK, robot state và dry-run, tạo điều kiện định nghĩa phép thử tiếp theo.

## Thảo luận và giới hạn

Tỉ lệ thành công cần trial độc lập và tiêu chí grasp, lift, carry, place. Báo cáo hồi cứu phải giữ mức bằng chứng khác với log tự động.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../16_testing_validation/VALIDATION_METHOD.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The evaluation separates geometry, state freshness and task outcomes. Independent trials and explicit denominators are required to assess transfer beyond the pilots.

## Biến nghiên cứu và giả thuyết kiểm chứng

Ba giả thuyết có thể đánh giá riêng là mask/depth hỗ trợ pose ổn định, visual correction giảm sai số stance và target tạo từ pose ràng buộc đủ vùng với hai tay. Biến đầu vào gồm map, camera mount, box size, scene occlusion, pose ban đầu và tải. Biến đầu ra gồm geo residual, stance error, endpoint physical accuracy và từng outcome grasp/lift/place. Nguồn ảnh, mô hình và điều kiện setup phải khóa trước đối sánh.

## Kết luận chương và điều kiện trích dẫn

Chọn số trial theo độ chính xác cần ước lượng sau pilot. Dùng phân tầng setup và báo intervention/exclusion để giảm bias từ việc chỉ chọn lượt thành công.

[Phương pháp và điểm nguồn](../16_testing_validation/EVALUATION_PROTOCOLS.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
