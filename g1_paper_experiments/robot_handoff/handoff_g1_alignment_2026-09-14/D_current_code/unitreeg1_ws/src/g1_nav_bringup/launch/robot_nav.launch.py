"""Supported attended navigation profile with one guarded C++ command chain."""

from pathlib import Path
import sys

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition, UnlessCondition
from launch.substitutions import AndSubstitution, LaunchConfiguration, NotSubstitution

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import composed_navigation_nodes, interface_node, navigation_nodes, preflight_actions


def generate_launch_description():
    share = Path(get_package_share_directory("g1_nav_bringup"))
    use_sim_time = LaunchConfiguration("use_sim_time")
    log_level = LaunchConfiguration("log_level")
    use_composition = LaunchConfiguration("use_composition")
    launch_collision_monitor = LaunchConfiguration("launch_collision_monitor")
    standalone_collision = IfCondition(
        AndSubstitution(NotSubstitution(use_composition), launch_collision_monitor)
    )
    standalone_bypass = IfCondition(
        AndSubstitution(NotSubstitution(use_composition), NotSubstitution(launch_collision_monitor))
    )
    return LaunchDescription([
        *preflight_actions(),
        DeclareLaunchArgument("use_sim_time", default_value="false"),
        DeclareLaunchArgument("allow_state_changes", default_value="false"),
        DeclareLaunchArgument("enable_velocity_commands", default_value="false"),
        DeclareLaunchArgument("autostart", default_value="false"),
        DeclareLaunchArgument(
            "launch_collision_monitor", default_value="false",
            description=(
                "Launch the Nav2 Collision Monitor. When false, route "
                "/cmd_vel_selected directly into g1_velocity_guard."
            ),
        ),
        DeclareLaunchArgument(
            "use_composition", default_value="true",
            description=(
                "Load the point-cloud/data plane and Nav2 into a multithreaded "
                "container; set false for the standalone fallback."
            ),
        ),
        DeclareLaunchArgument("log_level", default_value="info"),
        interface_node(share, LaunchConfiguration("allow_state_changes"),
                       LaunchConfiguration("enable_velocity_commands"), log_level, use_sim_time),
        *navigation_nodes(
            share, use_sim_time, LaunchConfiguration("autostart"), log_level,
            condition=UnlessCondition(use_composition), include_guard=False,
            collision_condition=standalone_collision,
            collision_disabled_condition=standalone_bypass,
        ),
        *composed_navigation_nodes(
            share, use_sim_time, LaunchConfiguration("autostart"), log_level,
            use_composition, launch_collision_monitor,
        ),
    ])
