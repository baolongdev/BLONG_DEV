# Căn chỉnh thùng qua Nav2 và đường thử ROS độc lập

> Cập nhật 2026-12-08 · BOX-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · EXPERIMENTAL · E05/E06

**English technical abstract.** The dashboard uses a discrete observe-correct-reobserve loop. Two separate ROS alignment packages provide dry-run and commissioned alternatives.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Căn chỉnh biến pose vật thành sai số approach theo trục ngang, yaw và khoảng cách. Backend và các package ROS phục vụ những đường khác nhau.

## 2. Cơ sở lý thuyết

Đổi pose bằng T(base,object)=T(base,camera)T(camera,object), chọn mặt thùng, tách lateral/yaw/range. Đo lại sau mỗi hiệu chỉnh giúp hạn chế sai số tích lũy do odometry hoặc pose nhiễu.

## 3. Kiến trúc và luồng dữ liệu

Kịch bản → `run_alignment` dashboard → đánh giá pose → goal Nav2 từng trục → quan sát mới. `g1_box_alignment` C++ dùng action và mode pulsed/continuous. `g1_grasp_alignment` là Python thử stance/primitive.

## 4. Hiện thực trong mã nguồn

`corrected_base_object` tính pose hiệu chỉnh, `rank_faces` và `compute_geometry` chọn mặt. `compose_map_pose` đưa offset thân tới goal map. Trong C++, node lọc pose/status/odom và có gate chuyển động. Tách test logic khỏi thực thi.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Contract |
| --- | --- |
| `/foundationpose/pose`, `/foundationpose/status` | ROS String JSON, valid và tuổi mẫu |
| AlignToBox, AlignToGrasp | Action schema có feedback và result trong package interfaces |
| NavigateToPose | Goal từng trục trong đường dashboard |

## 6. Cấu hình

| Parameter | Giá trị YAML C++ | Đơn vị/phạm vi |
| --- | --- | --- |
| dry_run / enable_motion_output | true / false | Profile mặc định package |
| control_mode | pulsed | Đường C++ |
| pose/status timeout | 0,50 / 0,75 | s |
| required_valid_samples | 5 | mẫu |
| default_max_duration_s | 30,0 | s |
| distance/lateral/yaw tolerance | 0,025 / 0,035 / 0,052 | m / m / rad |

## 7. Cài đặt và thực thi

Template `g1-box-alignment.service` gọi wrapper dry-run trong checkout. E01 không thấy installed unit tương ứng trên host khảo sát. Dashboard có flow riêng qua `managed_motion.run_alignment`. Wrapper này đưa footprint và inflation về cấu hình sau phiên trong nhánh cleanup. Kiểm tra đường triển khai được duyệt trước test có giám sát.

## 8. Luồng vận hành

Tạo cửa sổ pose hợp lệ → chọn face → correction một trục → dừng và lấy lại pose ổn định → đánh giá tiến triển → đạt tolerance hoặc thất bại/timeout/hủy. Khôi phục footprint/tầng vận hành mỗi phiên.

## 9. Kiểm thử và kiểm chứng

E05 đo dry-run. E06 ghi test approach và geometry giới hạn. Dữ liệu chưa chứng minh toàn bộ approach trong mọi góc, mọi bố trí hoặc quá trình nắm/nâng.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Hướng xử lý |
| --- | --- | --- |
| Chờ pose quá lâu | Valid, clipped bbox, age và camera status | Xử lý nguyên nhân cảm nhận trước |
| Correction đi ngược | Frame, dấu độ lệch, phản hồi odom | Dừng và kiểm tra calibration |
| Kẹt trong costmap | Map frame, footprint, clearance | Kiểm tra môi trường, giữ collision protection |

## 11. Hạn chế và phát triển

Cần test đa hướng, holdout camera-body và ground-truth stance độc lập. Dùng dry-run xác nhận logic trước bất kỳ test chuyển động nào.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Quy trình căn chỉnh tách lỗi thành ba thành phần, hiệu chỉnh có giới hạn và quan sát lại. Các đường mã dashboard và ROS cung cấp hành vi khác nhau, nên evidence được gắn với đúng entry point và chế độ test.

## Walkthrough V2 của dashboard alignment

`managed_motion.run_alignment` giữ owner theo thread, từ chối motion bận, áp thay đổi vùng đệm và footprint rồi gọi `box_alignment.run_alignment`. Driver lấy mẫu pose ổn định, chọn face dựa vào geometry, tính lateral/range/yaw, chuyển offset local sang map goal và phát từng correction. Trong lúc settle hoặc đổi dấu lateral, code có điều kiện ràng buộc số mẫu và mức tiến triển. Khi timeout/hủy, theo dõi kết quả goal và trạng thái cleanup profile riêng.

| Knob của Python backend | Giá trị code | Điều cần đối chiếu |
| --- | ---: | --- |
| _REQUIRED_VALID_SAMPLES | 5 | Hợp đồng cửa sổ pose ổn định |
| _DISTANCE_TOLERANCE_M / _LATERAL_TOLERANCE_M | 0,03 / 0,04 m | Có override từ runner |
| _YAW_TOLERANCE_RAD | 5° đổi rad | Cách tính dấu và wrap |
| _ALIGN_NAV_GOAL_TIMEOUT_S | 20 s | Mỗi correction, khác thời lượng task |
| _MAX_ALIGNMENT_GOALS | 20 | Giới hạn toàn phiên Python |
| _MAX_NONPROGRESS_ATTEMPTS | 6 | Progress gate, khác lỗi goal liên tiếp |

Các giá trị này không lấy từ `g1_box_alignment/config/alignment.yaml`. Package C++ và Python grasp-stance có action và dry-run hợp đồng khác. Tách `align_to_box_no_recovery` behavior tree khỏi cây goal thường khi đo recovery. Mỗi trace ghi face, pose stamp, uncertainty/validity, correction trục, frame, goal result, trước/sau error và profile restore. [Constants và driver](../../web_dashboard/backend/drivers/box_alignment.py#L242) · [Managed motion](../../web_dashboard/backend/drivers/managed_motion.py#L259).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/drivers/box_alignment.py`](../../web_dashboard/backend/drivers/box_alignment.py)
- [`web_dashboard/backend/drivers/script_runner.py`](../../web_dashboard/backend/drivers/script_runner.py)
- [`unitreeg1_ws/src/g1_box_alignment/src/alignment_node.cpp`](../../unitreeg1_ws/src/g1_box_alignment/src/alignment_node.cpp)
- [`unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml`](../../unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml)
- [`unitreeg1_ws/src/g1_grasp_alignment/README.md`](../../unitreeg1_ws/src/g1_grasp_alignment/README.md)
- [`unitreeg1_ws/src/g1_nav_interfaces/action/AlignToBox.action`](../../unitreeg1_ws/src/g1_nav_interfaces/action/AlignToBox.action)
- [`unitreeg1_ws/src/g1_nav_interfaces/action/AlignToGrasp.action`](../../unitreeg1_ws/src/g1_nav_interfaces/action/AlignToGrasp.action)
