from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    share = Path(get_package_share_directory("g1_box_alignment"))
    enable_motion = LaunchConfiguration("enable_motion_output")
    return LaunchDescription([
        DeclareLaunchArgument(
            "enable_motion_output",
            default_value="false",
            description="Explicit attended-hardware continuous-pursuit gate",
        ),
        Node(
            package="g1_box_alignment",
            executable="g1_box_alignment_node",
            name="g1_box_alignment",
            output="screen",
            parameters=[
                str(share / "config" / "alignment.yaml"),
                {
                    "dry_run": False,
                    "enable_motion_output": ParameterValue(
                        enable_motion, value_type=bool
                    ),
                    "control_mode": "continuous",
                    "allowed_motion_axis": "auto",
                    "max_vx": 0.12,
                    "max_vy": 0.12,
                    "min_effective_wz": 0.30,
                    "max_wz": 0.30,
                },
            ],
        ),
    ])
