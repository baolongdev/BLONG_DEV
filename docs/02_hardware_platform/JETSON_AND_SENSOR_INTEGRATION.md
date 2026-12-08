# Jetson Orin NX và cảm biến tích hợp

> Cập nhật 2026-12-08 · HW-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED môi trường · phần cứng ngoại vi cần xác nhận

**English technical abstract.** The observed Jetson hosts ROS 2 and perception services. D435i, LiDAR, audio and auxiliary actuators use distinct interfaces.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Jetson là tầng tích hợp phần mềm, nhận dữ liệu bằng USB hoặc mạng và chạy xử lý perception/ROS. Board được xác nhận qua device tree ngày 08/12.

## 2. Cơ sở lý thuyết

Jetson chia sẻ tài nguyên giữa CPU, GPU và các tiến trình I/O. Pipeline ảnh có thêm chi phí copy, decode và bộ đệm. Bản profile hợp lệ phụ thuộc driver/ABI của CUDA, Python và module native.

## 3. Kiến trúc và luồng dữ liệu

D435i qua librealsense2 → phần mềm RGB-D. Mid-360 đi qua nguồn DDS của robot tới cloud filter và dashboard. Mic/loa đi qua audio driver. Inspire/hút có driver và nguồn giao tiếp riêng.

## 4. Hiện thực trong mã nguồn

Node RealSense link librealsense2 trong CMake. `livox_ros2.py` nhận `rt/utlidar/cloud_livox_mid360`. Audio được tích hợp trong `drivers/audio.py`, với worker RPC riêng.

## 5. Giao diện và hợp đồng dữ liệu

| Dữ liệu | Tầng thu | Kiểm chứng |
| --- | --- | --- |
| RGB-D | USB/librealsense2 và publisher ROS 2 | E01, E02 |
| LiDAR | Robot LAN và Cyclone DDS | Code + E09 |
| Âm thanh | Trình duyệt hoặc audio device SDK G1 | Mode live NOT VERIFIED |
| Pin và nhiệt | LowState/BMS | Feedback lịch sử, duty cycle NOT VERIFIED |

## 6. Cấu hình

| Hạng mục | Quan sát | Nguồn |
| --- | --- | --- |
| RAM | 15 GiB theo hệ điều hành | E01 |
| CUDA/cudnn/TensorRT | 11.4/8.6/8.5 theo thư mục và package | E01 |
| CPU logic | 8 | E01 |

## 7. Cài đặt và thực thi

Pin dependency theo ghi chú Jetson và ma trận môi trường, chuẩn bị riêng venv model. Đối chiếu lại USB, interface DDS và ổ lưu bag trên máy đích. Xem startup map trước khi giao môi trường.

## 8. Luồng vận hành

Kiểm tra phiên bản hệ điều hành và một publisher camera hợp lệ trước khi chẩn đoán worker GPU. Kiểm tra sức khỏe từng đường sensor thay vì dựa vào trạng thái của một service.

## 9. Kiểm thử và kiểm chứng

E01 xác nhận host và service. E02 chứa một capture dữ liệu camera. Vị trí CPU/GPU, công suất và throughput theo tải đồng thời chưa có benchmark trong E03.

## 10. Xử lý sự cố

| Hiện tượng | Khoanh vùng | Hướng xử lý |
| --- | --- | --- |
| Camera có service nhưng không frame | Đọc status và điều kiện subscriber | Xác nhận owner USB và profile |
| Import extension CUDA thất bại | So sánh release, Python, compiler/ABI | Dùng image/venv đã chốt |

## 11. Hạn chế và phát triển

Cần record bảng phiên bản theo từng host, nguồn điện phụ trợ, tình trạng thermal và mapping interface. Kiểm thử có giám sát trước khi ràng buộc tải vận chuyển vào cấu hình Jetson.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Máy Jetson quan sát được cung cấp môi trường ROS 2 và xử lý RGB-D. Driver RealSense chuyển dữ liệu USB thành các stream dùng chung, còn đường LiDAR và audio sử dụng giao tiếp của robot. Việc phân tách giúp kiểm tra riêng từng đường dữ liệu và profile tài nguyên.

## Phân tích tải và điểm đo độc lập

Host gánh perception và ROS, parser/codec/backend và ghi dữ liệu. Tách performance theo cửa sổ pipeline rảnh, thu camera, inference và streaming đồng thời. GPU scoring/refinement upstream có thể làm compute queue dài trong khi camera vẫn đúng stamp. Disk I/O của bag recorder ảnh hưởng số mẫu tiêu thụ nên so capture producer ID, consumer ID, dropped frames và CPU/GPU timeline. Những giả thuyết này cần trace, không có runtime benchmark mới trong audit.

| Lane | Bằng chứng sẵn | Metric kế tiếp |
| --- | --- | --- |
| Capture | Profile 640×480/15 fps trên argv E01, callback skew E02 | Publish/callback cadence và clipping/latency theo `transport` |
| Inference | E02 có compute p50/p95 và unique pose frame count | Load/model startup, GPU memory, CPU usage và stall/drop |
| Render/REST | Web UI/stream có code | Browser FPS, frame age, bandwidth và số clients đồng thời |
| Nguồn | Device host và vài trường BMS theo source | Pin/thermal theo workload đã chốt, tránh extrapolate |

Ghi mốc sensor placement, ROS distro/ABI, firmware, CUDA runtime, wheel build, upstream revision, RTSP/USB bandwidth nếu thuộc scene được phép. Bài đo tài nguyên cần thực hiện trên profile được phê duyệt để không nhiễu thí nghiệm đang vận hành. [Reproducibility manifest](../19_operation_handover/REPRODUCIBILITY_MANIFEST.md).

## 13. Tham chiếu và truy xuất

- [`docs/inventory/ENVIRONMENT_SNAPSHOT.md`](../../docs/inventory/ENVIRONMENT_SNAPSHOT.md)
- [`unitreeg1_ws/src/realsense_rgbd_service/CMakeLists.txt`](../../unitreeg1_ws/src/realsense_rgbd_service/CMakeLists.txt)
- [`web_dashboard/backend/drivers/livox_ros2.py`](../../web_dashboard/backend/drivers/livox_ros2.py)
- [`web_dashboard/backend/drivers/audio.py`](../../web_dashboard/backend/drivers/audio.py)
- [`unitreeg1_ws/docs/foundationpose_jetson_venv_install.md`](../../unitreeg1_ws/docs/foundationpose_jetson_venv_install.md)
