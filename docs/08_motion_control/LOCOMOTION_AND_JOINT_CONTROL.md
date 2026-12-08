# Locomotion, điều khiển khớp và nội suy

> Cập nhật 2026-12-08 · MOT-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E03 feedback

**English technical abstract.** High-level gait RPC and arm joint targets use distinct control paths. Interpolation, ownership and freshness gates govern command application.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Điều khiển dáng đi, cử chỉ và góc khớp là các đường khác nhau. Gait vendor nhận command mức cao. Arm SDK điều khiển các khớp theo target, dùng feedback và giới hạn.

## 2. Cơ sở lý thuyết

Nội suy tạo chuỗi target giữa hai pose để giảm bước góc đột ngột. Động học ánh xạ hình học. Nó không bảo đảm contact, ổn định tải, mô-men hoặc quỹ đạo không va chạm.

## 3. Kiến trúc và luồng dữ liệu

UI/CLI → tầng ownership → SDK tương ứng. Nav2 đã guard → RobotInterface → Sport RPC. Pose hai tay → joint controller → mục tiêu được nội suy và gửi qua arm DDS.

## 4. Hiện thực trong mã nguồn

Robot interface kiểm tra FSM và ownership, phản hồi RPC và tính mới lệnh. Joint controller giữ target, cấu hình limits và vòng cập nhật SDK. Joint API quản lý engage/release, status và lưu/nạp pose.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Input/output |
| --- | --- |
| `/cmd_vel_safe`, Twist | Vận tốc ở đầu vào đã guard, m/s và rad/s |
| `/api/sport/request`, `/api/sport/response` | Unitree Request/Response |
| `rt/arm_sdk`, `rt/lowstate` | LowCmd arm stream và phản hồi q/dq |
| `POST /api/joints/target`, `POST /api/joints/poses/goto` | Target theo schema, trả trạng thái API |
| `GET /api/joints/status` | Tình trạng arm control |

## 6. Cấu hình

| Parameter | Giá trị config | Đơn vị |
| --- | --- | --- |
| command_timeout_s | 0,25 | s tại bridge |
| command_duration_s | 1,0 | s, expiry firmware theo code/config |
| command_rate_hz | 10 | Hz |
| Arm limits | Theo controller/pose và bảng ARM | rad, tùy joint |

## 7. Cài đặt và thực thi

Đọc [quy trình arm](../../arm_ctrl/docs/OPERATIONS.md) và profile maintainer. Dùng mô phỏng hoặc xem trước. Chạy routine pose khi có người giám sát, workspace rõ và quyền chuyển động.

## 8. Luồng vận hành

Đọc trạng thái robot → xác minh quyền và pose nguồn → kiểm tra phạm vi → thực thi theo hợp đồng của tầng tương ứng → xác nhận feedback/timeout và release. Giữ rõ sự khác biệt giữa target, phản hồi và vị trí vật lý.

## 9. Kiểm thử và kiểm chứng

E03 có feedback IMU/motor/odom và trial IK giới hạn. E07 có test velocity contract. Tải tối đa và thermal duty cycle chưa xác nhận.

## 10. Xử lý sự cố

| Hiện tượng | Kiểm tra | Biện pháp |
| --- | --- | --- |
| Tốc độ bị giữ 0 | FSM, ownership, health/lease | Giữ stop trong lúc chẩn đoán |
| Góc offset | Joint mapping, URDF, feedback cơ khí | So trên dữ liệu tĩnh trước |

## 11. Hạn chế và phát triển

Phải đo quỹ đạo, tốc độ và sai số thực theo tải. Thời gian watchdog không thay thế hành vi firmware khi bridge chết hoặc liên kết bị đứt.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Kiến trúc dùng RPC cấp cao cho chuyển động thân và điều khiển mục tiêu khớp riêng cho cánh tay. Điều kiện ownership, freshness và giới hạn góc hỗ trợ phối hợp, trong khi độ chính xác và khả năng chịu tải đòi hỏi đo vật lý.

## Ba tầng timeout và phản hồi

`VelocityGuardNode::tick` lấy snapshot command và mux state dưới mutex, dùng ledger để xác nhận tập health phù hợp nguồn đang chọn, sau đó `evaluate_command` đưa ra output theo freshness, mode và limits. Robot bridge có watchdog riêng. `VelocityRpcPacer` quyết định thời điểm cần chuyển lệnh sang Sport RPC. Khi đã phát RPC, tuổi của Twist gốc và duration payload điều khiển hai cửa sổ khác nhau.

| Giá trị | Nguồn | Ý nghĩa |
| --- | --- | --- |
| 0,25 s command_timeout_s | robot_interface.yaml | Mất freshness input vào bridge |
| 0,20 s command_duration_s | Default C++ | Giá trị project default khi không override |
| 1,0 s command_duration_s | robot_interface.yaml | Duration gửi tới firmware theo profile YAML |
| 10 Hz command_rate_hz | robot_interface.yaml | Tần suất vòng xử lý cấu hình, khác cadence RPC hiệu dụng |

`rt/arm_sdk` là đường arm target riêng, file `g1sdk/joint_controller.py` nhận q/dq. Engage/release cần xác nhận trạng thái thật. Setpoint nội suy và feedback ít lỗi không chứng minh an toàn tải, giữ vật hoặc tránh tự va chạm. Khi test offline, đo trạng thái lệnh terminal, tuổi message và hợp đồng trả lỗi trước. Đánh giá vật lý phải tách mất input, mất bridge, RPC timeout, dừng bằng operator và hold torque dưới tải trong điều kiện được duyệt. [Bridge](../../unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp#L824) · [Pacer](../../unitreeg1_ws/src/g1_robot_interface/include/g1_robot_interface/velocity_rpc_pacer.hpp).

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp`](../../unitreeg1_ws/src/g1_robot_interface/src/robot_interface_node.cpp)
- [`unitreeg1_ws/src/g1_nav_bringup/config/robot_interface.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/robot_interface.yaml)
- [`web_dashboard/backend/drivers/joint_control.py`](../../web_dashboard/backend/drivers/joint_control.py)
- [`web_dashboard/backend/drivers/g1sdk/joint_controller.py`](../../web_dashboard/backend/drivers/g1sdk/joint_controller.py)
- [`arm_ctrl/docs/POSES_SEQUENCES.md`](../../arm_ctrl/docs/POSES_SEQUENCES.md)
- [`web_dashboard/backend/api/joint_control_api.py`](../../web_dashboard/backend/api/joint_control_api.py)
