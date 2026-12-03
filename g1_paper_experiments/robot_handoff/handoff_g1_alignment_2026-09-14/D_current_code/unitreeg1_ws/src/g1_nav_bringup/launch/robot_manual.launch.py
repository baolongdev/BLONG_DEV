"""Supported attended manual profile with one guarded C++ command chain."""

from pathlib import Path
import sys

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import interface_node, preflight_actions, velocity_control_nodes


def generate_launch_description():
    share = Path(get_package_share_directory("g1_nav_bringup"))
    use_sim_time = LaunchConfiguration("use_sim_time")
    log_level = LaunchConfiguration("log_level")
    return LaunchDescription([
        *preflight_actions(),
        DeclareLaunchArgument("use_sim_time", default_value="false"),
        DeclareLaunchArgument("allow_state_changes", default_value="false"),
        DeclareLaunchArgument("enable_velocity_commands", default_value="false"),
        DeclareLaunchArgument("autostart", default_value="false"),
        DeclareLaunchArgument("log_level", default_value="info"),
        interface_node(share, LaunchConfiguration("allow_state_changes"),
                       LaunchConfiguration("enable_velocity_commands"), log_level, use_sim_time),
        *velocity_control_nodes(share, use_sim_time, LaunchConfiguration("autostart"), log_level),
    ])
