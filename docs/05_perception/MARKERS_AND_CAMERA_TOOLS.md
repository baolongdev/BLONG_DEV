# AprilTag, image marker và công cụ camera IP

> Cập nhật 2026-12-08 · PER-04 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E04 cho reference calibration

**English technical abstract.** Marker and camera utilities support independent observation, registration experiments and reference capture outside the main Nav2 and pose loop.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Ba công cụ hỗ trợ chuẩn bị và quan sát: AprilTag, marker ảnh trên trình duyệt, và viewer camera IP riêng cho stream/capture/bounding box.

## 2. Cơ sở lý thuyết

AprilTag mã hóa ID trên mẫu vuông. Với chiều dài tag và intrinsics, các góc chiếu cho phép giải pose. Marker ảnh dựa trên matching đặc trưng ORB, nên thay đổi góc, scale và texture ảnh ảnh hưởng kết quả.

## 3. Kiến trúc và luồng dữ liệu

Ảnh camera → detector → ID/corners/pose hoặc overlay. AprilTag có thể tham gia đo extrinsic độc lập. Image Marker và camera IP giữ repository riêng.

## 4. Hiện thực trong mã nguồn

`apriltag/detector.py` và `pose.py` xử lý phát hiện và pose. `image-marker/scripts/realsense-server.py` là nguồn phụ cho viewer. Camera IP có backend/Next UI và helper MJPEG AprilTag.

## 5. Giao diện và hợp đồng dữ liệu

| I/O | Đầu ra |
| --- | --- |
| Ảnh, intrinsics, kích thước tag | ID, corners, pose ước lượng |
| Ảnh marker tham chiếu và frame | Kết quả matching/overlay |
| Nguồn camera được cấp quyền | Luồng xem và dữ liệu đánh dấu |

## 6. Cấu hình

Giữ kích thước cạnh tag theo mẫu in đo lại. Kích thước, camera calibration, loại tag, ít nhất một ảnh chuẩn và URL camera lấy từ người phụ trách.

## 7. Cài đặt và thực thi

Xem README từng repo và dùng ảnh/video mẫu offline. Live camera có owner riêng. Bảo vệ cấu hình camera và tránh thu ảnh bên ngoài phạm vi phép.

## 8. Luồng vận hành

Chọn ảnh → xác nhận tag/corner → kiểm tra target không khuất → lặp theo vị trí đo → lưu metadata calibration tối thiểu.

## 9. Kiểm thử và kiểm chứng

E04 có holdout của đo camera–body dựa trên quy trình tag. Trạng thái vận hành live của viewer và độ chính xác ORB chưa xác minh.

## 10. Xử lý sự cố

| Triệu chứng | Chẩn đoán | Hướng xử lý |
| --- | --- | --- |
| Pose tag lệch theo khoảng cách | K hoặc chiều dài tag sai | Đo lại kích thước và profile ảnh |
| Matching thất bại | Texture, góc và blur | Xem ảnh mẫu được cấp quyền |

## 11. Hạn chế và phát triển

Phải quản lý bản in, calibration, nguồn dữ liệu và quyền dùng ảnh. Không dùng viewer độc lập làm đầu vào Nav2 nếu chưa định nghĩa hợp đồng mới.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Các công cụ marker và viewer hỗ trợ xác minh hình học và capture ở mức nghiên cứu. Kết quả calibration dùng metadata riêng và được giữ độc lập với estimate của FoundationPose.

## Tách camera tiện ích, marker tham chiếu và pose 6D

`AprilTagDetector.detect` trả đối tượng `Detection` chứa ID/corners và thông tin pose khi có calibration. `pose.tag_object_points` định nghĩa các mốc hình học từ cạnh tag theo m, rồi `estimate_pose` tương ứng mốc 3D với image corners để tính rvec/tvec. `rvec_tvec_to_matrix` đổi nghiệm sang transform. Khi overlay box từ tag, mapping tag→box phải được ghi trong profile. Thay cạnh tag hoặc order corners làm estimate khác ngay cả khi detection ID đúng. Matrix K fallback dựa trên FOV chỉ nên dùng cho theo dõi sơ bộ, không dùng làm reference calibration đã duyệt. [Detector](../../apriltag/apriltag/detector.py#L148) · [Pose](../../apriltag/apriltag/pose.py#L37).

Trong đánh giá CAL, geometric reference dùng tag và mốc survey cùng camera, nên một phần camera intrinsics/depth uncertainty có thể dùng chung với pipeline ước lượng pose. Cần phân biệt same-camera disagreement với absolute error so reference độc lập. Giữ bản in tag, cạnh vật lý, frame origin và reprojection residual trong metadata. Công cụ IP camera và ORB chạy đường riêng cho quan sát/tìm ảnh marker; không xác nhận việc thay provider của FoundationPose. Khi camera USB đang được service sở hữu, chọn replay hoặc stream có sẵn thay vì mở camera bằng tool thứ hai.

## 13. Tham chiếu và truy xuất

- [`apriltag/apriltag/detector.py`](../../apriltag/apriltag/detector.py)
- [`apriltag/apriltag/pose.py`](../../apriltag/apriltag/pose.py)
- [`apriltag/README.md`](../../apriltag/README.md)
- [`image-marker/README.md`](../../image-marker/README.md)
- [`image-marker/scripts/realsense-server.py`](../../image-marker/scripts/realsense-server.py)
- [`ip-camera-viewer/README.md`](../../ip-camera-viewer/README.md)
- [`g1_paper_experiments/tools/CAMERA_BODY_CALIBRATION.md`](../../g1_paper_experiments/tools/CAMERA_BODY_CALIBRATION.md)
