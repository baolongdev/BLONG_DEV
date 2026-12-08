# Livox Mid-360 và lọc point cloud

> Cập nhật 2026-12-08 · MAP-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E06 tình huống mang tải

**English technical abstract.** The cloud filter transforms Livox observations into a normalized frame and removes bounded self-returns using the configured footprint.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Mid-360 tạo dữ liệu hình học phục vụ quan sát và costmap. Driver nhà sản xuất là nguồn dữ liệu. C++ filter và driver dashboard là phần tích hợp.

## 2. Cơ sở lý thuyết

PointCloud2 lưu mảng trường điểm và hệ tọa độ. Lọc tự phản xạ theo polygon xoá điểm thuộc footprint nội bộ đã quy ước. Padding ảnh hưởng cả điểm vỏ robot lẫn biên vật cản gần.

## 3. Kiến trúc và luồng dữ liệu

`/utlidar/cloud_livox_mid360` → `g1_cloud_filter` → `/g1/safety/livox_points` → costmap. Dashboard có đường đọc cloud DDS riêng để visualize.

## 4. Hiện thực trong mã nguồn

Cloud filter lấy transform, đọc polygon footprint động và tính điều kiện giữ điểm theo cấu hình hình học. Khi dữ liệu/TF không đủ, kênh health hỗ trợ guard. `livox_ros2.py` đăng ký DDS và dựng binary payload cho viewer.

## 5. Giao diện và hợp đồng dữ liệu

| ROS | Kiểu | QoS |
| --- | --- | --- |
| `/utlidar/cloud_livox_mid360` | PointCloud2 | SensorDataQoS (subscriber filter) |
| `/g1/safety/livox_points` | PointCloud2 | SensorDataQoS |
| `/local_costmap/footprint` | Polygon | Đầu vào footprint động |
| `/g1/safety/status` | SafetyStatus | Health do nhóm định nghĩa |

## 6. Cấu hình

Đọc `raw_cloud_topic`, `normalized_cloud_topic`, `footprint_topic` và profile geometry trong safety.yaml. Những giá trị này mô tả cấu hình checkout. Quan sát thực nghiệm cần ghi trạng thái tải và TF.

## 7. Cài đặt và thực thi

Xác nhận dịch vụ nguồn LiDAR bằng hồ sơ vendor, rồi đọc status và cloud stamp. Kiểm tra hình học với dữ liệu lưu. Mọi thay đổi padding/footprint cần thử có giám sát.

## 8. Luồng vận hành

Nhận stamp/point fields → transform → lọc vùng tự thân → publish → costmap update. So sánh cloud đầu vào/sau lọc và costmap khi robot đứng yên trước đánh giá carrying.

## 9. Kiểm thử và kiểm chứng

E06 mô tả các probe có giám sát và thay đổi hình học. Gốc thuật toán firmware LiDAR và hiệu năng dynamic occlusion SOURCE CODE NOT FOUND trong snapshot.

## 10. Xử lý sự cố

| Triệu chứng | Có thể do | Đọc an toàn |
| --- | --- | --- |
| Thùng hiện là obstacle | Self-return ngoài polygon hoặc frame lệch | Xem cloud stamp, profile payload và costmap |
| Không thấy obstacle bên cạnh thùng | Che khuất vật lý hoặc lọc quá rộng | Tách raw cloud và cloud đã lọc |

## 11. Hạn chế và phát triển

Giữ obstacle detection khi mang tải. Xác nhận polygon chỉ loại phản xạ tự thân trong vùng đã kiểm tra, đo vùng mù khi che camera/LiDAR, đưa vật cản thật sát biên và dùng profile bảo toàn clearance.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Tầng xử lý point cloud của nhóm chuẩn hóa dữ liệu từ Mid-360 và áp dụng giới hạn theo hình học robot. Thử nghiệm dưới tải cần định lượng cả điểm tự phản xạ và vùng mù để duy trì khả năng phát hiện vật cản thật.

## Hợp đồng cloud qua self-mask

`CloudFilterNode::on_cloud` kiểm frame đầu vào và clock offset. `filter_cloud` kiểm endian, point step, field XYZ, bounds dữ liệu và TF. Mỗi điểm hữu hạn ngoài sensor near range được đổi sang body frame. Polygon và padding được đọc dưới khóa. Điểm ngoài vùng self-return được giữ cùng các field ngoài XYZ, rồi ghi lại XYZ đã transform, thiết lập output thành cloud một hàng. AABB/overlay trên dashboard đi theo consumer riêng.

**Dấu thời gian quan trọng.** Cloud filter ghi lại header stamp ở thời điểm node xử lý sau khi kiểm nguồn. Header đã chuẩn hóa vì vậy không dùng làm source acquisition time khi đo latency. Ghi raw stamp và thời điểm xử lý riêng trong thử nghiệm so sánh. [on_cloud và filter_cloud](../../unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp#L159).

Dynamic footprint nhận Polygon, kiểm hình dạng rồi cập nhật. Một input bị từ chối giữ polygon đang dùng và ghi warning. Chi phí scan tuyến tính theo số điểm với thêm chi phí containment theo số cạnh. Thêm padding có thể giảm self-return nhưng che điểm vật cản thật sát robot. Đánh giá song song false positive của thùng và false negative của vật cản kế bên, giữ scene đối chứng và tải đã xác nhận. Không so hai cấu hình chỉ bằng số điểm đầu ra khi không lưu cùng frame nguồn.

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp`](../../unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp)
- [`unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml)
- [`web_dashboard/backend/drivers/livox_ros2.py`](../../web_dashboard/backend/drivers/livox_ros2.py)
- [`unitreeg1_ws/log/close_table_approach/README.md`](../../unitreeg1_ws/log/close_table_approach/README.md)

Dashboard còn có `semantic_segmentation._segment_labels` cho point-cloud overlay. Đây là nhánh geometry/normal/label theo point cloud. Detector thùng YOLOE dùng ảnh màu và mask, nên hai kết quả không cùng model, class contract hoặc evidence. [Semantic overlay driver](../../web_dashboard/backend/drivers/semantic_segmentation.py#L128).
