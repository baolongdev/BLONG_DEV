cmake_minimum_required(VERSION 3.10)
project(g1_box_alignment)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(Eigen3 REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(g1_nav_interfaces REQUIRED)
find_package(nlohmann_json REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_action REQUIRED)
find_package(std_msgs REQUIRED)

add_library(g1_box_alignment_core src/alignment_core.cpp)
target_include_directories(g1_box_alignment_core PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>)
target_link_libraries(g1_box_alignment_core Eigen3::Eigen nlohmann_json::nlohmann_json)

add_executable(g1_box_alignment_node src/alignment_node.cpp)
target_link_libraries(g1_box_alignment_node g1_box_alignment_core Eigen3::Eigen nlohmann_json::nlohmann_json)
ament_target_dependencies(g1_box_alignment_node
  geometry_msgs g1_nav_interfaces nav_msgs rclcpp rclcpp_action std_msgs)

install(TARGETS g1_box_alignment_core g1_box_alignment_node
  ARCHIVE DESTINATION lib LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include)
install(DIRECTORY config launch DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/alignment_commission.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME alignment_commission)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_alignment_core test/test_alignment_core.cpp)
  target_link_libraries(test_alignment_core g1_box_alignment_core Eigen3::Eigen nlohmann_json::nlohmann_json)
endif()

ament_export_include_directories(include)
ament_export_libraries(g1_box_alignment_core)
ament_package()
