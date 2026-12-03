"""Shared lock, preflight, standalone, and composed safety-chain helpers."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import subprocess

from ament_index_python.packages import get_package_share_directory
from launch.conditions import IfCondition
from launch.actions import OpaqueFunction
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode


_LOCK_FILE = None


def acquire_launch_lock(_context, *_args, **_kwargs):
    """Acquire the non-blocking profile lock and retain its fd for launch life."""

    global _LOCK_FILE
    uid = os.getuid()
    # Production uses /run/user/$UID. A test harness may explicitly provide a
    # writable equivalent without changing the production default.
    run_dir = Path(os.environ.get("G1_NAV_LOCK_DIR", f"/run/user/{uid}"))
    if not run_dir.is_dir():
        raise RuntimeError(f"required runtime lock directory is unavailable: {run_dir}")
    path = run_dir / "g1_navigation_profile.lock"
    lock_file = path.open("a+")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        lock_file.close()
        raise RuntimeError(f"another G1 navigation profile owns {path}") from exc
    _LOCK_FILE = lock_file
    return []


def preflight(_context, *_args, **_kwargs):
    """Reject alternate writers and contaminated overlays before nodes start."""

    forbidden = {"g1_write_node", "botbrain", "g1_pkg"}
    bad_prefixes = []
    for variable in ("AMENT_PREFIX_PATH", "CMAKE_PREFIX_PATH"):
        for value in os.environ.get(variable, "").split(os.pathsep):
            if any(token in value.lower() for token in ("botbrain", "g1_pkg")):
                bad_prefixes.append(f"{variable}={value}")
    if bad_prefixes:
        raise RuntimeError("contaminated ROS prefix: " + "; ".join(bad_prefixes))

    duplicate_names = {
        "g1_robot_interface", "g1_velocity_guard", "g1_cloud_filter",
        "g1_body_tf", "g1_localization_adapter", "collision_monitor",
    }
    found = []
    proc_root = Path("/proc")
    for entry in proc_root.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            executable = Path(os.readlink(entry / "exe")).name.lower()
            comm = (entry / "comm").read_text().strip().lower()
            command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                errors="ignore"
            ).strip()
        except (FileNotFoundError, PermissionError, OSError):
            continue
        identities = {executable, comm}
        if identities & forbidden or identities & duplicate_names:
            found.append(f"{executable}: {command[:240]}")
    if found:
        raise RuntimeError("alternate or duplicate motion process detected: " + " | ".join(found))

    # Before any first-party writer starts, the robot-side DDS endpoint must
    # already be visible on each Unitree request topic. This is read-only and
    # intentionally fails closed when the endpoint cannot be demonstrated.
    missing_topics = []
    for topic in (
        "/api/sport/request",
        "/api/motion_switcher/request",
        "/api/slam_operate/request",
    ):
        try:
            result = subprocess.run(
                [
                    "ros2", "topic", "info", topic, "-v", "--no-daemon",
                    "--spin-time", "2.0",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=5.0,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"DDS endpoint inventory failed for {topic}: {exc}") from exc
        details = (result.stdout + result.stderr).lower()
        if result.returncode != 0 or "subscription count: 0" in details:
            missing_topics.append(topic)
        if any(token in details for token in forbidden):
            raise RuntimeError(f"alternate writer appears on {topic}")
    if missing_topics:
        raise RuntimeError("Unitree DDS request endpoints are not demonstrated: " + ", ".join(missing_topics))
    return []


def preflight_actions():
    return [OpaqueFunction(function=acquire_launch_lock), OpaqueFunction(function=preflight)]


def interface_node(share, allow_state_changes, enable_velocity_commands, log_level, use_sim_time=None):
    from launch_ros.parameter_descriptions import ParameterValue

    overrides = {
        "allow_state_changes": ParameterValue(allow_state_changes, value_type=bool),
        "enable_velocity_commands": ParameterValue(
            enable_velocity_commands, value_type=bool
        ),
    }
    if use_sim_time is not None:
        overrides["use_sim_time"] = use_sim_time
    return Node(
        package="g1_robot_interface",
        executable="g1_robot_interface",
        name="g1_robot_interface",
        output="screen",
        parameters=[
            str(share / "config" / "robot_interface.yaml"),
            overrides,
        ],
        arguments=["--ros-args", "--log-level", log_level],
    )


def velocity_guard_node(
    share, mode, use_sim_time, log_level, condition=None, input_topic=None,
):
    from launch_ros.parameter_descriptions import ParameterValue

    safety_file = str(share / "config" / "safety.yaml")
    overrides = {
        "use_sim_time": use_sim_time,
        "mode": mode,
        "navigation_required_components": [
            "cloud_filter", "body_tf", "localization_adapter", "robot_interface"
        ],
        "alignment_required_components": [
            "cloud_filter", "body_tf", "robot_interface"
        ],
    }
    if input_topic is not None:
        overrides["input_topic"] = ParameterValue(input_topic, value_type=str)
    return Node(
        package="g1_nav_safety", executable="g1_velocity_guard", name="g1_velocity_guard",
        output="screen", parameters=[safety_file, overrides], condition=condition,
        arguments=["--ros-args", "--log-level", log_level],
    )


def velocity_mux_node(share, use_sim_time, log_level, condition=None):
    return Node(
        package="g1_nav_safety", executable="g1_velocity_mux", name="g1_velocity_mux",
        output="screen", parameters=[
            str(share / "config" / "safety.yaml"), {"use_sim_time": use_sim_time}
        ], condition=condition,
        arguments=["--ros-args", "--log-level", log_level],
    )


def safety_nodes(
    share, mode, use_sim_time, log_level, include_guard=True, condition=None,
):
    safety_file = str(share / "config" / "safety.yaml")
    nodes = [
        Node(
            package="g1_nav_safety", executable="g1_body_tf", name="g1_body_tf",
            output="screen", parameters=[safety_file, {"use_sim_time": use_sim_time}],
            condition=condition,
            arguments=["--ros-args", "--log-level", log_level],
        ),
        Node(
            package="g1_nav_safety", executable="g1_cloud_filter", name="g1_cloud_filter",
            output="screen", parameters=[safety_file, {"use_sim_time": use_sim_time}],
            condition=condition,
            arguments=["--ros-args", "--log-level", log_level],
        ),
    ]
    if include_guard:
        nodes.append(velocity_guard_node(share, mode, use_sim_time, log_level, condition))
    if mode == "navigation":
        nodes.append(
            Node(
                package="g1_nav_safety", executable="g1_localization_adapter",
                name="g1_localization_adapter", output="screen",
                parameters=[safety_file, {"use_sim_time": use_sim_time}],
                condition=condition,
                arguments=["--ros-args", "--log-level", log_level],
            )
        )
    return nodes


def velocity_control_nodes(share, use_sim_time, autostart, log_level):
    from launch_ros.descriptions import ParameterFile
    from nav2_common.launch import RewrittenYaml

    nav_params = ParameterFile(
        RewrittenYaml(
            source_file=str(share / "config" / "nav2.yaml"),
            root_key="", param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
        ), allow_substs=True,
    )
    collision_params = ParameterFile(
        RewrittenYaml(
            source_file=str(share / "config" / "collision_monitor.yaml"),
            root_key="", param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
        ), allow_substs=True,
    )
    return [
        velocity_mux_node(share, use_sim_time, log_level),
        *safety_nodes(share, "manual", use_sim_time, log_level),
        Node(
            package="nav2_velocity_smoother", executable="velocity_smoother",
            name="velocity_smoother", output="screen", parameters=[nav_params],
            remappings=[("cmd_vel", "/cmd_vel_nav"),
                        ("cmd_vel_smoothed", "/cmd_vel_nav_smoothed")],
            arguments=["--ros-args", "--log-level", log_level],
        ),
        Node(
            package="nav2_collision_monitor", executable="collision_monitor",
            name="collision_monitor", output="screen", parameters=[collision_params],
            arguments=["--ros-args", "--log-level", log_level],
        ),
        Node(
            package="nav2_lifecycle_manager", executable="lifecycle_manager",
            name="lifecycle_manager_velocity_control", output="screen",
            parameters=[
                {"use_sim_time": use_sim_time, "autostart": autostart,
                 "node_names": ["velocity_smoother", "collision_monitor"], "bond_timeout": 4.0}
            ],
            arguments=["--ros-args", "--log-level", log_level],
        ),
    ]


def navigation_nodes(
    share, use_sim_time, autostart, log_level, condition=None, include_guard=True,
    collision_condition=None, collision_disabled_condition=None,
):
    from launch_ros.descriptions import ParameterFile
    from nav2_common.launch import RewrittenYaml

    def configured(filename):
        return ParameterFile(
            RewrittenYaml(
                source_file=str(share / "config" / filename), root_key="",
                param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
            ), allow_substs=True,
        )

    nav_params = configured("nav2.yaml")
    collision_params = configured("collision_monitor.yaml")
    localization_params = ParameterFile(
        RewrittenYaml(
            source_file=str(share / "config" / "safety.yaml"), root_key="",
            param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
        ), allow_substs=True,
    )
    common = {"output": "screen", "respawn": False, "condition": condition,
              "arguments": ["--ros-args", "--log-level", log_level]}
    safe_bt = str(share / "behavior_trees" / "navigate_to_pose_replan.xml")
    disabled_bt = str(share / "behavior_trees" / "navigate_through_poses_disabled.xml")
    lifecycle_nodes = [
        "controller_server", "planner_server", "behavior_server",
        "bt_navigator", "velocity_smoother",
    ]
    collision_condition = collision_condition or condition
    nodes = [
        *safety_nodes(
            share, "navigation", use_sim_time, log_level, include_guard=include_guard,
            condition=condition,
        ),
        Node(package="nav2_controller", executable="controller_server", name="controller_server",
             parameters=[nav_params], remappings=[("cmd_vel", "/cmd_vel_nav")], **common),
        Node(package="nav2_planner", executable="planner_server", name="planner_server",
             parameters=[nav_params], **common),
        Node(package="nav2_behaviors", executable="behavior_server", name="behavior_server",
             parameters=[nav_params], remappings=[("cmd_vel", "/cmd_vel_nav")], **common),
        Node(package="nav2_bt_navigator", executable="bt_navigator", name="bt_navigator",
             parameters=[nav_params, {"default_nav_to_pose_bt_xml": safe_bt,
                                      "default_nav_through_poses_bt_xml": disabled_bt}], **common),
        Node(package="nav2_velocity_smoother", executable="velocity_smoother",
             name="velocity_smoother", parameters=[nav_params],
             remappings=[("cmd_vel", "/cmd_vel_nav"),
                         ("cmd_vel_smoothed", "/cmd_vel_nav_smoothed")], **common),
        Node(package="nav2_collision_monitor", executable="collision_monitor",
             name="collision_monitor", parameters=[collision_params],
             output="screen", respawn=False, condition=collision_condition,
             arguments=["--ros-args", "--log-level", log_level]),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager",
             name="lifecycle_manager_navigation", output="screen",
             condition=collision_condition,
             parameters=[{"use_sim_time": use_sim_time, "autostart": autostart,
                          "node_names": lifecycle_nodes + ["collision_monitor"],
                          "bond_timeout": 4.0}],
             arguments=["--ros-args", "--log-level", log_level]),
    ]
    if collision_disabled_condition is not None:
        nodes.append(
            Node(
                package="nav2_lifecycle_manager", executable="lifecycle_manager",
                name="lifecycle_manager_navigation", output="screen",
                condition=collision_disabled_condition,
                parameters=[{
                    "use_sim_time": use_sim_time, "autostart": autostart,
                    "node_names": lifecycle_nodes, "bond_timeout": 4.0,
                }],
                arguments=["--ros-args", "--log-level", log_level],
            )
        )
    return nodes


def composed_navigation_nodes(
    share, use_sim_time, autostart, log_level, use_composition,
    launch_collision_monitor,
):
    """Compose the data plane and Nav2 while retaining the command gate outside."""

    from launch.conditions import IfCondition, UnlessCondition
    from launch.substitutions import IfElseSubstitution
    from launch_ros.descriptions import ParameterFile
    from nav2_common.launch import RewrittenYaml

    def configured(filename):
        return ParameterFile(
            RewrittenYaml(
                source_file=str(share / "config" / filename), root_key="",
                param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
            ), allow_substs=True,
        )

    nav_params = configured("nav2.yaml")
    collision_params = configured("collision_monitor.yaml")
    safety_file = str(share / "config" / "safety.yaml")
    localization_params = ParameterFile(
        RewrittenYaml(
            source_file=safety_file, root_key="",
            param_rewrites={"use_sim_time": use_sim_time}, convert_types=True,
        ), allow_substs=True,
    )
    safe_bt = str(share / "behavior_trees" / "navigate_to_pose_replan.xml")
    disabled_bt = str(share / "behavior_trees" / "navigate_through_poses_disabled.xml")
    lifecycle_nodes = [
        "controller_server", "planner_server", "behavior_server",
        "bt_navigator", "velocity_smoother",
    ]
    intra_process = [{"use_intra_process_comms": True}]
    components = [
        ComposableNode(
            package="g1_nav_safety", plugin="CloudFilterNode", name="g1_cloud_filter",
            parameters=[safety_file, {"use_sim_time": use_sim_time}],
            extra_arguments=intra_process,
        ),
        ComposableNode(
            package="g1_nav_safety", plugin="BodyTfNode", name="g1_body_tf",
            parameters=[safety_file, {"use_sim_time": use_sim_time}],
        ),
        ComposableNode(
            package="g1_nav_safety", plugin="LocalizationAdapterNode",
            name="g1_localization_adapter", parameters=[localization_params],
            extra_arguments=intra_process,
        ),
        ComposableNode(
            package="nav2_controller", plugin="nav2_controller::ControllerServer",
            name="controller_server", parameters=[nav_params],
            remappings=[("cmd_vel", "/cmd_vel_nav")],
        ),
        ComposableNode(
            package="nav2_planner", plugin="nav2_planner::PlannerServer",
            name="planner_server", parameters=[nav_params],
        ),
        ComposableNode(
            package="nav2_behaviors", plugin="behavior_server::BehaviorServer",
            name="behavior_server", parameters=[nav_params],
            remappings=[("cmd_vel", "/cmd_vel_nav")],
        ),
        ComposableNode(
            package="nav2_bt_navigator", plugin="nav2_bt_navigator::BtNavigator",
            name="bt_navigator", parameters=[
                nav_params,
                {"default_nav_to_pose_bt_xml": safe_bt,
                 "default_nav_through_poses_bt_xml": disabled_bt},
            ],
        ),
        ComposableNode(
            package="nav2_velocity_smoother",
            plugin="nav2_velocity_smoother::VelocitySmoother",
            name="velocity_smoother", parameters=[nav_params],
            remappings=[("cmd_vel", "/cmd_vel_nav"),
                        ("cmd_vel_smoothed", "/cmd_vel_nav_smoothed")],
        ),
        ComposableNode(
            package="nav2_collision_monitor",
            plugin="nav2_collision_monitor::CollisionMonitor",
            name="collision_monitor", parameters=[collision_params],
            condition=IfCondition(launch_collision_monitor),
        ),
        ComposableNode(
            package="nav2_lifecycle_manager",
            plugin="nav2_lifecycle_manager::LifecycleManager",
            name="lifecycle_manager_navigation",
            parameters=[{
                "use_sim_time": use_sim_time,
                "autostart": autostart,
                "node_names": lifecycle_nodes + ["collision_monitor"],
                "bond_timeout": 4.0,
            }],
            condition=IfCondition(launch_collision_monitor),
        ),
        ComposableNode(
            package="nav2_lifecycle_manager",
            plugin="nav2_lifecycle_manager::LifecycleManager",
            name="lifecycle_manager_navigation",
            parameters=[{
                "use_sim_time": use_sim_time,
                "autostart": autostart,
                "node_names": lifecycle_nodes,
                "bond_timeout": 4.0,
            }],
            condition=UnlessCondition(launch_collision_monitor),
        ),
    ]
    guard_input = IfElseSubstitution(
        launch_collision_monitor,
        if_value="/cmd_vel_collision_filtered",
        else_value="/cmd_vel_selected",
    )
    return [
        velocity_mux_node(share, use_sim_time, log_level),
        velocity_guard_node(
            share, "navigation", use_sim_time, log_level,
            input_topic=guard_input,
        ),
        ComposableNodeContainer(
            name="g1_nav_container",
            namespace="",
            package="rclcpp_components",
            executable="component_container_mt",
            composable_node_descriptions=components,
            # ControllerServer creates local_costmap as an internal child node.
            # On Humble, a component load request only carries parameters that
            # match the component name, so the separate local_costmap section
            # would otherwise be discarded and Nav2 would use its base_link
            # default.  Giving the complete file to the container preserves it
            # as a process-wide ROS argument inherited by internal child nodes.
            parameters=[nav_params],
            output="screen",
            condition=IfCondition(use_composition),
            arguments=["--ros-args", "--log-level", log_level],
        ),
    ]
