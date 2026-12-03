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
    max_pulses = LaunchConfiguration("max_pulses")
    motion_axis = LaunchConfiguration("motion_axis")
    return LaunchDescription([
        DeclareLaunchArgument(
            "enable_motion_output",
            default_value="false",
            description="Explicit attended-hardware commissioning gate",
        ),
        DeclareLaunchArgument(
            "max_pulses",
            default_value="1",
            description="Attended pulse budget; keep at 1 until direction and response are verified",
        ),
        DeclareLaunchArgument(
            "motion_axis",
            default_value="yaw",
            description="Restrict commissioning to yaw, lateral, distance, or auto",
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
                    "enable_motion_output": ParameterValue(enable_motion, value_type=bool),
                    "max_vx": 0.12,
                    "max_vy": 0.12,
                    "min_effective_wz": 0.30,
                    "max_wz": 0.30,
                    "pulse_duration_s": 0.25,
                    "max_no_odom_response_pulses": 1,
                    "max_total_translation_m": 0.10,
                    "max_total_rotation_rad": 0.35,
                    "max_pulses": ParameterValue(max_pulses, value_type=int),
                    "allowed_motion_axis": motion_axis,
                },
            ],
        ),
    ])
