cmake_minimum_required(VERSION 3.10)
project(g1_robot_interface)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(g1_nav_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(unitree_api REQUIRED)
find_package(unitree_hg REQUIRED)

add_executable(g1_robot_interface
  src/rpc.cpp
  src/robot_interface_node.cpp
)
target_include_directories(g1_robot_interface PRIVATE include)
ament_target_dependencies(g1_robot_interface
  g1_nav_interfaces
  geometry_msgs
  rclcpp
  unitree_api
  unitree_hg
)

install(TARGETS g1_robot_interface DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_velocity_contract test/test_velocity_contract.cpp)
  target_include_directories(test_velocity_contract PRIVATE include)
  ament_target_dependencies(test_velocity_contract geometry_msgs)
endif()

ament_package()
