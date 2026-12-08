# Chỉ mục cấu hình và entry point

> Cập nhật 2026-12-08 · INV-CFG · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED

| Nguồn cấu hình | Vai trò | Điều cần đối chiếu |
| --- | --- | --- |
| [Nav2 YAML](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml), [launch](../../unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py), [BT](../../unitreeg1_ws/src/g1_nav_bringup/behavior_trees) | Tham số planner/controller/costmap, remap, retry, plugin | Launch và override runtime có thể thay đổi đường vận tốc |
| [Safety YAML](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml), [robot interface](../../unitreeg1_ws/src/g1_nav_bringup/config/robot_interface.yaml), [calibration](../../unitreeg1_ws/src/g1_nav_bringup/config/calibration.yaml) | TF, biến đổi thời gian, health, lease, FSM | Giá trị an toàn cần xác nhận theo profile tải |
| [Cyclone DDS XML](../../unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml), [env.sh](../../unitreeg1_ws/scripts/env.sh) | Chọn RMW/network và overlay | Thay bằng profile môi trường đã duyệt |
| [Alignment YAML](../../unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml), [Grasp profiles](../../unitreeg1_ws/src/g1_grasp_alignment/config/grasp_profiles.yaml) | Hai bộ tiếp cận độc lập và mode dry-run/standalone | Xác nhận mode, transform, size và tolerances theo phiên |
| [RealSense launch wrapper](../../unitreeg1_ws/src/realsense_rgbd_service/scripts/run_realsense_rgbd_service.sh), [FoundationPose unit](../../unitreeg1_ws/systemd/foundationpose.service), [supervisor](../../unitreeg1_ws/scripts/foundationpose_service.py) | Camera publisher, worker, detector và mesh | Đường dẫn tuyệt đối trong template, source quyền truy cập và bản model |
| [Backend config](../../web_dashboard/backend/config.py), [.env.example](../../web_dashboard/.env.example), [frontend package](../../web_dashboard/frontend/package.json) | Security, runtime flags, REST/WS và build | Dùng placeholder `<ROBOT_INTERFACE>`, `<OPERATOR_CREDENTIAL>`, `<XIAOZHI_PROFILE>` |
| [URDF](../../web_dashboard/frontend/public/models/g1/g1_29dof.urdf), [box mesh](../../unitreeg1_ws/scripts/box.obj) | Mô hình hiển thị, geometry tài sản | Mesh checkout và mesh đang được worker mở là hai thông tin riêng |
| [Action và service schemas](../../unitreeg1_ws/src/g1_nav_interfaces) | Hợp đồng ROS 2 do nhóm định nghĩa | Đối chiếu client/provider và điều kiện server |
| [Arm docs](../../arm_ctrl/docs/), [Inspire docs](../../hand_ctrl/docs/) | Presets, joint limits, workflow và troubleshooting | Enum, firmware, loại tay và kênh feedback |

Giá trị tài liệu này mô tả snapshot tĩnh. File cấu hình bí mật và định danh thiết bị được cấp riêng trong môi trường vận hành.
