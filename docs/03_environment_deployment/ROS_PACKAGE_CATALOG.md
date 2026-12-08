# Danh mục package ROS 2 và entry point

> Cập nhật 2026-12-08 · DEP-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · static manifest

| Package | Vai trò | Entry point |
| --- | --- | --- |
| [g1_nav_bringup](../../unitreeg1_ws/src/g1_nav_bringup) | ament_cmake, launch/BT/Nav2 YAML | robot_nav, manual, inspection, interface launch |
| [g1_nav_safety](../../unitreeg1_ws/src/g1_nav_safety/CMakeLists.txt) | C++, TF, adapter, cloud, mux và guard | g1_body_tf, g1_localization_adapter, g1_cloud_filter, g1_velocity_mux, g1_velocity_guard |
| [g1_robot_interface](../../unitreeg1_ws/src/g1_robot_interface) | C++ bridge vendor RPC | g1_robot_interface |
| [g1_nav_collision](../../unitreeg1_ws/src/g1_nav_collision) | Custom plugin costmap/critic | plugins.cpp và plugin XML |
| [g1_nav_interfaces](../../unitreeg1_ws/src/g1_nav_interfaces) | ROS interfaces | AlignToBox, AlignToGrasp, SafetyStatus, service contracts |
| [g1_nav_tools](../../unitreeg1_ws/src/g1_nav_tools) | Tool C++ và Python | stepping_probe, nav_doctor.py, graph_inspector.py, footprint_profile.py |
| [g1_box_alignment](../../unitreeg1_ws/src/g1_box_alignment) | C++ alignment | g1_box_alignment_node, `/g1/box_alignment/align` |
| [g1_grasp_alignment](../../unitreeg1_ws/src/g1_grasp_alignment) | ament_python, thử stance | grasp_alignment_node, `/g1/grasp_alignment/align`, console scripts theo setup.py |
| [realsense_rgbd_service](../../unitreeg1_ws/src/realsense_rgbd_service) | C++ RGB-D | realsense_rgbd_service_node và wrapper |
| [unitree_api](../../unitreeg1_ws/src/unitree_api), [unitree_hg](../../unitreeg1_ws/src/unitree_hg) | Định nghĩa message vendor tương thích ROS | Message definitions và UPSTREAM.md |

`unitreeg1_ws/scripts` chứa Python supervisor FoundationPose và startup wrappers ngoài ament. Tool stepping/goal/primitive chỉ dùng theo profile giám sát được duyệt. [Config index](../inventory/CONFIGURATION_INDEX.md).
