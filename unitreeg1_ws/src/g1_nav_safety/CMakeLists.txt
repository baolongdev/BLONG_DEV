cmake_minimum_required(VERSION 3.10)
project(g1_nav_safety)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(action_msgs REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(g1_nav_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(rcl_interfaces REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_components REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)

set(G1_NAV_SAFETY_DEPENDENCIES
  action_msgs
  builtin_interfaces
  g1_nav_interfaces
  geometry_msgs
  nav_msgs
  rcl_interfaces
  rclcpp
  rclcpp_components
  sensor_msgs
  tf2
  tf2_ros
)

add_executable(g1_cloud_filter src/cloud_filter_node.cpp)
add_executable(g1_body_tf src/body_tf_node.cpp)
add_executable(g1_localization_adapter src/localization_adapter_node.cpp)
add_executable(g1_velocity_guard src/velocity_guard_node.cpp)
add_executable(g1_velocity_mux src/velocity_mux_node.cpp)

add_library(g1_nav_safety_components SHARED
  src/cloud_filter_node.cpp
  src/body_tf_node.cpp
  src/localization_adapter_node.cpp
)
target_compile_definitions(g1_nav_safety_components PRIVATE G1_NAV_SAFETY_BUILD_COMPONENTS)

foreach(target g1_cloud_filter g1_body_tf g1_localization_adapter g1_velocity_guard g1_velocity_mux)
  target_include_directories(${target} PRIVATE include)
  ament_target_dependencies(${target} ${G1_NAV_SAFETY_DEPENDENCIES})
endforeach()

target_include_directories(g1_nav_safety_components PRIVATE include)
ament_target_dependencies(g1_nav_safety_components ${G1_NAV_SAFETY_DEPENDENCIES})
rclcpp_components_register_nodes(g1_nav_safety_components
  "CloudFilterNode"
  "BodyTfNode"
  "LocalizationAdapterNode"
)

install(TARGETS
  g1_cloud_filter
  g1_body_tf
  g1_localization_adapter
  g1_velocity_guard
  g1_velocity_mux
  DESTINATION lib/${PROJECT_NAME}
)
install(TARGETS g1_nav_safety_components
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION bin
)
install(DIRECTORY include/ DESTINATION include)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_safety_contract test/test_safety_contract.cpp)
  target_include_directories(test_safety_contract PRIVATE include)
  ament_target_dependencies(test_safety_contract ${G1_NAV_SAFETY_DEPENDENCIES})
endif()

ament_export_include_directories(include)
ament_export_dependencies(${G1_NAV_SAFETY_DEPENDENCIES})
ament_package()
