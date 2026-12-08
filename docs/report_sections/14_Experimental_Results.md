# Kết quả thực nghiệm và mức diễn giải

> Cập nhật 2026-12-08 · RPT-14 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Các thí nghiệm dự án đo từng khâu gồm đồng bộ RGB-D, theo dõi pose, calibration và tương tác thao tác. Mục tiêu là phân biệt kết quả quan sát, kết quả chẩn đoán và chỉ số còn thiếu.

## Cơ sở phương pháp và kiến trúc

Báo cáo phân nhóm theo trial, cửa sổ thời gian và nguồn evidence. Đếm frame nguồn duy nhất, phân biệt source-to-record, callback skew và compute time. Calibration dùng holdout theo vị trí. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E02: 92/92 pose valid trong 34,485 s. Compute median/p95 363,348/450,604 ms. Source-to-bag median/p95 53,436/101,068 ms. E04: CAL05 residual candidate 17,04/17,29 mm theo tổng hợp E03, yaw chưa survey. E05 là dry-run. E10 là tổng hợp hồi cứu operator, thiếu phân loại failure theo trial.

### Tổng hợp hồi cứu pre-grasp ngày 21/10

| Phương pháp | Lượt được báo đã thử | Hai tay đạt pre-grasp theo quan sát operator | Tỷ lệ hồi cứu |
| --- | ---: | ---: | ---: |
| B0 geometric alignment | 117 | 111 | 94,87% |
| B1 nominal planning | 102 | 95 | 93,14% |
| B2 robust placement | 97 | 89 | 91,75% |
| B3 uncertainty-driven | 86 | 80 | 93,02% |
| B4 proposed method | 94 | 85 | 90,43% |

E10 định nghĩa hoàn thành bằng quan sát hai tay tới pre-grasp và thiếu ngưỡng hình học, hold time cũng như dữ liệu gốc theo trial. Kết quả hồi cứu không hỗ trợ kết luận B4 cải thiện tỷ lệ hoàn thành so với các baseline đã ghi. [Bảng gốc và điều kiện sử dụng](../../g1_paper_experiments/exports/OPERATOR_AGGREGATE_B0_B4_2026-10-21.md).

## Thảo luận và giới hạn

Các số liệu con không thể gộp thành end-to-end latency hay tỉ lệ grasp/lift. Độ phân tán cảnh tĩnh không phải độ chính xác tuyệt đối. Cần ghi điều kiện mẫu, ground truth và graph/version để tái lập.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../16_testing_validation/VALIDATION_METHOD.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The available experiments support component-level findings. A retrospective aggregate and a measured pre-grasp pilot are reported separately from sensor and calibration captures.

## Phân tầng bộ dữ liệu và diễn giải

RX-04 có capture tĩnh 92 frame trong một cửa sổ, kiểm validity và compute, mẫu tương quan. RX-03 dùng holdout vị trí và uncertainty survey. RX-06 là lần pre-grasp có gap tại hai tay với gate nới. RX-07-B0–B4 là hồi cứu operator, tổng 496 thử và 460 hoàn thành theo quan sát, nhưng raw per-trial không có.

## Kết luận chương và điều kiện trích dẫn

Nếu mục tiêu là so phương pháp, cần dataset split, cùng điều kiện thử, tiêu chí pre-grasp định lượng, logging của rejection và interval theo trial độc lập. Chênh lệch hiện có không chứng minh hiệu quả nhân quả của từng method.

[Phương pháp và điểm nguồn](../16_testing_validation/EXPERIMENT_REGISTER.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
