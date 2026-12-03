import ast
import json
import math
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return yaml.safe_load((ROOT / "config" / name).read_text())


def test_phase3_g1_footprint_and_protective_zone_are_explicit():
    config = load("collision_monitor.yaml")
    protective = config["collision_monitor"]["ros__parameters"]["ProtectiveStop"]
    cloud_filter = load("safety.yaml")["g1_cloud_filter"]["ros__parameters"]
    assert protective["type"] == "circle"
    assert protective["radius"] == 0.35
    assert cloud_filter["footprint_topic"] == "/local_costmap/footprint"
    assert cloud_filter["self_mask_padding_m"] == 0.01
    nav = load("nav2.yaml")
    local = nav["local_costmap"]["local_costmap"]["ros__parameters"]["footprint"]
    global_ = nav["global_costmap"]["global_costmap"]["ros__parameters"]["footprint"]
    local_inflation = nav["local_costmap"]["local_costmap"]["ros__parameters"]["inflation_layer"]
    global_inflation = nav["global_costmap"]["global_costmap"]["ros__parameters"]["inflation_layer"]
    assert local == global_
    for name in ("local_costmap", "global_costmap"):
        assert nav[name][name]["ros__parameters"]["footprint_padding"] == 0.0
    for inflation in (local_inflation, global_inflation):
        assert inflation["plugin"] == "g1_nav_collision::HardInflationLayer"
        assert inflation["enabled"] is False
        assert inflation["inflation_radius"] == 0.0
        assert inflation["cost_scaling_factor"] == 20.0
        assert inflation["minimum_cost"] == 200
    expected = [
        [0.25, 0.275],
        [-0.25, 0.275],
        [-0.25, -0.275],
        [0.25, -0.275],
    ]
    assert yaml.safe_load(local) == expected
    assert cloud_filter["self_mask_footprint"] == [
        coordinate for point in expected for coordinate in point
    ]
    assert nav["controller_server"]["ros__parameters"]["FollowPath"][
        "CostCritic"
    ]["consider_footprint"] is True


def test_phase5_direct_holonomic_mppi_tracks_oriented_lattice_path():
    config = load("nav2.yaml")
    controller = config["controller_server"]["ros__parameters"]["FollowPath"]
    assert controller["plugin"] == "nav2_mppi_controller::MPPIController"
    assert "primary_controller" not in controller
    assert "closed_loop" not in controller
    assert controller["motion_model"] == "Omni"
    assert controller["vx_min"] < 0.0
    assert controller["vy_max"] > 0.0
    assert controller["vy_std"] > 0.0
    assert controller["wz_std"] == 0.40
    assert "vy_min" not in controller
    assert controller["visualize"] is False
    assert controller["model_dt"] == 0.1
    assert controller["time_steps"] * controller["model_dt"] == 2.0
    assert "PathAngleCritic" in controller["critics"]
    # A reverse-capable lattice must not fight controller heading preferences.
    assert controller["PathAngleCritic"]["forward_preference"] is False
    assert controller["PreferForwardCritic"]["enabled"] is False
    assert controller["vx_max"] == 0.40
    assert controller["vx_max"] == config["velocity_smoother"]["ros__parameters"]["max_velocity"][0]
    safety = load("safety.yaml")["g1_velocity_guard"]["ros__parameters"]
    robot = load("robot_interface.yaml")["g1_robot_interface"]["ros__parameters"]
    assert controller["vx_max"] == safety["max_velocity_x"] == robot["max_velocity_x"]
    assert controller["vy_max"] == safety["max_velocity_y"] == robot["max_velocity_y"]
    assert "localization_adapter" in safety["navigation_required_components"]
    assert "localization_adapter" not in safety["alignment_required_components"]
    assert set(safety["alignment_required_components"]) == {
        "cloud_filter", "body_tf", "robot_interface"
    }
    assert safety["mux_state_topic"] == "/g1/velocity_mux/state"
    assert controller["PathAlignCritic"]["use_path_orientations"] is True
    assert controller["PathAlignCritic"]["offset_from_furthest"] == 8
    assert controller["PathAlignCritic"]["cost_weight"] == 8.0
    assert controller["PathFollowCritic"]["threshold_to_consider"] == 0.7
    assert controller["PathAngleCritic"]["cost_weight"] == 2.5
    assert controller["GoalCritic"]["threshold_to_consider"] == 0.7
    assert controller["GoalAngleCritic"]["threshold_to_consider"] == 0.5
    assert "VelocityDeadbandCritic" not in controller["critics"]
    assert "acc_lim_x" not in controller
    assert "decel_lim_x" not in controller


def test_phase5_omni_lattice_allows_planning_into_unknown_space():
    config = load("nav2.yaml")
    global_map = config["global_costmap"]["global_costmap"]["ros__parameters"]
    planner_server = config["planner_server"]["ros__parameters"]
    assert planner_server["planner_plugins"] == ["GridBased", "AlignmentGrid"]
    planner = planner_server["GridBased"]
    assert planner["plugin"] == "nav2_smac_planner/SmacPlannerLattice"
    assert planner["allow_reverse_expansion"] is False
    assert planner["smooth_path"] is False
    assert global_map["track_unknown_space"] is True
    assert planner["allow_unknown"] is True
    assert global_map["plugins"] == ["obstacle_layer", "inflation_layer"]
    assert "static_layer" not in global_map
    assert planner["lattice_filepath"].endswith("/g1_omni_5cm.json")
    assert planner["analytic_expansion_max_length"] <= 0.10
    lattice = json.loads((ROOT / "lattices" / "g1_omni_5cm.json").read_text())
    metadata = lattice["lattice_metadata"]
    assert metadata["motion_model"] == "omni"
    assert metadata["grid_resolution"] == global_map["resolution"] == 0.05
    assert metadata["turning_radius"] == 0.4
    assert metadata["num_of_headings"] == 16
    assert metadata["number_of_trajectories"] == len(lattice["primitives"])
    assert any(p["trajectory_length"] == 0.0 for p in lattice["primitives"])


def test_box_alignment_shares_compatible_omni_primitives():
    planner_server = load("nav2.yaml")["planner_server"]["ros__parameters"]
    assert planner_server["planner_plugins"] == ["GridBased", "AlignmentGrid"]
    alignment = planner_server["AlignmentGrid"]
    assert alignment["plugin"] == "nav2_smac_planner/SmacPlannerLattice"
    assert alignment["lattice_filepath"] == planner_server["GridBased"]["lattice_filepath"]
    assert alignment["smooth_path"] is False


def test_omni_primitives_reach_every_neighbor_without_a_heading_change():
    lattice = json.loads((ROOT / "lattices" / "g1_omni_5cm.json").read_text())
    metadata = lattice["lattice_metadata"]
    for heading in range(metadata["num_of_headings"]):
        moves = [p for p in lattice["primitives"] if
                 p["start_angle_index"] == heading and p["trajectory_length"] > 0]
        endpoints = set()
        for move in moves:
            assert move["end_angle_index"] == heading
            assert move["trajectory_length"] <= math.sqrt(2) * 0.05 + 1e-9
            for x, y, angle in move["poses"]:
                assert angle == metadata["heading_angles"][heading]
            x, y, _ = move["poses"][-1]
            endpoints.add((round(x / .05), round(y / .05)))
        assert endpoints == {(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y}


def test_phase5_package_dependencies_match_active_plugins():
    package = (ROOT / "package.xml").read_text()
    assert "<exec_depend>nav2_smac_planner</exec_depend>" in package
    assert "<exec_depend>nav2_mppi_controller</exec_depend>" in package
    assert "nav2_navfn_planner" not in package
    assert "nav2_rotation_shim_controller" not in package


def test_normal_navigation_selects_the_normal_goal_checker_explicitly():
    tree = (ROOT / "behavior_trees" / "navigate_to_pose_safe.xml").read_text()
    assert 'controller_id="FollowPath"' in tree
    assert 'goal_checker_id="goal_checker"' in tree
    import xml.etree.ElementTree as ET
    parsed = ET.fromstring(tree)
    assert not list(parsed.iter("BackUp"))
    assert not list(parsed.iter("RecoveryNode"))


def test_localization_accepts_mapping_and_saved_map_relocation_streams():
    localization = load("safety.yaml")["g1_localization_adapter"]["ros__parameters"]
    assert localization["slam_odom_topic"] == "/unitree/slam_mapping/odom"
    assert localization["slam_relocation_odom_topic"] == "/unitree/slam_relocation/odom"


def test_phase6_never_silently_uses_unmeasured_values():
    calibration = load("calibration.yaml")
    assert calibration["geometry_contract"] == "polygon_footprint_v1"
    if calibration["status"] != "accepted":
        assert all(value is None for value in calibration["measurements"].values())
        assert not calibration["report"]


def test_localization_tf_is_owned_only_by_safety_config():
    safety = load("safety.yaml")
    assert safety["g1_localization_adapter"]["ros__parameters"]["publish_tf"] is True
    launch_dir = ROOT / "launch"
    assert "publish_localization_tf" not in (launch_dir / "robot_nav.launch.py").read_text()
    assert "publish_localization_tf" not in (launch_dir / "common.py").read_text()
    legacy_launch = launch_dir / "navigation.launch.py"
    if legacy_launch.exists():
        assert "publish_localization_tf" not in legacy_launch.read_text()


def test_unused_path_smoother_is_not_in_the_navigation_path():
    assert "smoother_server" not in load("nav2.yaml")
    common = (ROOT / "launch" / "common.py").read_text()
    assert "nav2_smoother" not in common
    assert "smoother_server" not in common


def test_collision_monitor_launch_toggle_defaults_to_guarded_bypass():
    launch_text = (ROOT / "launch" / "robot_nav.launch.py").read_text()
    common = (ROOT / "launch" / "common.py").read_text()
    assert '"launch_collision_monitor", default_value="false"' in launch_text
    assert "IfElseSubstitution" in common
    assert 'else_value="/cmd_vel_selected"' in common
    assert 'if_value="/cmd_vel_collision_filtered"' in common
    assert 'executable="g1_velocity_mux"' in common
    assert '("cmd_vel_smoothed", "/cmd_vel_nav_smoothed")' in common
    # One declaration is for robot_manual and one is shared by both Nav2
    # composition branches. The standalone Nav2 list must not add a third.
    assert common.count("        velocity_mux_node(share, use_sim_time, log_level") == 2
    tree = ast.parse(common)
    helpers = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    for name in ("velocity_guard_node", "velocity_mux_node"):
        assert name in helpers
        assert any(isinstance(node, ast.Return) and node.value is not None
                   for node in ast.walk(helpers[name]))
    assert 'lifecycle_nodes + ["collision_monitor"]' in common


def test_dds_selection_survives_interface_name_changes_and_ignores_shared_daemon():
    dds = (ROOT / "config" / "cyclonedds_robot.xml").read_text()
    assert 'name="${G1_NAV_DDS_INTERFACE}"' in dds
    assert "NetworkInterface ip=" not in dds

    env_script = (ROOT.parents[1] / "scripts" / "env.sh").read_text()
    assert "G1_NAV_EXPECTED_DDS_ADDRESS" in env_script
    assert "ip -o -4 addr show up" in env_script

    common = (ROOT / "launch" / "common.py").read_text()
    assert '"--no-daemon"' in common
    assert '"--spin-time", "2.0"' in common


def test_robot_interface_and_safety_guard_share_geometry_contract():
    contract = load("calibration.yaml")["geometry_contract"]
    robot_interface = (
        ROOT.parent / "g1_robot_interface" / "src" / "robot_interface_node.cpp"
    ).read_text()
    assert f'kGeometryContractVersion[] = "{contract}"' in robot_interface
    assert "phase1_baseline_v0" not in robot_interface


def test_soft_obstacle_repulsion_keeps_severe_penalty_strength():
    critic = load("nav2.yaml")["controller_server"]["ros__parameters"]["FollowPath"]["CostCritic"]
    assert critic["enabled"] is True
    assert critic["consider_footprint"] is True
    assert critic["cost_power"] == 1
    # Original 4 x 300 and 4 x 1,000,000 penalties must retain their strength
    # while non-critical center-point costs receive 1/16 of the original weight.
    assert critic["cost_weight"] == 0.25
    assert critic["cost_weight"] * critic["critical_cost"] == 1200.0
    assert critic["cost_weight"] * critic["collision_cost"] == 4000000.0
    controller = load("nav2.yaml")["controller_server"]["ros__parameters"]["FollowPath"]
    assert "FootprintSafetyCritic" in controller["critics"]
    assert "CostCritic" not in controller["critics"]
    assert controller["FootprintSafetyCritic"]["enabled"] is True


def test_nav2_limits_rightward_velocity_and_smooths_lateral_reversals():
    smoother = load("nav2.yaml")["velocity_smoother"]["ros__parameters"]
    # The SDK bridge consumes standard ROS +Y=left, -Y=right commands.
    assert smoother["max_velocity"][1] == 0.18
    assert smoother["min_velocity"][1] == -0.05
    assert smoother["max_accel"][1] == 0.30
    assert smoother["max_decel"][1] == -0.30
    assert smoother["deadband_velocity"][1] == 0.0
    controller = load("nav2.yaml")["controller_server"]["ros__parameters"]["FollowPath"]
    assert controller["vy_max"] == smoother["max_velocity"][1]


def test_completed_goal_requires_current_position_and_blocks_command_tails():
    config = load("nav2.yaml")
    checker = config["controller_server"]["ros__parameters"]["goal_checker"]
    assert checker["stateful"] is False
    assert checker["xy_goal_tolerance"] == 0.05
    assert checker["yaw_goal_tolerance"] == 0.12
    alignment = config["controller_server"]["ros__parameters"]["alignment_goal_checker"]
    assert alignment["xy_goal_tolerance"] == 0.01
    mux = load("safety.yaml")["g1_velocity_mux"]["ros__parameters"]
    assert mux["navigation_goal_status_topic"] == "/navigate_to_pose/_action/status"
