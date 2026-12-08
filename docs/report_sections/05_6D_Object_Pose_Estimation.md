# Ước lượng pose 6D thùng

> Cập nhật 2026-12-08 · RPT-05 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Thao tác hai tay cần orientation và translation của vật thể, vượt ngoài thông tin bbox 2D. Nghiên cứu dùng RGB-D và CAD để nhận biết pose theo hệ camera.

## Cơ sở phương pháp và kiến trúc

Mask thùng, K, ảnh RGB và depth vào registration. Tracking refine các pose sau và sử dụng quality signals để kiểm điều kiện hợp lệ. Biến đổi đồng nhất ánh xạ điểm từ mesh sang optical frame. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E02 ghi 92/92 frame nguồn valid trong 34,485 s, với độ phân tán X/Y/Z 7,01/1,17/1,95 mm và compute median 363,348 ms.

## Thảo luận và giới hạn

Các frame từ một cảnh tĩnh có tương quan. Để ước lượng accuracy cần ground truth độc lập, pose đa góc, kiểm đối xứng thùng và tuyệt đối hóa hệ quy chiếu.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../05_perception/FOUNDATIONPOSE_6D.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The estimator returns a camera-relative rigid transform of the carton and accompanies it with a tracking state. Static repeatability is supported by one measured capture.

## Từ segmentation tới trạng thái pose

Detector cung cấp mask đối tượng. Registration dùng RGB, depth, K, CAD, scorer/refiner và mô hình hình học. Tracking tối ưu pose kế tiếp dựa trên prior. Reacquisition dùng mask mới khi geometry/visibility và trạng thái đủ. Supervisor phát ma trận đồng nhất camera_T_object và validity kèm diagnostic. Consumer camera–body phải lưu nguồn extrinsic và dấu thời gian.

## Kết luận chương và điều kiện trích dẫn

Đo 92/92 frame hợp lệ và compute p95 450,604 ms giúp mô tả một capture tĩnh. Cần reference độc lập, mesh origin cố định, hash checkpoint và scene che khuất để phát biểu accuracy và availability tổng quát.

[Phương pháp và điểm nguồn](../05_perception/FOUNDATIONPOSE_6D.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
