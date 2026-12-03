from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, RegisterEventHandler, TimerAction
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    share = Path(get_package_share_directory("g1_grasp_alignment"))
    motion = LaunchConfiguration("enable_motion_output")
    profile = LaunchConfiguration("profile")
    duration = LaunchConfiguration("max_duration")
    primitives = LaunchConfiguration("max_primitives")
    allowed = LaunchConfiguration("allowed_primitive")
    controller = Node(
        package="g1_grasp_alignment", executable="grasp_alignment_node",
        name="g1_grasp_alignment", output="screen",
        parameters=[str(share / "config" / "grasp_profiles.yaml"), {
            "dry_run": False,
            "enable_motion_output": ParameterValue(motion, value_type=bool),
        }],
    )
    client = Node(
        package="g1_grasp_alignment", executable="grasp_align",
        name="g1_grasp_alignment_standalone_client", output="screen",
        arguments=["--profile", profile, "--max-duration", duration,
                   "--max-primitives", primitives, "--allowed-primitive", allowed],
        condition=None,
    )
    # Boolean CLI flag cannot be conditionally inserted cleanly; active backward
    # trials are intentionally performed with ros2 run instead of this launch.
    return LaunchDescription([
        DeclareLaunchArgument("enable_motion_output", default_value="false",
                              description="Explicit attended hardware gate"),
        DeclareLaunchArgument("profile", default_value="large_box_v1"),
        DeclareLaunchArgument("max_duration", default_value="30.0"),
        DeclareLaunchArgument("max_primitives", default_value="12"),
        DeclareLaunchArgument("allowed_primitive", default_value="auto"),
        controller,
        TimerAction(period=2.0, actions=[client]),
        RegisterEventHandler(OnProcessExit(
            target_action=client,
            on_exit=[EmitEvent(event=Shutdown(reason="standalone grasp alignment finished"))],
        )),
    ])
