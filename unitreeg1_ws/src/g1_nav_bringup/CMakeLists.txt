cmake_minimum_required(VERSION 3.10)
project(g1_nav_bringup)

find_package(ament_cmake REQUIRED)

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  find_package(ament_cmake_gtest REQUIRED)
  find_package(behaviortree_cpp_v3 REQUIRED)
  find_package(nav2_controller REQUIRED)
  ament_add_gtest(test_goal_completion test/test_goal_completion.cpp)
  ament_target_dependencies(test_goal_completion nav2_controller)
  ament_add_gtest(test_navigation_replan test/test_navigation_replan.cpp)
  ament_target_dependencies(test_navigation_replan behaviortree_cpp_v3)
  target_compile_definitions(test_navigation_replan PRIVATE
    G1_REPLAN_TREE="${CMAKE_CURRENT_SOURCE_DIR}/behavior_trees/navigate_to_pose_replan.xml")
  # Match g1_nav_tools: Humble launch_testing is incompatible with host pytest 9.
  ament_add_pytest_test(test_phase_contracts test/test_phase_contracts.py
    ENV PYTEST_DISABLE_PLUGIN_AUTOLOAD=1)
endif()

install(DIRECTORY
  behavior_trees
  config
  lattices
  launch
  DESTINATION share/${PROJECT_NAME}
  PATTERN "robot.launch.py" EXCLUDE
  PATTERN "__pycache__" EXCLUDE
  PATTERN "*.pyc" EXCLUDE
)

ament_package()
