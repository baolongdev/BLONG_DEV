from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    share = Path(get_package_share_directory("g1_grasp_alignment"))
    return LaunchDescription([
        Node(
            package="g1_grasp_alignment",
            executable="grasp_alignment_node",
            name="g1_grasp_alignment",
            output="screen",
            parameters=[str(share / "config" / "grasp_profiles.yaml")],
        ),
    ])
