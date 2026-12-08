# Hướng phát triển

> Cập nhật 2026-12-08 · RPT-16 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Mục tiêu tiếp theo là chuyển từ tích hợp sơ bộ sang kết quả đo có thể tái lập, ưu tiên ít biến chưa kiểm chứng nhất cho từng phép thử.

## Cơ sở phương pháp và kiến trúc

Hoàn thiện manifest, đo extrinsic/tool frame bằng holdout, instrument decision-cycle và xây protocol cho cảnh tĩnh/che khuất, grasp/lift/place và nguồn điện. Mỗi thử nghiệm cần có điều kiện dừng được phê duyệt. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E02–E06 cung cấp baseline cho thu mẫu và gap list. Có thể dùng capture và log cũ để xây metric offline trước.

## Thảo luận và giới hạn

Chỉ cập nhật mức VERIFIED sau khi thu evidence độc lập tương ứng. Mục tiêu triển khai sản xuất nằm ngoài phạm vi bằng chứng hiện tại.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../18_limitations_future_work/TECHNICAL_LIMITATIONS.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The roadmap prioritizes source traceability, independent geometry validation and staged evaluation before closed-loop autonomous manipulation.

## Lộ trình theo mức rủi ro

Giai đoạn đầu pin môi trường/model và gắn ID cho pose nguồn, goal, solver và feedback. Giai đoạn tiếp theo đo extrinsic và endpoint theo setup holdout. Thử visual servoing ở chế độ quan sát/dry-run với giới hạn freshness và workspace. Chỉ tăng độ tự động khi bảo toàn veto, biết điều kiện dừng và có phương pháp đo độc lập.

## Kết luận chương và điều kiện trích dẫn

Tiêu chí tiến triển là giảm bất định theo phép đo đã định nghĩa, tối ưu tỷ lệ và thời gian theo nhiệm vụ. Những thay đổi kiến trúc là đề xuất chờ đánh giá.

[Phương pháp và điểm nguồn](../engineering_decisions/TECHNICAL_DEBT_REGISTER.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
