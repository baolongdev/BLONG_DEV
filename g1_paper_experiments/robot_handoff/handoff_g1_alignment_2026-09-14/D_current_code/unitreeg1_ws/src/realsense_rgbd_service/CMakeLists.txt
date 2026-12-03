cmake_minimum_required(VERSION 3.16)
project(realsense_rgbd_service)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(diagnostic_msgs REQUIRED)
find_package(OpenCV REQUIRED COMPONENTS core imgproc imgcodecs)
find_package(realsense2 REQUIRED)

add_executable(realsense_rgbd_service_node src/realsense_rgbd_service_node.cpp)
ament_target_dependencies(realsense_rgbd_service_node
  rclcpp sensor_msgs diagnostic_msgs)
target_include_directories(realsense_rgbd_service_node PRIVATE ${OpenCV_INCLUDE_DIRS})
target_link_libraries(realsense_rgbd_service_node
  realsense2::realsense2 ${OpenCV_LIBS})
target_compile_options(realsense_rgbd_service_node PRIVATE -Wall -Wextra -Wpedantic)

install(TARGETS realsense_rgbd_service_node
  DESTINATION lib/${PROJECT_NAME})
install(PROGRAMS scripts/run_realsense_rgbd_service.sh
  DESTINATION lib/${PROJECT_NAME})
install(FILES systemd/realsense-rgbd.service
  DESTINATION share/${PROJECT_NAME}/systemd)

ament_package()
