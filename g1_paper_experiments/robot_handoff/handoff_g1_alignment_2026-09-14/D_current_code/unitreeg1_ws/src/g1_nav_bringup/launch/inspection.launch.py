"""Launch the read-only robot graph inspector."""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    share = Path(get_package_share_directory("g1_nav_bringup"))
    return LaunchDescription(
        [
            DeclareLaunchArgument("duration_s", default_value="30.0"),
            DeclareLaunchArgument(
                "output_path", default_value="/tmp/g1_ros2_inspection.json"
            ),
            Node(
                package="g1_nav_tools",
                executable="g1_graph_inspector",
                name="g1_graph_inspector",
                output="screen",
                parameters=[
                    str(share / "config" / "inspection.yaml"),
                    {
                        "duration_s": LaunchConfiguration("duration_s"),
                        "output_path": LaunchConfiguration("output_path"),
                    },
                ],
            ),
        ]
    )

