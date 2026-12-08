# Nav2, planner, controller và recovery

> Cập nhật 2026-12-08 · NAV-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E06 thử nghiệm giám sát

**English technical abstract.** Nav2 combines a Smac State Lattice planner and MPPI Omni controller with bounded behavior-tree replanning and terminal command gating.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Điều hướng theo goal map-frame từ dashboard. Stack lập đường, tối ưu vận tốc cục bộ, cập nhật costmap và đi qua gate lệnh.

## 2. Cơ sở lý thuyết

State Lattice tìm đường qua primitive chuyển động khả thi trong không gian pose rời rạc. MPPI lấy mẫu chuỗi điều khiển, dự đoán trajectory và chấm critic để cập nhật control. Các tham số cụ thể thuộc plugin Nav2 và YAML của nhóm.

## 3. Kiến trúc và luồng dữ liệu

`NavigateToPose` → BT → `GridBased`/Smac → `FollowPath`/MPPI Omni → velocity smoother → mux → tùy profile Collision Monitor → guard → robot interface.

## 4. Hiện thực trong mã nguồn

`robot_nav.launch.py` ghép và remap node. BT dashboard kế hoạch thường tính lại đường khi lỗi tạm thời, delay và thử lại hữu hạn. Mux dùng status action để đóng nguồn Nav khi goal kết thúc, chặn lệnh trễ.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Contract |
| --- | --- |
| `/api/navigation/goal` | POST → goal được chuẩn hóa frame qua backend |
| `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` |
| `/navigate_to_pose/_action/status` | GoalStatusArray → mux |
| `/cmd_vel_safe` | Twist sau guard → robot interface |

## 6. Cấu hình

| Parameter | Giá trị cấu hình | Đơn vị |
| --- | --- | --- |
| goal_checker XY/yaw | 0,05 / 0,12 | m / rad |
| checker căn chỉnh XY/yaw | 0,01 / 0,03 | m / rad |
| BT number_of_retries, delay_msec | 3 / 1000 | lần / ms |
| smoother max x/y/yaw | 0,40 / 0,18 / 0,80 | m/s / m/s / rad/s |
| smoother min x/y/yaw | −0,40 / −0,05 / −0,80 | m/s / m/s / rad/s |

## 7. Cài đặt và thực thi

Wrapper sử dụng `ros2 launch g1_nav_bringup robot_nav.launch.py` với flag tại chỗ. Launch production có khả năng kích hoạt chuyển động. Dùng profile inspection theo hồ sơ, yêu cầu giám sát và quyền trước chạy live.

## 8. Luồng vận hành

Kiểm tra map/TF, ownership, costmap và ready → gửi goal → lập đường và theo dõi → replan có giới hạn nếu lỗi tạm → success bằng checker hoặc hủy/thất bại → mux đóng Nav.

## 9. Kiểm thử và kiểm chứng

E06 có tình huống tiếp cận/mang tải có giám sát. E07 gồm test goal completion và replan. E01 quan sát launch Nav không bật Collision Monitor. Argv cho thấy velocity commands và state changes được phép. Live lifecycle, đường lệnh đang hoạt động và hành vi dưới tải chưa kiểm chứng.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Hướng xử lý |
| --- | --- | --- |
| Không gửi được goal | Map frame, health, stop latch | Tìm gate cụ thể |
| Không tiếp tục sau delay | Retry đã hết hoặc obstacle còn | Xem plan/costmap, giữ cơ chế collision |
| Success nhưng lệch thực tế | Goal checker, TF và survey pose | Đo sai số độc lập |

## 11. Hạn chế và phát triển

Nav2 checker đo pose theo localization. Cần đánh giá tải, vùng mù, sai số map-to-robot và chu kỳ plan/control trên tập scene cố định.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Giải pháp dẫn đường dùng Smac State Lattice, MPPI Omni và chuỗi kiểm soát nguồn lệnh. Hành vi recovery lặp có giới hạn trước thay đổi môi trường ngắn hạn. Kết quả ở robot mang tải phải đánh giá riêng theo profile hình học.

## Phân tích V2 của graph và các giới hạn

Search lattice chọn chuỗi motion primitive và chi phí cell theo trạng thái không gian–hướng. Hướng chuyển động omnidirectional và độ phân giải lattice phải phù hợp với footprint, cách crop costmap và controller. MPPI chọn mẫu chuỗi twist và tính trọng số từ chi phí dự đoán. MPPI Omni có thể đòi chuyển vị ngang mà cầu vận tốc thực hạn chế bất đối xứng theo hướng, nên xem profile smoother và guard trước khi diễn giải đường đi. Các giá trị YAML là cấu hình phần mềm, không xác nhận đáp ứng cơ khí.

| Nguồn | Tham số kiểm | Giá trị checkout | Runtime | Tác động |
| --- | --- | --- | --- | --- |
| nav2.yaml | controller_frequency / model_dt | 10 Hz / 0,10 s | UNKNOWN | Ghép horizon nội bộ với period controller |
| nav2.yaml | motion_model | Omni | UNKNOWN | Mô hình lấy mẫu chuyển động cục bộ |
| nav2.yaml | lattice_filepath | asset `g1_omni_5cm.json` dưới overlay site | UNKNOWN | Asset mở khi start phải đúng đường deploy |
| launch | use_composition | true default | UNKNOWN | Cấu trúc container và remap |
| launch | launch_collision_monitor | false default | false argv E01 | Đường trực tiếp tới guard, guard vẫn thực hiện điều kiện của nó |
| behavior tree checkout | retries / delay | 3 / 1000 ms | UNKNOWN | Giới hạn retry theo BT goal thông thường |

[Nav2 YAML](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml#L31) · [Launch](../../unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py) · [Nav2 planner upstream](https://docs.nav2.org/configuration/packages/configuring-smac-planner.html) · [MPPI upstream](https://docs.nav2.org/configuration/packages/configuring-mppic.html).

### Truy vết lỗi từ goal đến stop

1. Dashboard xây request goal và kiểm điều kiện managed navigation. Ghi frame, lệnh đang active và profile tải.
2. BT lập plan, controller xuất candidate twist qua smoother. Với lỗi follow/path, cây goal thường có retry trì hoãn, còn alignment dùng cây riêng.
3. Mux đọc goal status và nguồn lệnh. Trạng thái terminal và stop latch tác động tới đầu ra ngay cả khi còn lệnh lưu ở tầng trước.
4. Guard dùng mux status, required health, geometry version và command freshness để quyết định Twist cho bridge.
5. Bridge kiểm FSM/ownership, timeout và RPC response. Tách trường hợp không phát, phát zero, RPC thành công và dừng cơ khí đã đo.

Khi goal kéo dài mà robot không tiến, so timing, state, costmap và odometry. Replan thành công về graph không giải quyết vật cản che đường. Phân tích offline trên snapshot trước thử pelvis/footprint thật. Khi đổi lattice/costmap/payload, chạy regression goal completion/mux, đo clearance và final pose từ mốc độc lập trước dùng chung profile. [Mux](../../unitreeg1_ws/src/g1_nav_safety/src/velocity_mux_node.cpp#L55) · [Guard](../../unitreeg1_ws/src/g1_nav_safety/src/velocity_guard_node.cpp#L111).

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml)
- [`unitreeg1_ws/src/g1_nav_bringup/behavior_trees/navigate_to_pose_replan.xml`](../../unitreeg1_ws/src/g1_nav_bringup/behavior_trees/navigate_to_pose_replan.xml)
- [`unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py`](../../unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py)
- [`unitreeg1_ws/src/g1_nav_safety/src/velocity_mux_node.cpp`](../../unitreeg1_ws/src/g1_nav_safety/src/velocity_mux_node.cpp)
- [Nguồn công khai](https://docs.nav2.org/configuration/packages/configuring-smac-planner.html)
- [Nguồn công khai](https://docs.nav2.org/configuration/packages/configuring-mppic.html)
