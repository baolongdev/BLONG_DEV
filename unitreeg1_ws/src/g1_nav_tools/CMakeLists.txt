cmake_minimum_required(VERSION 3.10)
project(g1_nav_tools)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(g1_nav_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(tf2_msgs REQUIRED)

add_executable(stepping_probe src/stepping_probe.cpp)
target_include_directories(stepping_probe PRIVATE include)
ament_target_dependencies(stepping_probe g1_nav_interfaces geometry_msgs nav_msgs rclcpp tf2_msgs)

install(TARGETS stepping_probe DESTINATION lib/${PROJECT_NAME})
install(PROGRAMS scripts/graph_inspector.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME g1_graph_inspector
)
install(PROGRAMS scripts/nav_doctor.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME g1_nav_doctor
)
install(PROGRAMS scripts/nav_goal.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME g1_nav_goal
)
install(PROGRAMS scripts/footprint_profile.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME g1_footprint_profile
)
install(DIRECTORY include/ DESTINATION include)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  find_package(ament_cmake_pytest REQUIRED)
  # The host has pytest 9 plus ROS Humble's older launch_testing plugin;
  # automatic plugin loading fails before collection due their hook mismatch.
  ament_add_pytest_test(test_graph_inspector test/test_graph_inspector.py
    ENV PYTEST_DISABLE_PLUGIN_AUTOLOAD=1)
  ament_add_pytest_test(test_footprint_profile test/test_footprint_profile.py
    ENV PYTEST_DISABLE_PLUGIN_AUTOLOAD=1)
  ament_add_gtest(test_probe_contract test/test_probe_contract.cpp)
  target_include_directories(test_probe_contract PRIVATE include)
endif()

ament_package()
