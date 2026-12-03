cmake_minimum_required(VERSION 3.10)
project(g1_nav_interfaces)

find_package(ament_cmake REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/SafetyStatus.msg"
  "msg/BoxAlignmentState.msg"
  "msg/VelocityMuxState.msg"
  "action/AlignToBox.action"
  "action/AlignToGrasp.action"
  "srv/GetControlState.srv"
  "srv/LoadMap.srv"
  "srv/PrepareLocomotion.srv"
  "srv/PrepareStand.srv"
  "srv/SaveMap.srv"
  "srv/SetVelocitySource.srv"
  "srv/SlamTrigger.srv"
  "srv/StopMotion.srv"
  "srv/ZeroTorque.srv"
  DEPENDENCIES builtin_interfaces geometry_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
