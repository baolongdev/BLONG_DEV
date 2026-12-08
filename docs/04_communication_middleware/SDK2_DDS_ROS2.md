# Unitree SDK2, DDS và ROS 2 Humble

> Cập nhật 2026-12-08 · MID-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E01/E03

**English technical abstract.** The integration shares selected DDS contracts with ROS 2 and keeps vendor locomotion RPC separate from low-level and telemetry paths.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

DDS giữ transport giữa robot, publisher cảm biến, Jetson và backend. ROS 2 Humble bổ sung node graph, service/action và kiểu dữ liệu chuẩn. SDK vendor định nghĩa RPC và schema robot.

## 2. Cơ sở lý thuyết

DDS khám phá participant theo domain, topic, type và QoS. Kiểu CDR và header phải khớp. ROS topic `/x` và tên wire `rt/x` có thể cùng đường transport khi schema phù hợp. Reliability và durability phải tương thích.

## 3. Kiến trúc và luồng dữ liệu

Unitree state → DDS listener dashboard và ROS adapters. Nav2 → mux/guard → `g1_robot_interface` → vendor RPC. DDS RGB-D và FoundationPose trao đổi qua type ROS tương thích, tránh giả định cần bridge vật lý riêng.

## 4. Hiện thực trong mã nguồn

`RpcClient` publish `unitree_api::msg::Request`, nhận `Response` và đối chiếu request. `g1_robot_interface` sở hữu service ROS và kiểm soát điều kiện xuất lệnh. `env.sh` thiết lập overlay và cấu hình Cyclone. Dashboard giữ transport Python trong driver.

## 5. Giao diện và hợp đồng dữ liệu

| Giao diện | Kiểu | Vai trò |
| --- | --- | --- |
| `rt/utlidar/cloud_livox_mid360` | Cloud wire compatible ROS PointCloud2 theo nguồn tích hợp | Dashboard nhận điểm LiDAR |
| `/cmd_vel_safe` | `geometry_msgs/msg/Twist` | Guard → robot interface |
| Unitree request/response | `unitree_api::msg::Request/Response` | Ghép cặp RPC vendor |
| `/dog_odom` | `nav_msgs/msg/Odometry` | Body TF và local adapter dùng SensorDataQoS |

## 6. Cấu hình

| Parameter | Giá trị code/cấu hình | Phạm vi |
| --- | --- | --- |
| DDS domain FoundationPose | 0 mặc định CLI | Giá trị triển khai chung cần xác nhận |
| Interface | Profile Cyclone + lựa chọn wrapper | Không hard-code định danh máy khác |
| Middleware thực tế của process | CONFIGURATION NOT VERIFIED | Đối chiếu theo unit đã provision |

## 7. Cài đặt và thực thi

Đọc helper `source scripts/env.sh` ở workspace và các schema `unitree_api`, `unitree_hg`. Chuẩn bị interface, overlay và khai báo version theo ma trận. Không chạy graph discovery trong audit.

## 8. Luồng vận hành

Khi mất dữ liệu, kiểm tra publisher, domain/type/QoS, tuổi dữ liệu và transport, rồi kiểm tra nguồn lệnh đang được chọn. RPC trả về phải khớp request và result code trước khi áp dụng logic kế tiếp.

## 9. Kiểm thử và kiểm chứng

E03 có mẫu historical lowstate và odometry. E07 có test contract bridge. Trace network và QoS runtime chưa đo.

## 10. Xử lý sự cố

| Dấu hiệu | Đọc tại chỗ | Khôi phục có kiểm soát |
| --- | --- | --- |
| Tên topic đúng, không nhận dữ liệu | Kiểu, QoS, domain, interface | Chốt cấu hình participant |
| RPC timeout | ID response và nhánh worker/pacer | Kiểm tra trạng thái trước khi phát lại |

## 11. Hạn chế và phát triển

Firmware và source vendor SLAM cần chốt từ người phụ trách. Kiểm chứng cadence, kiểu dữ liệu và độ trễ riêng cho từng sensor và RPC.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Tầng giao tiếp tích hợp schema DDS vendor và giao diện ROS 2. Dữ liệu quan sát và đường lệnh được tổ chức theo các đường riêng, với tầng guard xử lý lệnh Nav2 trước điểm chuyển tiếp RPC. Dữ liệu phản hồi lịch sử chỉ xác nhận các kênh được ghi trong phiên.

## Review V2 của dữ liệu lệnh và biên clock

`RpcClient` công bố request vendor và ghép response theo định danh. Reply có thể đến đúng request nhưng mã operation báo lỗi. Vòng điều khiển C++ kiểm điều kiện trước khi tạo payload và chờ các trạng thái riêng. Vì topic name, DDS type và QoS là ba điều kiện độc lập, một tool đọc raw payload không chứng minh ROS subscriber cùng nhìn được kiểu thuần.

| Biên | Schema | Clock/cấp xác nhận | Rủi ro |
| --- | --- | --- | --- |
| LowState Unitree → dashboard/ROS | Motor/IMU theo message của Unitree | Thời điểm sample và arrival phải giữ riêng | Sai index, dữ liệu stale hoặc trạng thái mất kết nối |
| Adapter → Nav2 | nav_msgs Odometry và TF | Dùng stamp ROS, clock pairing và timeout steady | Cặp stamp đúng tên frame nhưng khác nguồn |
| Guard → robot interface | Twist ở đầu vào đã guard | Adapter không có ack per Twist. Bridge có watchdog | Outgoing zero chưa chứng minh robot dừng vật lý |
| Bridge → vendor | unitree_api Request/Response | Correlation theo RPC request, có timeout | Timeout không chứng minh firmware đã bỏ lệnh |
| Camera/pose ROS-compatible DDS | Image/CameraInfo hoặc String JSON | Source frame stamp khác callback/diagnostic stamp | Ghép nhầm clock hoặc nhầm DDS legacy schema |

Đối chiếu phiên bản transport theo `env.sh`, launch và XML trước khi thay interface. Chỉ chạy graph quan sát khi người phụ trách cho phép dùng participant. Từ capture tĩnh E03 có thể kiểm mất mẫu/stamp và trường motor mà không cần tạo participant mới. Khi review dependency, ghi gói ROS message theo revision checkout và các kiểu vendor tương thích, rồi kiểm riêng RMW profile. [RPC](../../unitreeg1_ws/src/g1_robot_interface/src/rpc.cpp) · [Interface node](../../unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp) · [Safety](../15_safety_reliability/SAFETY_ARCHITECTURE.md).

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/scripts/env.sh`](../../unitreeg1_ws/scripts/env.sh)
- [`unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml`](../../unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml)
- [`unitreeg1_ws/src/g1_robot_interface/src/rpc.cpp`](../../unitreeg1_ws/src/g1_robot_interface/src/rpc.cpp)
- [`unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp`](../../unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp)
- [`web_dashboard/backend/drivers/dds.py`](../../web_dashboard/backend/drivers/dds.py)
- [Nguồn công khai](https://github.com/ros2/ros2_documentation/blob/humble/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst)
