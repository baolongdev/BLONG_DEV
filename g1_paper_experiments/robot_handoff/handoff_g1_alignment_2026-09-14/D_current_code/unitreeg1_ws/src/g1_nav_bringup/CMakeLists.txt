cmake_minimum_required(VERSION 3.10)
project(g1_nav_bringup)

find_package(ament_cmake REQUIRED)

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(test_phase_contracts test/test_phase_contracts.py)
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
