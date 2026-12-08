# RealSense D435i, intrinsics và RGB-depth alignment

> Cập nhật 2026-12-08 · PER-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED E02 trong capture 23/10

**English technical abstract.** The shared RGB-D publisher aligns depth to color and exposes image pairs and calibration metadata with explicit time and QoS contracts.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Một publisher giữ vai trò sở hữu thiết bị và chia sẻ RGB, depth đã căn màu và camera intrinsics. Dashboard và estimator đọc chung nguồn.

## 2. Cơ sở lý thuyết

Với ma trận intrinsics K, điểm ảnh (u,v) và depth z cho P=((u−cx)z/fx,(v−cy)z/fy,z). Căn ảnh depth vào lưới màu dùng calibration giữa hai sensor. Extrinsic từ robot tới camera là phép biến đổi khác.

## 3. Kiến trúc và luồng dữ liệu

D435i → librealsense2 → align to color → ROS JPEG/raw RGB, aligned depth, CameraInfo → dashboard và FoundationPose. Mẫu dùng optical frame của camera.

## 4. Hiện thực trong mã nguồn

`RealsenseRgbdService` cấu hình stream, chạy capture loop, warm-up và publish theo demand. Status ra độc lập với consumer. Phân biệt header stamp trùng và thời điểm callback tới khác nhau.

## 5. Giao diện và hợp đồng dữ liệu

| ROS topic | Kiểu | QoS code |
| --- | --- | --- |
| `/camera/aligned/color/compressed` | CompressedImage | Reliable KeepLast(1), volatile |
| `/camera/aligned/color/image_raw` | Image | Như RGB compressed |
| `/camera/aligned/depth/image_raw` | Image | Như RGB compressed |
| `/camera/aligned/camera_info` | CameraInfo | Reliable KeepLast(1), transient local |
| `/camera/aligned/status` | DiagnosticArray | Reliable KeepLast(1), transient local |

## 6. Cấu hình

| Parameter | Default | Đơn vị | Tác động |
| --- | --- | --- | --- |
| width, height | 640 × 480 | pixel | Kích thước lưới native chung |
| fps | 15 | Hz | Requested camera profile |
| jpeg_quality | 88 | scale JPEG | Băng thông và chất lượng |
| warmup_frames | 30 | frame | Bỏ mẫu đầu khi thay đổi |

## 7. Cài đặt và thực thi

Tham chiếu systemd/wrapper và CMake trong package. Authorize owner camera, cài librealsense2 trước build. Dùng scope không chuyển động và người phụ trách xác nhận điều kiện USB trước mở live.

## 8. Luồng vận hành

Chờ thiết bị, warm-up, phát status, ghép stream theo stamp. Khi mất cặp, ghi ID và skew, phân biệt camera reconnect với subscriber lag trước khi đánh giá pose.

## 9. Kiểm thử và kiểm chứng

E02 quan sát 85 cặp raw trong 8 s và 84 cặp compressed. Skew callback depth−RGB median 71,405 ms với raw, −3,042 ms với compressed. Mẫu có cùng stamp.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Khắc phục |
| --- | --- | --- |
| Không thấy bundle frame | Profile USB, demand, QoS CameraInfo | Hãy xác nhận owner duy nhất |
| Depth méo hoặc sai scale | Encoding, K, depth unit | Kiểm tra trước back-project |

## 11. Hạn chế và phát triển

Profile 15 Hz là cấu hình. Tần suất thu lịch sử khoảng 10,55 Hz trong ví dụ ngắn. Cần đo các mode chiếu sáng, che khuất và CPU/I/O đồng thời.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Dữ liệu RGB-D được chuẩn hóa về lưới ảnh màu và lưu dấu thời gian dùng chung. Trong capture khảo sát, cặp RGB/depth giữ cùng stamp dù độ lệch thời điểm callback khác theo mode truyền ảnh.

## Walkthrough V2 của capture và đồng bộ

| Lớp | Code và dữ liệu xuất | Điểm cần giữ khi thay máy |
| --- | --- | --- |
| Vòng đời | Constructor khai unit parameters, tạo publisher và khởi động worker. `capture_loop` tách nhận diện USB, mở camera, warm-up và publish theo demand | Thiết bị phải do đúng một publisher sở hữu. Tách process active khỏi frame activity |
| `start_camera` | Chọn profile, đọc intrinsics hai sensor, camera extrinsics và `depth_scale_`. Khi mở lại, trạng thái dựa trên pipeline mới | Ghi đúng resolution/profile vì K và bước chiếu thay đổi theo chúng |
| `publish_frames` | YUYV → OpenCV BGR → raw/JPEG theo demand. Depth được deproject qua intrinsics depth, biến đổi sang màu, chiếu và chọn nearest surface. Stamp gán cho cả cặp | Raw BGR8 dùng H×W×3 byte hữu dụng, depth millimetre H×W×2 trước padding. Tôn trọng message step |
| `publish_camera_info` | CameraInfo với hệ optical và thông số color stream. QoS transient local cho subscriber đến sau | Đối chiếu K và dimensions ở consumer, không dùng K khác profile |
| Health | Probe định kỳ/camera locking, demand và lỗi profile/USB được phản ánh trong status | Log trạng thái và cửa sổ timestamp trước kết luận stale |

[Capture loop](../../unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp#L127) · [Publisher](../../unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp#L362).

Với cấu hình 640×480, raw BGR8 một frame khoảng 0,879 MiB và depth 16-bit khoảng 0,586 MiB. Nếu cả hai đạt 15 Hz thì phần ảnh payload khoảng 22 MiB/s trước overhead và thêm dữ liệu khác. Đây là ước tính trên shape và requested rate, không phải đo băng thông. JPEG giảm tải truyền nhưng thêm encode/decode và kích thước thực phụ thuộc cảnh. E02 có skew callback khác dấu giữa nhánh raw và compressed, trong khi source stamp hai vế bằng nhau.

| Knob | Node default | Quan sát | Phạm vi thay đổi |
| --- | --- | --- | --- |
| width/height/fps | 640/480/15 | argv E01 trùng | Kiểm K/profile và cảnh đánh giá sau đổi |
| jpeg_quality | 88 | NOT VERIFIED | Tác động băng thông, màu và decode |
| warmup_frames | 30 | NOT VERIFIED | Thời gian readiness |
| hold_camera_open | true | NOT VERIFIED | Khác với việc publish liên tục |
| stream_without_subscribers | false | NOT VERIFIED | Kiểm demand/USB trước suy mất camera |

Mẫu acceptance cần kiểm hình học biên, stamp ghép chính xác, nhiễu sâu ở mặt phẳng, error khi USB reconnect và cửa sổ từ source tới subscriber. Quay lại [reprojection](RGBD_REPROJECTION_AND_PREPROCESSING.md) để phân biệt depth scale của sensor với field millimetre đã publish.

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp`](../../unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp)
- [`unitreeg1_ws/src/realsense_rgbd_service/scripts/run_realsense_rgbd_service.sh`](../../unitreeg1_ws/src/realsense_rgbd_service/scripts/run_realsense_rgbd_service.sh)
- [`unitreeg1_ws/docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md`](../../unitreeg1_ws/docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md)
- [`unitreeg1_ws/scripts/test_rgbd_dds_sync.py`](../../unitreeg1_ws/scripts/test_rgbd_dds_sync.py)
