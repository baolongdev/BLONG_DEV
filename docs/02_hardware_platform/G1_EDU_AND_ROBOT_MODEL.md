# Unitree G1 EDU, khớp và robot description

> Cập nhật 2026-12-08 · HW-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E03

**English technical abstract.** The G1 model and named joints connect DDS telemetry to robot visualization and arm kinematics. Hardware revision and mechanical limits require fleet confirmation.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Cấu hình dự án dùng mô hình G1 EDU 29 bậc tự do. Chân, eo, tay trái và tay phải tạo các nhóm điều khiển riêng. Tay Inspire và cơ cấu hút là phần tích hợp ngoại vi.

## 2. Cơ sở lý thuyết

Mỗi joint xác định một trục quay và pose tương đối với parent link. Chuỗi biến đổi đồng nhất cho ra vị trí link. URDF cung cấp topology, origin, trục và geometry. Độ rơ, biến dạng tải và điểm tiếp xúc trên cơ cấu thật cần phép đo riêng.

## 3. Kiến trúc và luồng dữ liệu

LowState → bảng tên/index của dashboard → cập nhật góc joint trên URDF. Đường lệnh vận động cấp cao đi qua Sport RPC. Điều khiển từng khớp đi theo vòng xuất mục tiêu arm SDK.

## 4. Hiện thực trong mã nguồn

`G1_JOINT_SERIAL_NAMES` ánh xạ index sang tên cho telemetry. `LowState.msg` đưa IMU và motor state vào tầng quan sát. Mesh được lấy theo asset path của URDF khi hiển thị. IK backend dùng mô hình hình học riêng.

## 5. Giao diện và hợp đồng dữ liệu

| Artifact | Contract |
| --- | --- |
| `g1_29dof.urdf` | Link/joint theo tên, pose hình học dùng m và rad |
| `LowState` | Feedback IMU và motor state theo thứ tự vendor |
| `position_rad`, `velocity_rad_s`, `torque_nm` | Đơn vị công bố qua MCP joint telemetry |

## 6. Cấu hình

| Parameter | Snapshot/default | Tác động |
| --- | --- | --- |
| Named joint count | 29 theo model | Bảng ánh xạ phụ thuộc variant |
| Software limits | Theo JOINT_LIMITS và code tích hợp | Phải so với firmware, pose và topology đang lắp |

## 7. Cài đặt và thực thi

Đọc URDF và mesh từ asset frontend. Quy trình lắp, cấu hình firmware, biên độ vật lý và bảo trì actuator lấy từ hồ sơ hardware do người phụ trách duyệt.

## 8. Luồng vận hành

Đối chiếu joint name, index và chiều khớp trong renderer trước khi dùng feedback làm đầu vào phân tích kinematics. Tách kiểm tra pose tĩnh khỏi bất kỳ lệnh engage nào.

## 9. Kiểm thử và kiểm chứng

E03 ghi 29 named joints, 106 mẫu/khớp trong cửa sổ phản hồi tĩnh, cùng 35 motor indices trong dữ liệu thô. Phép đo này không định nghĩa workspace của tay.

## 10. Xử lý sự cố

| Hiện tượng | Đối chiếu | Lưu ý |
| --- | --- | --- |
| URDF sai tư thế | Tra tên/index và origin của joint | Kiểm tra offline, không hiệu chỉnh offset điều khiển theo hình xem |
| Nhiệt tăng | Đọc trường telemetry và timestamp lịch sử | Chuyển người giám sát xác nhận trạng thái tải |

## 11. Hạn chế và phát triển

Phiên bản robot, tải cho phép ở tư thế cụ thể, độ lặp lại và ý nghĩa phạm vi 60–80 cm cần đo kiểm. Xác nhận điểm chuẩn palm/tool trước khi so sánh với URDF.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Mô hình số G1 dùng URDF 29 bậc tự do và ánh xạ trạng thái khớp từ telemetry. Dữ liệu tĩnh đã xác nhận sự hiện diện của các joint có tên trong một phiên. Độ chính xác vị trí cơ khí đòi hỏi hiệu chuẩn độc lập.

## Frame và mô hình cơ khí dùng trong review

Đặt quy ước $T_{AB}$ ánh xạ từ frame B tới A, với $p_A=R_{AB}p_B+t_{AB}$. Khi ghép camera sang robot, $T_{BO}=T_{BC}T_{CO}$. Khi đảo chiều, $R_{BA}=R_{AB}^{T}$ và $t_{BA}=-R_{AB}^{T}t_{AB}$. Translation dùng m, góc nội bộ rad. Quaternion telemetry hoặc log cần kiểm thứ tự theo hợp đồng từng biên. Đặc biệt pose nhị phân grid và quaternion log worker có thứ tự công bố khác nhau.

| Hệ | Chủ quyền | Sử dụng |
| --- | --- | --- |
| map / odom | Localization adapter và TF supply theo launch | Nav2 goal, map và correction |
| base_footprint / robot_center | Body TF từ odometry local | Hình chiếu chuyển động và pose body |
| livox_frame | Mount config body/LiDAR | Cloud transform, ảnh hưởng costmap |
| camera_color_optical_frame | RGB-D publisher và pose 6D | +z hướng ra khi camera nhìn thẳng, +x sang phải ảnh, +y xuống |
| Link/wrist/palm | URDF viewer, solver tay và mốc cơ khí cần duyệt | Gắn tool vào đúng kinematic frame trước so ground truth |

View 3D và IK được triển khai ở các đường khác nhau. Thay mesh hiển thị không tự thay arm link lengths ở solver hoặc profile collision. Một ước lượng reach từ trục vai cũng khác workspace 3D tại khối lượng và tư thế xác định. Dùng URDF để kiểm joint axis/name, rồi đối chiếu model trong solver và đo mốc palm độc lập. [URDF](../../web_dashboard/frontend/public/models/g1/g1_29dof.urdf) · [Browser solver](../../web_dashboard/frontend/src/features/arm-ik/armIk.js) · [TF code](../../unitreeg1_ws/src/g1_nav_safety/src/body_tf_node.cpp).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/frontend/public/models/g1/g1_29dof.urdf`](../../web_dashboard/frontend/public/models/g1/g1_29dof.urdf)
- [`web_dashboard/backend/constants.py`](../../web_dashboard/backend/constants.py)
- [`unitreeg1_ws/src/unitree_hg/msg/LowState.msg`](../../unitreeg1_ws/src/unitree_hg/msg/LowState.msg)
- [`arm_ctrl/docs/JOINT_LIMITS.md`](../../arm_ctrl/docs/JOINT_LIMITS.md)
- [Nguồn công khai](https://github.com/unitreerobotics/unitree_sdk2)
