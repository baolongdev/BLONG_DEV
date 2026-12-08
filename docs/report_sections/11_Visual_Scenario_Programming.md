# Lập trình kịch bản trực quan

> Cập nhật 2026-12-08 · RPT-11 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Kịch bản trực quan mô tả các tác vụ mở rộng và nhánh quyết định mà không sửa từng driver. Mục tiêu là thực thi lặp lại và truy vết failure theo block.

## Cơ sở phương pháp và kiến trúc

Đồ thị XYFlow được serialize thành definition. Backend validate cạnh và điều kiện arm, thực thi từng action, theo dõi result, hỗ trợ dừng và xử lý error từ hệ con. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E07 có unit/contract test của runner và các thiết bị. Đây là cơ sở đánh giá logic và khả năng cancel theo từng driver.

## Thảo luận và giới hạn

Chưa có trace đo latency và kết quả toàn bộ chuỗi tác vụ. Thử nghiệm tích hợp nên lưu graph revision, timing và hậu quả vật lý từng bước.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../12_scenario_engine/VISUAL_SCENARIO_EXECUTION.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

A validated visual graph coordinates device and navigation operations through a single-run backend executor. Cancellation and physical completion have different evidence requirements.

## Từ graph đến từng tác động

Graph encode node type, args và edges/handles. Validator kiểm hợp đồng trước khi cấp thread. Runner đặt limit bước, giữ trạng thái active cùng error code và dispatch driver theo từng block. Hủy dùng stop event và đợi thread, có trường hợp ack về nhưng runner vẫn stopping. Các tác động vật lý đã được driver nhận cần xác nhận riêng.

## Kết luận chương và điều kiện trích dẫn

Thiết kế phép thử lưu graph revision, trace từng block, thời gian chuyển trạng thái, failure branch và hậu quả trước/sau stop. Chỉ báo reproducibility khi chạy lại cùng assets, readiness và operator conditions.

[Phương pháp và điểm nguồn](../12_scenario_engine/VISUAL_SCENARIO_EXECUTION.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
