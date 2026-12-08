# Reprojection RGB-D, format ảnh và preprocessing

> Cập nhật 2026-12-08 · PER-01/PREP · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E02

**English technical abstract.** The C++ service explicitly deprojects depth, transforms samples to the color camera and writes a nearest-surface millimetre image.

Với pixel depth hợp lệ, capture node đọc `depth_scale_`, chuyển raw sang mét rồi gọi `rs2_deproject_pixel_to_point`. Tiếp theo `rs2_transform_point_to_point` áp extrinsic thiết bị và `rs2_project_point_to_pixel` chiếu vào màu. Loại z âm, NaN, độ sâu vượt uint16 và pixel ngoài ảnh. Code lấp lân cận 2×2 và giữ bề mặt gần nhất tại pixel cạnh tranh.

| Field | Header/frame | Format |
| --- | --- | --- |
| RGB raw | optical frame, stamp cặp | bgr8 |
| RGB compressed | header cặp | JPEG |
| Aligned depth | lưới màu | 16UC1, z theo mm, 0 khi thiếu số đo |
| CameraInfo | cùng optical frame | Intrinsics lưới màu |

`DdsRgbdSource` ghép mẫu và chọn K. Khi tái phân tích, xác định nhánh fallback/override K, modality ảnh và skew. E02 tách timestamp cặp khỏi latency callback. [Capture node](../../unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp) · [Estimator](FOUNDATIONPOSE_6D.md).
