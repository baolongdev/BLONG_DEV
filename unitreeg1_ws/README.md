# Unitree G1 guarded navigation

This ROS 2 Humble workspace provides a fail-closed Nav2 command chain for a
Unitree G1. It connects the robot's onboard odometry, Mid-360 LiDAR, SLAM, and
high-level Unitree RPC endpoints to a rotate-then-forward Nav2 profile.

The project is still in attended commissioning. Velocity forwarding defaults
to disabled, Nav2 lifecycle autostart defaults to disabled, and no launch file
automatically changes the robot FSM, takes motion ownership, starts SLAM, or
sends a goal.

Current non-motion validation has demonstrated planning, MPPI output,
Collision Monitor filtering, final guarded zero output, and absence of Unitree
API-7105 calls while forwarding is disabled. Hardware H4/H5 calibration is not
complete. Composed Nav2 also currently has a shutdown fault after activated
operation, and MPPI timing still requires profiling before motion trials.

## Navigation goal retries

Normal dashboard goals now explicitly select `navigate_to_pose_replan.xml`.
A planning or tracking failure stops the controller, waits one second, and
recomputes a path to the same goal, with at most three retries. Persistent
obstructions still return failure. The tree does not clear obstacles, back up,
or spin. Explicit caller-supplied trees, including box alignment, retain their
own behavior. `navigate_to_pose_safe.xml` remains available for immediate
failure without retries.

The managed goal helper selects the new XML for each ordinary goal so an
already-running navigator can load it without restarting the robot interface.
The non-motion C++ tests load Humble's real BT control plugins and replace
planning/motion actions with fakes to check transient failure, the retry bound,
and cancellation during the wait.

Nav2 lateral command limits are asymmetric for the current attended trials:
`+Y` (left) is capped at 0.18 m/s and `-Y` (right) at 0.05 m/s by the velocity
smoother. Lateral acceleration/deceleration are 0.30 m/s². These are command
limits for navigation, not individual leg torque or joint-zero calibration.

Payload-specific slow limits were rolled back after attended carrying trials
failed to make progress. Robot and carrying profiles both restore the normal
limits above (forward/reverse 0.40 m/s, yaw 0.80 rad/s); payload geometry and
LiDAR self-filtering remain separate. Profile application waits for the runtime
nodes to activate before updating dynamic limits.

Velocity RPCs use the SDK Move default of 1 s command duration. The bridge
checks command freshness at 10 Hz but suppresses small command jitter at the
RPC boundary: meaningful nonzero updates are spaced by at least 0.25 s, with
a 0.60 s finite-lease refresh. Full zero commands bypass this pacing. The bridge keeps its independent 0.25 s input watchdog and explicit
zero/stop latch. If the bridge process fails, the firmware may retain the last
command for up to 1 s; this duration change still needs a physical carrying trial.

Normal navigation checks the current position and heading together before
success (5 cm XY, 0.12 rad yaw); box alignment retains its separate 1 cm
checker. The velocity mux observes NavigateToPose status and blocks navigation
output after success, cancellation or failure, including delayed smoother
commands. A newer active goal is required to reopen that source. Direct
alignment commands retain their independent mux source.

## Architecture

The launch profile owns one ROS command path and rejects duplicate local
writers before startup.

```text
Unitree sensors and SLAM
  /dog_odom --------------------+--> g1_body_tf --> odom/body/LiDAR TF
                               |
  /unitree/slam_mapping/odom ---+--> g1_localization_adapter
                                      |--> /odom
                                      `--> map -> odom TF

  /utlidar/cloud_livox_mid360 ------> g1_cloud_filter
                                      `--> /g1/safety/livox_points
                                           (base_footprint coordinates)

Goal and command path
  /goal_pose
      -> BT Navigator
      -> Smac State Lattice global planner
         (5 cm DIFF lattice: forward, curves, in-place yaw; no reverse expansion)
      -> oriented path (x, y, yaw)
      -> MPPI Omni tracker (vx, vy, wz)
      -> /cmd_vel_nav
      -> Velocity Smoother
      -> /cmd_vel_smoothed
      -> [optional Collision Monitor]
      -> /cmd_vel_collision_filtered (monitor enabled)
         or direct guard input (monitor disabled)
      -> g1_velocity_guard
      -> /cmd_vel_safe
      -> g1_robot_interface
      -> Unitree sport API 7105
```

`g1_robot_interface` and `g1_velocity_guard` remain separate processes. With
composition enabled, sensor normalization, localization, Nav2 servers,
costmaps, Velocity Smoother, Collision Monitor, and Lifecycle Manager share the
multithreaded `g1_nav_container`.

`robot_nav.launch.py` defaults `launch_collision_monitor:=false`. In this
commissioning bypass, Collision Monitor is not created or lifecycle-managed and
`g1_velocity_guard` consumes `/cmd_vel_smoothed` directly. Set
`launch_collision_monitor:=true` to restore the protective-stop stage and route
the guard through `/cmd_vel_collision_filtered`. The guard remains active in
both modes; bypassing Collision Monitor does not make the current self-filtered
geometry safe for unrestricted hardware operation.

The navigation TF tree is:

```text
map -> odom -> base_footprint -> robot_center -> livox_frame
```

`g1_localization_adapter` publishes the guarded `map -> odom` transform by
default. Launch files do not expose a switch for it. To disable that transform,
edit `g1_localization_adapter.ros__parameters.publish_tf` in
`src/g1_nav_bringup/config/safety.yaml` and rebuild `g1_nav_bringup`.

## Workspace packages

### Custom packages

| Package | Responsibility |
|---|---|
| `g1_nav_interfaces` | Defines the safety heartbeat and the typed robot-control, SLAM, map, and stop services shared by the workspace. |
| `g1_robot_interface` | Is the sole first-party Unitree state-changing and velocity-RPC authority. It verifies owner/FSM state, exposes explicit transition and SLAM services, bounds fresh velocity commands, maintains watchdog/stop latches, and publishes interface health. |
| `g1_nav_safety` | Contains the cloud filter, body TF publisher, localization adapter, final velocity guard, health ledger, and versioned geometry contracts. The active `forward_sector_v1` filter removes returns in a configurable forward annular sector in `base_footprint`; the guard health-gates and bounds holonomic `vx`, `vy`, and `wz` commands. |

The current commissioning experiment uses a 0.30 m Nav2 footprint, a forward LiDAR sector spanning 0.0–0.50 m and -π/2–+π/2 azimuth, and a 0.35 m Collision Monitor circle. Rear points are preserved. Forward obstacles inside the 0.50 m mask are removed before either costmaps or Collision Monitor see them, so this is not a validated collision-safety envelope. Tune the four `self_mask_*` sector parameters in `config/safety.yaml` and restart the launch. For a protected deployment, derive the self-filter from measured robot/box geometry or use independent sensing that covers every filtered region.
| `g1_nav_bringup` | Owns supported launch profiles, the process lock and writer preflight, behavior trees, Nav2 integration, CycloneDDS settings, and commissioning configuration. |
| `g1_nav_tools` | Provides read-only graph inspection and the attended stepping/calibration probe. The stepping probe refuses an unready robot, requires confirmation for every repetition, records odometry/SLAM/TF/health evidence, and always runs its stop cleanup path. |
| `unitree_api` | Vendors Unitree's generic high-level RPC request/response envelopes. API identifiers such as FSM, SLAM, and sport velocity operations are carried inside these messages on `/api/*/request` and `/api/*/response`. |
| `unitree_hg` | Vendors G1 humanoid data-plane message definitions: motor, IMU, battery, hand, pressure, low-state, and sport-mode state. This navigation stack currently consumes `SportModeState`; it does not publish low-level joint commands. |

`unitree_api` describes how a high-level Unitree RPC is transported, while
`unitree_hg` describes G1-specific robot state and low-level payload layouts.
They are complementary rather than alternative client libraries.

### Nav2 packages in this profile

| Nav2 package | Role in this workspace |
|---|---|
| `nav2_bt_navigator` | Accepts NavigateToPose goals and runs the reduced commissioning behavior tree. It replans at a controlled rate and follows the resulting path. NavigateThroughPoses is deliberately rejected. |
| `nav2_planner` + `nav2_smac_planner` | Hosts Smac State Lattice with a custom 5 cm, 0.40 m-radius DIFF lattice. It produces orientation-aware forward/curve/in-place-yaw paths, permits unknown traversal, and disables reverse graph expansion. The Unitree `/global_map` OccupancyGrid is not in the active costmap path. |
| `nav2_controller` + `nav2_mppi_controller` | Direct Omni MPPI tracks the oriented lattice path and commands `vx`, `vy`, and `wz`. Lateral authority remains available for gait-drift correction and local avoidance; negative `vx` is allowed locally but discouraged by forward-preference critics. Final command limits are applied downstream. |
| `nav2_costmap_2d` | Supplies local and global rolling costmaps. Both consume the trusted, base-frame LiDAR cloud and use a shared explicit robot footprint, obstacle layer, clearing, and inflation. |
| `nav2_velocity_smoother` | Converts controller output into a rate-controlled command stream before collision checking. Its final acceleration/deceleration values remain subject to hardware calibration. |
| `nav2_collision_monitor` | Applies the independent protective stop zone to the trusted point cloud. It can replace an otherwise valid smoothed command with zero before the final guard. |
| `nav2_behaviors` | Hosts only the non-motion Wait behavior. Wait is retained because a future tree can safely pause for transient localization, planning, or obstacle conditions without commanding recovery motion. Automatic spin, backup, or other recovery motion remains intentionally unavailable. |
| `nav2_lifecycle_manager` | Configures, activates, pauses, resets, and shuts down the managed Nav2 servers as one ordered group. Autostart remains false for attended readiness checks. |
| `nav2_common` | Provides the launch-time parameter rewriting used to apply common runtime settings such as ROS time consistently. |

## Supported launch profiles

Load the robot-network environment first:

```bash
source scripts/env.sh
```

The attended navigation profile is:

```bash
ros2 launch g1_nav_bringup robot_nav.launch.py \
  allow_state_changes:=true \
  enable_velocity_commands:=false \
  autostart:=false
```

Important launch behavior:

- `allow_state_changes` permits explicit service calls but performs none itself.
- `enable_velocity_commands=false` keeps the robot bridge disabled and causes
  `/cmd_vel_safe` to remain zero even if Nav2 produces valid commands.
- `autostart=false` leaves Nav2 lifecycle nodes inactive until explicitly
  started.
- `use_composition=true` is the default; `false` starts standalone processes as
  a diagnostic fallback.

The attended manual command-chain profile is `robot_manual.launch.py`.
`robot_interface.launch.py` starts only the guarded Unitree interface, and
`inspection.launch.py` runs the read-only graph inspector.

## Stationary bringup and inspection

After launching with velocity forwarding disabled, start SLAM explicitly if a
new mapping session is required:

```bash
ros2 service call /g1/robot/start_mapping \
  g1_nav_interfaces/srv/SlamTrigger '{}'
```

Verify localization before activating Nav2:

```bash
ros2 run tf2_ros tf2_echo map base_footprint
ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'
```

Activate the managed Nav2 group:

```bash
ros2 service call /lifecycle_manager_navigation/manage_nodes \
  nav2_msgs/srv/ManageLifecycleNodes '{command: 0}'
```

Inspect each command boundary in separate terminals:

```bash
ros2 topic echo /cmd_vel_nav
ros2 topic echo /cmd_vel_smoothed
ros2 topic echo /cmd_vel_collision_filtered
ros2 topic echo /cmd_vel_safe
```

With forwarding disabled, the first three topics show controller, smoothing,
and collision behavior; `/cmd_vel_safe` must stay zero. Pause managed nodes with
command `1` before shutting down the launch.

## Build and test

```bash
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-select \
  unitree_api unitree_hg g1_nav_interfaces g1_robot_interface \
  g1_nav_safety g1_nav_tools g1_nav_bringup
source install/setup.bash

# Prevent incompatible globally installed pytest plugins from auto-loading.
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 colcon test \
  --return-code-on-test-failure --packages-select \
  unitree_api unitree_hg g1_nav_interfaces g1_robot_interface \
  g1_nav_safety g1_nav_tools g1_nav_bringup
colcon test-result --all --verbose
```

## Commissioning tools

`g1_graph_inspector` is a Python diagnostic that records topics, services, and
actions after a fixed observation interval. Non-empty configured lists restrict
the corresponding section and retain missing expected names with
`"present": false`; an empty list reports every discovered endpoint. It does
not command the robot.

`stepping_probe` is intentionally an attended executable for later hardware
calibration. Do not run it until writer ownership, geometry, stop behavior, and
the robot control state have passed their preceding gates.

## Known limitations

- Hardware velocity, acceleration, deceleration, deadband, delay, and physical
  stopping distance are not yet accepted calibration results.
- Rare LiDAR points can conservatively pulse Collision Monitor during a
  stationary goal; external-obstacle boundary evidence is still required.
- MPPI has shown missed 10 Hz periods during prolonged stationary goal retries
  and needs Jetson profiling/tuning.
- The activated composed container can exit with `-11` after lifecycle cleanup;
  use the standalone fallback only for diagnosis until teardown is corrected.
- This workspace is an attended commissioning system, not a safety-certified
  controller.
