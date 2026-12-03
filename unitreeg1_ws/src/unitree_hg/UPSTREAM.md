# Upstream provenance

This package is copied from `cyclonedds_ws/src/unitree/unitree_hg` in the
official `unitreerobotics/unitree_ros2` repository at commit
`668d1ec5a05d1c38d3306bdca7d59f2ba3581a88`.

It is vendored so the onboard Humble workspace can inspect the G1-specific
messages exposed by the robot's bare-DDS endpoints. Keep its BSD 3-Clause
license and re-run the robot compatibility inspection before updating it.

`msg/SportModeState.msg` is an onboard compatibility addition. The upstream
ROS package at this commit omits it, while the robot publishes that exact ROS
type. Its four fields were transcribed from the installed SDK2 header
`include/unitree/idl/hg/SportModeState_.hpp`.
