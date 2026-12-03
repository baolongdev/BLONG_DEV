"""Launch the single guarded Unitree robot-state interface."""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description() -> LaunchDescription:
    share = Path(get_package_share_directory("g1_nav_bringup"))
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "allow_state_changes",
                default_value="false",
                description=(
                    "Permit explicit FSM and SLAM service calls; launch itself "
                    "never invokes them."
                ),
            ),
            DeclareLaunchArgument(
                "enable_velocity_commands",
                default_value="false",
                description=(
                    "Forward fresh /cmd_vel_safe commands only after owner and "
                    "FSM 500 are verified. Requires allow_state_changes=true."
                ),
            ),
            DeclareLaunchArgument("log_level", default_value="info"),
            Node(
                package="g1_robot_interface",
                executable="g1_robot_interface",
                name="g1_robot_interface",
                output="screen",
                parameters=[
                    str(share / "config" / "robot_interface.yaml"),
                    {
                        "allow_state_changes": ParameterValue(
                            LaunchConfiguration("allow_state_changes"),
                            value_type=bool,
                        ),
                        "enable_velocity_commands": ParameterValue(
                            LaunchConfiguration("enable_velocity_commands"),
                            value_type=bool,
                        ),
                    },
                ],
                arguments=[
                    "--ros-args",
                    "--log-level",
                    LaunchConfiguration("log_level"),
                ],
            ),
        ]
    )
