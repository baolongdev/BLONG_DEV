# Unitree G1 ROS 2 Humble / Nav2 inspection and implementation plan

Status: pre-implementation plan  
Target: Unitree G1 onboard Jetson, Ubuntu 22.04, ROS 2 Humble  
Operator interface: RViz2 running on the robot desktop  
Implementation workspace: `unitreeg1_ws`  
Motion implementation is intentionally deferred until the read-only inspection gates pass.

## 1. Outcome

Build an entirely onboard ROS 2 navigation system in which:

- Unitree's SLAM service supplies map-relative localization and point clouds.
- A high-rate local odometry source supplies smooth motion feedback.
- Nav2 accepts a `map`-frame goal from RViz2 and owns the goal until completion,
  replacement, cancellation, timeout, or fault.
- Nav2 plans and continuously publishes body velocity commands `(vx, vy, wz)`.
- Nav2 Collision Monitor stops commands when filtered 3D points enter a
  cylindrical protective zone.
- A single Unitree bridge converts the final guarded `geometry_msgs/Twist` into
  repeated high-level Unitree `SetVelocity` requests.
- Loss of commands, localization, sensor data, RPC replies, or the bridge causes
  a zero-velocity stop while the robot remains in balanced FSM 500.
- RViz2 is an interface and visualizer, not part of the control loop. Closing
  RViz must not strand a velocity command or require a PC keepalive.

The physical Unitree remote remains the emergency stop. A software stop does
not replace it.

## 2. Verified facts and evidence

### Robot observations already confirmed

- `/goal_pose` is `geometry_msgs/msg/PoseStamped`, published by RViz with
  reliable, volatile QoS. It currently has no subscriber.
- Unitree SLAM odometry reports its pose in `map`, at approximately 10 Hz.
- Unitree publishes `/unitree/slam_mapping/points` and
  `/unitree/slam_mapping/odom` while mapping.
- Raw Livox topics are `/utlidar/cloud_livox_mid360` (`PointCloud2`, about
  10 Hz) and `/utlidar/imu_livox_mid360` (`Imu`, about 200 Hz).
- `/dog_odom` exists and is the leading candidate for high-rate local odometry.
- No useful `/tf` stream has yet been observed.
- Unitree's ordinary walking stop is zero velocity while remaining in balanced
  FSM 500. FSM 0 is zero torque and can cause a fall.
- Previous RPC failures included code 3104 (client API timeout) and failure to
  transition from FSM 4 to FSM 500.

### Repository findings

- `externals/unitree_sdk2` and `externals/unitree_sdk2_python` contain DDS
  schemas and standalone clients, but no Nav2 localization or TF broadcaster.
- G1 `unitree_hg/SportModeState` contains FSM/task state only; it is not a G1
  odometry message. The position-bearing `unitree_go/SportModeState` example is
  for Go2/B2 and must not be applied to G1.
- Unitree's Humble ROS example implements G1 locomotion entirely through ROS
  topics `/api/sport/request` and `/api/sport/response`. It does not need the
  standalone SDK library inside the ROS node.
- High-level velocity uses sport API 7105. Get/set FSM use 7001/7101.
- SDK APIs 7110/7111 switch to direct user joint control and back. API 7110 is
  **not** an enable switch for high-level Nav2 velocity. Nav2 must keep the
  Unitree internal balanced controller active and must not publish
  `rt/user_lowcmd`, `/lowcmd`, or equivalent low-level commands.
- The vendor ROS `BaseClient` creates a temporary response subscriber and waits
  for up to five seconds. This pattern is acceptable for an example invoked
  from a worker thread, but not for a periodic safety-critical motion bridge.

Relevant local references:

- `robot/docs/CONTROL_FSM.md`
- `robot/docs/ONBOARD_SLAM_GOAL_CONTROLLER_PLAN.md`
- `externals/unitree_ros2/example/src/include/g1/g1_loco_client.hpp`
- `externals/unitree_ros2/example/src/include/common/base_client.hpp`
- `externals/unitree_sdk2/include/unitree/robot/g1/loco/g1_loco_api.hpp`
- `externals/unitree_sdk2/example/g1/high_level/g1_userctrl_dds_example.cpp`

## 3. Decisions most expensive to reverse

### 3.1 Use stock Nav2 for navigation

Nav2 will own `NavigateToPose`, global planning, path following, progress and
goal checking, velocity smoothing, lifecycle, and collision monitoring. We
will not first build a competing custom waypoint controller.

Initial Humble choices:

- Planner: `nav2_navfn_planner/NavfnPlanner` with A* enabled.
- Controller: `dwb_core::DWBLocalPlanner`, configured as holonomic with nonzero
  `min_vel_y`, `max_vel_y`, `acc_lim_y`, and `decel_lim_y`.
- Goal checker: `nav2_controller::SimpleGoalChecker`.
- Progress checker: `nav2_controller::SimpleProgressChecker`.
- Velocity smoothing: `nav2_velocity_smoother`, initially open-loop until
  `/dog_odom` rate, latency, twist, and covariance are verified.
- Final protective filter: `nav2_collision_monitor` using PointCloud2 and a
  circular XY zone plus min/max height filtering (a 3D cylinder test).
- Recovery motions: disabled initially. A failed plan/controller aborts and
  stops; it does not automatically back up or spin a humanoid.

Humble plugin identifiers and parameter names will be taken from the installed
Humble packages, not copied from current Nav2 documentation. In particular:

- Humble NavFn uses `nav2_navfn_planner/NavfnPlanner`.
- Humble Collision Monitor uses `max_points`; Iron renamed it to `min_points`
  and changed the threshold meaning.
- Humble uses `geometry_msgs/msg/Twist` in this command chain, not stamped
  velocity messages.

### 3.2 Use Unitree ROS API topics, not two DDS stacks in one process

`g1_robot_interface` publishes `unitree_api/msg/Request` to
`/api/sport/request` and subscribe persistently to
`/api/sport/response`. This follows Unitree's official ROS 2 example and avoids
linking Unitree's bundled `ddsc/ddscxx` beside ROS Humble's RMW in the same
process.

The bridge will implement an asynchronous, correlation-ID-based RPC client:

- One persistent response subscription.
- One request publisher.
- A bounded table of pending calls keyed by `header.identity.id`.
- Monotonic deadlines and late-response rejection.
- At most one in-flight velocity request unless live inspection proves that
  pipelining is safe.
- Short configurable RPC deadline; no five-second block in a ROS callback.
- FSM queries and state transitions are serialized separately from velocity.
- RPC failure latches `FAULT`, stops refreshing nonzero commands, and attempts
  bounded zero commands. The firmware command duration remains the final
  expiration mechanism if RPC communication is lost.

Direct SDK2 integration remains a fallback only if the installed firmware's ROS
API topics cannot execute 7001/7101/7105 reliably.

### 3.3 Separate smooth local odometry from corrected map pose

The intended REP-105 TF tree is:

```text
map -> odom -> base_footprint -> base_link -> livox_frame
                                      `----> camera frames
```

Provisional source assignment:

- `/dog_odom`: smooth, high-rate `odom -> base` motion.
- `/unitree/slam_mapping/odom`: lower-rate corrected `map -> base` pose.

If inspection validates both sources and a common clock, the localization
adapter computes at each matched SLAM update:

```text
T_map_odom = T_map_base(slam) * inverse(T_odom_base(local))
```

It publishes:

- normalized high-rate `/odom` and TF `odom -> base_footprint`;
- corrected TF `map -> odom`;
- optionally dynamic `base_footprint -> base_link` for measured Z/roll/pitch;
- diagnostics for source age, timestamp skew, rejected samples, and correction
  magnitude.

It must pair poses at equivalent timestamps using a bounded odometry buffer and
interpolation/nearest-sample tolerance. Pairing latest receive values without a
skew limit is rejected.

This design is conditional. If `/dog_odom` is not smooth, lacks velocity, or
uses an incompatible pose origin, the alternatives are:

1. Fuse verified IMU/local odometry with `robot_localization`, then derive
   `map -> odom` from SLAM; or
2. Use SLAM pose directly for an initial low-speed controller and accept its
   10 Hz limitation while a proper local estimator is added.

An identity `map -> odom` is allowed only as a short inspection experiment. It
is not the production design unless logs prove the SLAM pose is continuous and
never corrected or relocated.

### 3.4 Use distinct command topics to prevent bypasses

The velocity path will be explicit:

```text
controller_server /cmd_vel_nav
        -> velocity_smoother /cmd_vel_smoothed
        -> collision_monitor /cmd_vel_safe
        -> g1_robot_interface
        -> /api/sport/request (7105)
```

Only `g1_robot_interface` will subscribe to `/cmd_vel_safe` after the velocity
bridge is commissioned. It does not subscribe
to generic `/cmd_vel`, preventing an unrelated teleop node from bypassing
Collision Monitor. Manual teleoperation, if added later, must go through an
explicit `twist_mux` before smoothing/collision monitoring.

### 3.5 Keep processes separate during commissioning

Use non-composed processes initially. A crash in RViz, costmaps, or the
localization adapter is easier to isolate and inspect, and the motion bridge
retains an independent command-age watchdog. Composition is a later
performance optimization after behavior is verified.

The legacy ZMQ high-level gateway must not run motion control concurrently with
the ROS bridge. There must be exactly one process capable of sport API 7105.

### 3.6 Preserve script behavior as ROS contracts, not wrappers

The new workspace does not invoke `robot/scripts/08_set_locomotion_fsm.py`,
`09_zero_torque.py`, or `12_slam_navigation.py`. Those scripts are ZMQ clients;
wrapping or shelling out to them would retain the PC/gateway dependency we are
removing. Their useful operations are reimplemented onboard against ROS API
topics, Nav2 actions, and typed services:

| Existing operation | New ROS 2 interface | Semantics |
|---|---|---|
| `08 --target stand` | `/g1/robot/prepare_stand` service | verified owner/FSM transition |
| `08 --target loco` | `/g1/robot/prepare_locomotion` service | verified transition to FSM 500 |
| `09_zero_torque.py` | guarded `/g1/robot/zero_torque` service | service call asserts support; never normal stop/reset |
| `12 start-mapping` | `/g1/robot/start_mapping` service | Unitree API 1801 |
| `12 status` | `/g1/navigation/state`, diagnostics, and get-state service | authoritative onboard state |
| `12 prepare` | `/g1/robot/prepare_locomotion` service | same service as `08 ... loco` |
| `12 go x y yaw` | `nav2_msgs/action/NavigateToPose` | RViz publishes `map` goal; action owns feedback/cancel/preemption |
| `12 save-map` | `/g1/robot/save_map` service | Unitree API 1802 with constrained path |
| `12 close-slam` | `/g1/robot/close_slam` service | Unitree API 1901 after stop |
| `12 stop` | `/g1/navigation/stop` service | cancel action, deactivate, zero/disarm |
| `12 navigation_keepalive` | removed | no remote lease; onboard watchdogs monitor actual producers |

Do not add a `go` service merely to mimic the CLI. Navigation is a long-running,
cancelable operation with feedback and belongs in a ROS action. RViz's
`/goal_pose` subscription is an adapter into the same Nav2 action path.

## 4. Proposed workspace

```text
unitreeg1_ws/
├── docs/
│   └── ROS2_NAV2_INSPECTION_AND_IMPLEMENTATION_PLAN.md
├── src/
│   ├── g1_nav_interfaces/
│   │   ├── srv/PrepareLocomotion.srv
│   │   ├── srv/PrepareStand.srv
│   │   ├── srv/StopMotion.srv
│   │   ├── srv/SlamTrigger.srv
│   │   ├── srv/SaveMap.srv
│   │   ├── srv/LoadMap.srv
│   │   ├── srv/ZeroTorque.srv
│   │   ├── srv/GetControlState.srv
│   │   └── srv/GetNavigationState.srv
│   ├── g1_description/
│   │   ├── urdf/g1_navigation.urdf.xacro
│   │   ├── config/
│   │   └── launch/description.launch.py
│   ├── g1_localization/
│   │   ├── src/localization_adapter.cpp
│   │   ├── config/localization.yaml
│   │   └── launch/localization.launch.py
│   ├── g1_robot_interface/
│   │   ├── g1_robot_interface/rpc.py
│   │   ├── g1_robot_interface/model.py
│   │   └── g1_robot_interface/node.py
│   ├── g1_nav_supervisor/
│   │   ├── src/navigation_supervisor.cpp
│   │   ├── config/supervisor.yaml
│   │   └── launch/supervisor.launch.py
│   ├── g1_nav_bringup/
│   │   ├── config/nav2.yaml
│   │   ├── config/robot_interface.yaml
│   │   ├── config/cyclonedds.xml
│   │   ├── behavior_trees/navigate_to_pose_safe.xml
│   │   ├── launch/inspection.launch.py
│   │   ├── launch/robot_interface.launch.py
│   │   ├── launch/navigation.launch.py
│   │   ├── launch/rviz.launch.py
│   │   ├── launch/mapping.launch.py
│   │   └── launch/robot.launch.py
│   └── g1_nav_tools/
│       ├── scripts/inspect_robot_graph.py
│       ├── scripts/validate_localization.py
│       └── config/inspection_topics.yaml
├── build/                  # ignored
├── install/                # ignored
└── log/                    # ignored
```

Do not copy all of `unitree_ros2/example` into the workspace. Depend on its
message packages (`unitree_api`, `unitree_hg`, and only where necessary
`unitree_go`) and adapt the small relevant API client code with tests.

Planned service schemas are deliberately small and transport-neutral:

```text
# PrepareStand.srv and PrepareLocomotion.srv
---
bool success
int32 error_code
int32 resulting_fsm
int32[] transitions
string message

# SlamTrigger.srv (used by start_mapping and close endpoints)
---
bool success
int32 error_code
string message

# SaveMap.srv
string filename                 # basename only, not an arbitrary path
---
bool success
int32 error_code
string resolved_path
string message

# LoadMap.srv
string filename
geometry_msgs/Pose initial_pose
---
bool success
int32 error_code
string resolved_path
string message

# ZeroTorque.srv
---
bool success
int32 error_code
int32 resulting_fsm
int32[] transitions
string message

# GetControlState.srv
---
bool ready
bool armed
int32 fsm_id
string owner
string bridge_state
float64 command_age_s           # -1 when no command has been received
int32 last_rpc_code
string fault

# GetNavigationState.srv
---
string state
bool goal_active
geometry_msgs/PoseStamped goal
float64 distance_remaining_m    # -1 when unavailable
float64 navigation_time_s       # -1 when unavailable
string reason
```

## 5. Node contracts

### 5.1 `g1_localization/localization_adapter`

Inputs, names remappable in YAML:

| Logical input | Initial source | Type |
|---|---|---|
| local odometry | `/dog_odom` | `nav_msgs/msg/Odometry` |
| SLAM map pose | `/unitree/slam_mapping/odom` | `nav_msgs/msg/Odometry` |

Outputs:

| Output | Type | Contract |
|---|---|---|
| `/odom` | `nav_msgs/msg/Odometry` | high-rate, smooth, `odom` parent |
| `/tf` | `tf2_msgs/msg/TFMessage` | `map->odom`, `odom->base_footprint`, optional body transform |
| `/diagnostics` | `diagnostic_msgs/msg/DiagnosticArray` | age, rate, skew, correction, validity |

Invariants:

- Exactly one TF authority per parent/child edge.
- Quaternion normalized; all values finite.
- Timestamps monotonic per source.
- No TF is published until frame semantics and time pairing are valid.
- A stale local source invalidates local control; a stale SLAM source invalidates
  global goals but must not introduce a pose jump into local odometry.
- Nav2 starts only after `map -> odom -> base_footprint` is continuously
  available.

### 5.2 `g1_robot_interface/g1_robot_interface`

One serialized node owns all Unitree motion-owner, locomotion-FSM, and SLAM
RPC correlation. This avoids two state managers making contradictory decisions.
Its state-changing service gate defaults off, and launch never invokes a
service. The future velocity bridge will be added to this same authority after
dry-run validation.

Inputs:

| Input | Type | Purpose |
|---|---|---|
| `/api/sport/response` | `unitree_api/msg/Response` | correlated RPC replies |
| `/api/motion_switcher/response` | `unitree_api/msg/Response` | verify owner `ai` |
| `/api/slam_operate/response` | `unitree_api/msg/Response` | correlated SLAM replies |
| planned `/cmd_vel_safe` | `geometry_msgs/msg/Twist` | future final guarded Nav2 command |
| planned `/sportmodestate` | `unitree_hg/msg/SportModeState` | future passive FSM/task observation |

Outputs:

| Output | Type | Purpose |
|---|---|---|
| `/api/sport/request` | `unitree_api/msg/Request` | APIs 7001, 7101, 7105 |
| `/api/motion_switcher/request` | `unitree_api/msg/Request` | APIs 1001 and 1002 |
| `/api/slam_operate/request` | `unitree_api/msg/Request` | APIs 1801, 1802, 1804, and 1901 |
| planned `/diagnostics` | `diagnostic_msgs/msg/DiagnosticArray` | FSM, armed state, command/RPC age |
| `/g1/robot/state` | `std_msgs/msg/String` initially | planned human-readable state; replace only if a custom type proves useful |

Services:

- `/g1/robot/prepare_stand` (`g1_nav_interfaces/srv/PrepareStand`): implement the verified
  `prepare_stand` behavior. From FSM 0 it runs 1 -> 4; from FSM 1 it runs 4;
  FSM 4 and already-balanced FSM 500 are accepted without a downward
  transition.
- `/g1/robot/prepare_locomotion` (`g1_nav_interfaces/srv/PrepareLocomotion`): explicitly run and
  verify owner `ai` and the applicable chain 0 -> 1 -> 4 -> 500, 1 -> 4 -> 500,
  or 4 -> 500. FSM 500 is an idempotent success. Never invoked automatically
  merely because Nav2 launched.
- `/g1/robot/stop_motion` (`g1_nav_interfaces/srv/StopMotion`): cancel acceptance of nonzero
  commands and issue repeated zero velocity while staying in FSM 500.
- `/g1/robot/zero_torque` (`g1_nav_interfaces/srv/ZeroTorque`): the empty service
  request itself asserts that the robot is already physically supported. The
  node sends repeated zero velocity in FSM 500, then runs 1 -> 0 as applicable
  and verifies every state. This service is intentionally absent from RViz.
- `/g1/robot/get_control_state` (`g1_nav_interfaces/srv/GetControlState`): return
  owner, FSM, bridge state, readiness, command age, last RPC result, and fault.
- Planned `/g1/robot/clear_fault` (`std_srvs/srv/Trigger`): allowed only after all
  readiness checks are healthy and the command is zero.

State model:

```text
DISARMED -> PREPARING -> READY -> ACTIVE
    ^          |          |        |
    |          `--------> FAULT <---'
    `---------------- STOPPED
```

Safety rules:

- Reject NaN/Inf, unsupported axes, or values outside hard bounds.
- Apply bridge-side final clamps even if Nav2 is misconfigured.
- Accept nonzero velocity only in verified FSM 500 and expected motion owner.
- Use receipt-time command freshness because Humble `Twist` has no stamp.
- Refresh the latest fresh command at a provisional 10 Hz, subject to RPC-rate
  inspection.
- Give each Unitree velocity request a short duration, provisionally 0.2-0.3 s,
  so a dead bridge cannot leave a long-lived nonzero command.
- On stale input, cancellation, deactivation, or fault, send several bounded
  zero requests and stop refreshing nonzero velocity.
- Never transition to FSM 0 as a navigation stop.
- Never call `SwitchToUserCtrl()` or publish low-level joint commands.

`zero_torque` is not named or treated as reset. It deliberately removes active
torque and can make the robot collapse. It is an exceptional maintenance or
recovery operation performed only while the robot is physically supported; it
is not part of ordinary navigation startup.

### 5.3 SLAM operations in `g1_robot_interface`

Wrap `/api/slam_operate/request` and `/api/slam_operate/response` in typed ROS
services. Preserve the Unitree API ID, error code, success flag, and diagnostic
text in responses.

Operations:

| ROS operation | Unitree API | Notes |
|---|---:|---|
| start mapping | 1801 | `slam_type=indoor` |
| save/end mapping | 1802 | validate path under configured map directory |
| initialize/load map pose | 1804 | map address and initial pose |
| pose navigation | 1102 | not used by Nav2; diagnostic comparison only |
| pause vendor navigation | 1201 | not part of normal Nav2 flow |
| resume vendor navigation | 1202 | not part of normal Nav2 flow |
| close SLAM | 1901 | only after navigation is stopped |

The same node manages mapping/localization lifecycle and FSM state, while those
operations remain distinct serialized service callbacks. Unitree
API 1102 must never run concurrently with Nav2 control.

Public service/topic names:

| Legacy script operation | Onboard ROS 2 contract |
|---|---|
| `12 ... start-mapping` | `/g1/robot/start_mapping` (`g1_nav_interfaces/SlamTrigger`) |
| `12 ... save-map NAME` | `/g1/robot/save_map` (`g1_nav_interfaces/SaveMap`) |
| `12 ... close-slam` | `/g1/robot/close_slam` (`g1_nav_interfaces/SlamTrigger`) |
| SLAM status | planned `/g1/robot/slam_state` plus diagnostics |

Save and close are rejected while a navigation goal is active. Map paths are
resolved below the configured map directory rather than accepting arbitrary
filesystem paths.

### 5.4 `g1_description`

The navigation URDF/Xacro supplies only measured and verified geometry:

- `base_footprint`, `base_link`, `livox_frame`, camera and IMU frames.
- Static sensor extrinsics taken from vendor calibration or physical
  measurement.
- Conservative 2D navigation footprint accounting for torso width, nominal
  stepping envelope, and carried arm posture.

Do not invent sensor transforms to make RViz appear correct. Until extrinsics
are known, publish no transform and keep the relevant Nav2 component inactive.

### 5.5 `g1_nav_supervisor/navigation_supervisor`

This node closes the gap between hardware readiness and Nav2 lifecycle. It
monitors localization, safety sensor, Unitree bridge, and Nav2 diagnostics and
calls lifecycle/action interfaces; it never publishes velocity.

- Reject Nav2 startup until TF, odometry, safety cloud, sport owner, FSM, and
  bridge readiness are healthy.
- Implement `/g1/navigation/start`, `/g1/navigation/pause`, and
  `/g1/navigation/stop` operator services.
- Implement `/g1/navigation/get_state`
  (`g1_nav_interfaces/srv/GetNavigationState`) and publish the same
  authoritative state on reliable `/g1/navigation/state` for RViz/diagnostics.
- On explicit STOP, cancel the active `NavigateToPose`, deactivate Nav2,
  request bridge zero/disarm, and verify the terminal state.
- On persistent localization, sensor, RPC, or process fault, perform the same
  cancel/deactivate/zero sequence and latch a fault.
- Never clear a fault or reactivate automatically. Require a healthy readiness
  window, zero command, and explicit operator action.
- Treat a transient Collision Monitor zone differently: hold zero and preserve
  the goal so it may resume when clear. Cancel and latch if the obstruction or
  safety-source fault exceeds a configurable duration.

This prevents clearing a bridge fault from resuming an old Nav2 goal.

### 5.6 Stock Nav2 nodes

| Node | Role |
|---|---|
| `planner_server` | global path through the global costmap |
| `controller_server` | DWB holonomic tracking and local collision scoring |
| `smoother_server` | optional path smoothing; retained but not required initially |
| `bt_navigator` | owns `NavigateToPose` and `/goal_pose` adapter |
| `velocity_smoother` | acceleration/deceleration and command interpolation |
| `collision_monitor` | final PointCloud2 stop zone independent of costmap latency |
| `behavior_server` | initially only non-motion `Wait` behavior |
| `waypoint_follower` | installed/configured later; not required for first goal |
| `lifecycle_manager_navigation` | deterministic activation and fault teardown |

The Humble stock `navigation_launch.py` hard-remaps velocity smoother output to
`cmd_vel` and does not launch Collision Monitor. Therefore
`g1_nav_bringup/navigation.launch.py` will mirror the relevant Humble launch
structure and explicitly insert Collision Monitor. It will not include the
stock launch unchanged.

## 6. Nav2 frames, remappings, and initial parameters

### Frame contract

| Parameter | Value |
|---|---|
| global planning frame | `map` |
| local costmap frame | `odom` |
| robot planning frame | `base_footprint` |
| physical body frame | `base_link` |
| RViz fixed frame | `map` |
| `use_sim_time` | `false` |

### Topic remappings

| Node endpoint | Remap/value |
|---|---|
| controller `cmd_vel` | `/cmd_vel_nav` |
| velocity smoother input `cmd_vel` | `/cmd_vel_nav` |
| velocity smoother output `cmd_vel_smoothed` | `/cmd_vel_smoothed` |
| Collision Monitor `cmd_vel_in_topic` | `/cmd_vel_smoothed` |
| Collision Monitor `cmd_vel_out_topic` | `/cmd_vel_safe` |
| bridge input | `/cmd_vel_safe` |
| Nav2 odometry | `/odom` |
| RViz GoalTool | `/goal_pose` in `map` |
| `/tf`, `/tf_static` | remain standard global topics; no namespace initially |

### DWB starting envelope

Exact numbers require hardware measurements. Initial walking values remain
deliberately lower than the old pilot limits and are changed only during the
walking phase:

- nonzero symmetric X and Y ranges for holonomic motion;
- conservative `max_vel_theta`;
- low X/Y/angular acceleration and deceleration;
- DWB `vy_samples > 1`;
- `min_y_velocity_threshold` near zero, not the TurtleBot example value 0.5;
- goal tolerances initially around the proven pilot values (0.10 m and 5 deg),
  then tuned from logs;
- progress timeout long enough for cautious humanoid starts.

All controller, smoother, and bridge limits must agree. The bridge owns the
hardest limits.

### Costmaps

Initial local costmap:

- `global_frame: odom`, rolling window, PointCloud2 obstacle layer and
  inflation layer.
- Start with `ObstacleLayer`, not `VoxelLayer`, because it directly projects
  height-filtered 3D points into a 2D planning grid with lower complexity.
- Use raw/current sensor data, not an accumulated global map, for local dynamic
  obstacles.
- Configure marking and clearing only after verifying cloud origin and return
  semantics.

Initial global costmap:

- `global_frame: map`.
- Phase 1: rolling window with live obstacle points, suitable for short goals.
- Phase 2: non-rolling static layer from a real `nav_msgs/OccupancyGrid`, plus
  live obstacle and inflation layers.

Unitree's saved PCD is not directly accepted by Nav2's static map layer. Before
long-range persistent-map navigation, either:

1. Discover and validate an existing Unitree `OccupancyGrid` topic such as a
   possible `/gridmap`/`/planner_map`; or
2. Implement an offline PCD-to-2D occupancy conversion with explicit height,
   resolution, unknown/free-space, and origin rules.

The plan does not silently treat PCD points as free-space evidence.

### Collision Monitor cylinder

Use the current raw Livox cloud or a validated Unitree safety cloud. Do not use
an accumulated mapping cloud because stale points would remain inside the stop
zone.

Humble configuration concept:

```yaml
collision_monitor:
  ros__parameters:
    use_sim_time: false
    base_frame_id: base_footprint
    odom_frame_id: odom
    cmd_vel_in_topic: /cmd_vel_smoothed
    cmd_vel_out_topic: /cmd_vel_safe
    transform_tolerance: 0.1       # tune from measured latency
    source_timeout: 0.3            # > two 10 Hz cloud periods; tune from logs
    stop_pub_timeout: 1.0
    polygons: [ProtectiveStop]
    ProtectiveStop:
      type: circle
      radius: <MEASURE_AND_APPROVE>
      action_type: stop
      max_points: <TUNE_FOR_HUMBLE>
      visualize: true
      polygon_pub_topic: protective_stop_zone
      enabled: true
    observation_sources: [livox]
    livox:
      type: pointcloud
      topic: /utlidar/cloud_livox_mid360
      min_height: <FLOOR_REJECTION_HEIGHT>
      max_height: <PROTECTIVE_CYLINDER_HEIGHT>
      enabled: true
```

Geometrically this triggers on points satisfying:

```text
x^2 + y^2 <= radius^2
min_height <= z <= max_height
```

The height bounds are relative to `base_footprint` after TF transformation.
They must reject floor/self returns without ignoring low obstacles. A slowdown
zone may be added outside the stop cylinder only after stop behavior is proven.

## 7. Launch files and startup sequence

### Intended operator sequence

Ordinary navigation startup:

1. Start `robot.launch.py`; control remains DISARMED and Nav2 INACTIVE.
2. Call `/g1/robot/start_mapping`, unless an existing map/relocation session is
   deliberately selected.
3. Wait for healthy SLAM pose, local odometry, TF, point cloud, and diagnostics.
4. Call `/g1/robot/prepare_locomotion`; verify owner `ai` and FSM 500.
5. Call `/g1/navigation/start`; the supervisor activates Nav2 only if all gates
   remain healthy.
6. In RViz, set Fixed Frame `map` and send a Nav2 goal. The goal pose is in
   `map`; Nav2 retains it onboard and continuously drives until terminal state.
7. Use `/g1/navigation/stop` for an intentional stop. This cancels the goal,
   deactivates navigation, sends zero velocity, and leaves balanced FSM 500.
8. Stop navigation before saving a map or closing SLAM.

Exceptional supported zero-torque sequence:

1. Physically support or suspend the robot and hold the physical remote.
2. Stop navigation and verify zero velocity.
3. Disarm the Unitree bridge.
4. Call guarded `/g1/robot/zero_torque`; making the call asserts support.
5. Verify FSM 1 followed by FSM 0 as applicable.
6. To navigate again, call `/g1/robot/prepare_locomotion`; it performs the
   verified upward chain from the observed FSM.

There is normally no reason to enter zero torque before preparing locomotion.
If the robot is already in FSM 0, `prepare_locomotion` handles the upward chain.
Calling zero torque first adds risk and is not a reset operation.

### `inspection.launch.py` — read-only

Launches only:

- topic/rate/QoS recorder;
- diagnostics collection;
- optional RViz displays;
- no sport request publisher;
- no TF broadcaster unless explicitly run in calculation-only mode.

### `description.launch.py`

Launches `robot_state_publisher` with verified Xacro and publishes only static
transforms that have passed calibration review.

### `localization.launch.py`

Launches the localization adapter with source topic remappings and starts in a
non-publishing validation mode. A launch argument enables TF output only after
the recorded-data tests pass.

### `unitree_control.launch.py`

Launches the sport RPC/velocity bridge as a lifecycle node, initially
`DISARMED`. It never prepares locomotion automatically.

### `navigation.launch.py`

Launches separate processes for:

1. controller server (`cmd_vel -> cmd_vel_nav`);
2. smoother server;
3. planner server;
4. restricted behavior server;
5. BT navigator;
6. velocity smoother (`cmd_vel_nav -> cmd_vel_smoothed`);
7. Collision Monitor (`cmd_vel_smoothed -> cmd_vel_safe`);
8. Nav2 lifecycle manager.

`autostart` defaults to `false` during commissioning. Lifecycle activation is
allowed only after localization, point cloud, TF, and bridge diagnostics are
healthy. `use_respawn` defaults to `false` until crash behavior is tested; an
automatic respawn must not implicitly re-arm motion.

### `supervisor.launch.py`

Launches the navigation supervisor after all monitored nodes exist. During
commissioning it defaults to manual startup and fail-closed diagnostics. It is
the only component allowed to coordinate action cancellation and Nav2
deactivation with bridge disarming; the Nav2 lifecycle manager still performs
the managed-node transitions.

### `mapping.launch.py`

Starts the typed SLAM bridge and optionally requests mapping only after an
explicit operator service call. It displays mapping points/pose but does not
prepare locomotion.

### `rviz.launch.py`

RViz fixed frame is `map`. Configuration includes:

- TF and RobotModel;
- raw and mapping PointCloud2 displays with different colors;
- local/global costmaps and footprints;
- global plan, local trajectory, goal, and measured path;
- protective stop circle/polygon;
- diagnostics and Nav2 panel.

The Nav2 Goal tool sends `NavigateToPose`; the generic GoalTool publishes
`/goal_pose`, which Humble `bt_navigator` also subscribes to. We will configure
and test one intended tool to avoid operator ambiguity.

### `robot.launch.py`

Top-level include order:

```text
description
  -> localization
  -> SLAM bridge
  -> Unitree control bridge (DISARMED)
  -> Nav2 core + Collision Monitor (INACTIVE)
  -> navigation supervisor
  -> RViz (optional)
```

No timer-based blind delay is considered readiness. Activation is based on
observable lifecycle/diagnostic state.

## 8. Read-only inspection plan

All raw output and bags go under a timestamped inspection directory. Record the
exact firmware, package, git, environment, and network configuration with each
run.

### 8.1 Platform and installed package inventory

```bash
printenv | sort | grep -E '^(ROS|RMW|CYCLONEDDS|AMENT|COLCON)'
ros2 doctor --report
ros2 pkg list | sort
ros2 pkg executables nav2_collision_monitor
ros2 pkg executables nav2_velocity_smoother
ros2 pkg prefix nav2_bringup
apt-cache policy ros-humble-navigation2 ros-humble-nav2-bringup
```

Verify Humble package versions and inspect installed parameter examples rather
than assuming the latest online documentation applies.

### 8.2 Graph, types, QoS, and publishers

```bash
ros2 node list
ros2 topic list -t
ros2 service list -t
ros2 action list -t
ros2 topic info -v /dog_odom
ros2 topic info -v /unitree/slam_mapping/odom
ros2 topic info -v /unitree/slam_mapping/points
ros2 topic info -v /utlidar/cloud_livox_mid360
ros2 topic info -v /collision_clouds
ros2 topic info -v /api/sport/request
ros2 topic info -v /api/sport/response
ros2 topic info -v /api/slam_operate/request
ros2 topic info -v /api/slam_operate/response
```

Also inspect `/gridmap`, `/planner_map`, `/global_map`, and relocation topics to
determine whether any is `nav_msgs/OccupancyGrid`.

### 8.3 Rates, bandwidth, and timestamps

Measure for at least 60 seconds while stationary and during a short controlled
motion later:

```bash
ros2 topic hz /dog_odom
ros2 topic hz /unitree/slam_mapping/odom
ros2 topic hz /utlidar/cloud_livox_mid360
ros2 topic bw /utlidar/cloud_livox_mid360
```

Capture samples without dumping point arrays:

```bash
ros2 topic echo /dog_odom nav_msgs/msg/Odometry --once --no-arr
ros2 topic echo /unitree/slam_mapping/odom nav_msgs/msg/Odometry --once --no-arr
ros2 topic echo /utlidar/cloud_livox_mid360 sensor_msgs/msg/PointCloud2 --once --no-arr
```

Record:

- `header.frame_id` and `child_frame_id`;
- whether pose and twist covariances are populated or all zero;
- whether twist is in child/body frame as required by `Odometry` semantics;
- stamp monotonicity, duplicate/backward samples, receive age and cross-source
  skew;
- stationary noise and drift;
- pose/twist consistency during X, Y, and yaw movements;
- SLAM discontinuities during loop closure or relocation.

### 8.4 TF inventory

```bash
ros2 topic info -v /tf
ros2 topic info -v /tf_static
ros2 run tf2_tools view_frames
ros2 run tf2_ros tf2_monitor
```

Do not add identity transforms merely to silence Nav2. First document every
existing TF authority and detect duplicate/conflicting edges.

### 8.5 Sensor geometry and point semantics

For raw, mapping, and Unitree safety clouds, inspect:

- frame and extrinsic transform;
- point fields, NaN density, min/max XYZ and intensity;
- whether points are a single scan or accumulated map;
- self returns from legs/arms/torso;
- floor height distribution while standing;
- blind zones and minimum range;
- latency and behavior when the LiDAR process stops;
- the precise meaning of `/pre_collision_clouds`, `/collision_clouds`,
  `/safe_clouds`, and `/warning_clouds`.

Use RViz and a rosbag with known obstacles at measured distances/heights. No
walking is required for this inspection.

### 8.6 Read-only sport and ownership inspection

Inspect publishers/subscribers and response QoS first. Then use only API 7001
(`GetFsmId`) and motion-switcher `CheckMode`, never a state-changing API.

Validate:

- service owner is `ai`;
- response correlation identity behavior;
- normal and worst-case response latency;
- timeout/error codes when the service is unavailable;
- whether `/sportmodestate` agrees with API 7001;
- whether multiple clients interfere (they must not be used in production).

### 8.7 Record a reusable inspection bag

Record the minimum sufficient set, using measured QoS overrides if required:

```text
/dog_odom
/unitree/slam_mapping/odom
/unitree/slam_mapping/points
/utlidar/cloud_livox_mid360
/utlidar/imu_livox_mid360
/sportmodestate
/tf
/tf_static
/slam_info
/slam_key_info
```

The bag enables localization, costmap, and Collision Monitor development
without commanding hardware.

### Inspection exit criteria

- Exact source types, frames, rates, QoS, and timestamp behavior are recorded.
- `/dog_odom` is accepted or rejected as local odometry with evidence.
- The `map -> odom` derivation is validated numerically on a bag.
- Sensor extrinsics and a conservative footprint are known.
- A current, non-accumulated cloud source is chosen for safety.
- ROS API 7001 works reliably and its QoS/correlation behavior is known.
- Installed Humble Nav2 includes required plugins and parameter names.
- No production motion node has yet sent a nonzero command.

## 9. Ordered implementation phases

### Phase 0 — workspace and reproducibility

1. Add `.gitignore`, root README, dependency manifest, and build instructions.
2. Import/build only the required Unitree ROS message packages compatible with
   the robot's installed types.
3. Add `rosdep` installation and `colcon build --symlink-install` workflow.
4. Add lint/test defaults and a non-motion CI build if architecture permits.

Acceptance: clean Humble build on the robot; package discovery succeeds after
sourcing `install/setup.bash`.

### Phase 1 — automated read-only inspection

1. Implement `inspect_robot_graph.py` to capture graph/QoS/sample metadata as
   JSON/Markdown without publishing commands.
2. Record the inspection bag and decision outputs.
3. Resolve every frame and source placeholder in configuration.

Acceptance: all inspection exit criteria above pass.

### Phase 2 — description and localization, no control

1. Add verified URDF/Xacro and static sensor transforms.
2. Implement localization adapter calculation-only mode.
3. Unit-test transform math, timestamp pairing, planar projection, stale data,
   discontinuities, and quaternion handling.
4. Replay the bag and compare reconstructed transforms against both source
   poses.
5. Enable TF publication and validate with `tf2_monitor` and RViz.

Acceptance: continuous `map -> odom -> base_footprint -> sensor` TF with no
duplicate authorities, extrapolation spam, or unexplained jumps.

### Phase 3 — Nav2 dry run with output disconnected

1. Add application-specific Humble Nav2 parameters and safe BT XML.
2. Launch planner/controller/costmaps/smoother/Collision Monitor against bag or
   live stationary sensors.
3. Route final output to a recorder, not Unitree.
4. Send RViz goals and inspect paths, DWB samples, command limits, cancellation,
   stale localization, and obstacle stops.

Acceptance: goals create bounded holonomic commands; cancel/fault produces
zero; cylinder tests stop output; no Unitree request is published.

### Phase 4 — Unitree interface state services, then velocity modes

Current status: the correlated RPC client, gated FSM/SLAM services, and guarded
nonzero velocity subscription are implemented and unit-tested offline. The
velocity bridge defaults off, consumes only `/cmd_vel_safe`, requires both
mutation gates, verifies owner `ai` and FSM 500, clamps commissioning limits,
and uses short-duration API 7105 requests. A downstream gate forces zero unless
LiDAR arrival/clock stability and required TF are healthy. Robot-side endpoint,
transition, and physical TF validation remain mandatory.

1. Implement persistent correlated ROS RPC client.
2. Add lifecycle/state machine, diagnostics, hard clamps, and watchdog.
3. Validate API 7001 and owner state without changing FSM.
4. Add zero-only mode that rejects all nonzero `Twist` and sends API 7105 zero
   only after explicit operator confirmation.
5. Implement supervisor readiness, action cancellation, lifecycle teardown, and
   latched-fault behavior.
6. Test missing replies, late replies, duplicate replies, executor stalls,
   command timeout, and shutdown.

Acceptance: no nonzero command can pass; zero RPC behavior and timeout expiry
are verified with the physical remote ready.

### Phase 5 — first walking integration (deferred)

1. Mechanically prepare a clear, flat test area; remote held by an operator.
2. Explicitly prepare and verify owner `ai` and FSM 500 using the documented
   safe transition sequence.
3. Enable very low hard velocity/acceleration limits.
4. Test X, Y, and yaw separately without Nav2, then cancel/timeout/RPC loss.
5. Connect `/cmd_vel_safe`, issue a 0.2-0.3 m RViz goal, and verify stop.
6. Add a measured obstacle outside/inside the protective cylinder while
   stationary, then at the lowest speed.

Acceptance: the robot reaches a short goal, remains balanced, stops on every
tested fault, and never requires RViz/ZMQ keepalive to continue control.

### Phase 6 — persistent maps and wider navigation

1. Validate Unitree relocation topics and map initialization API 1804.
2. Supply a real OccupancyGrid via existing topic or audited PCD conversion.
3. Change global costmap to non-rolling static + live obstacle + inflation.
4. Validate relocation correction, Nav2 restart, longer routes, replacement
   goals, and waypoint follower.
5. Tune performance and optionally enable composition only after fault tests.

## 10. Testing strategy

### Unit tests

- SE(3)/SE(2) transform composition and inverse.
- Timestamp interpolation and skew rejection.
- Quaternion normalization and yaw extraction around wrap boundaries.
- RPC request JSON/API IDs and response correlation.
- Late, duplicate, missing, and wrong-ID responses.
- FSM/arming state transitions and prohibited paths.
- Velocity finite checks, clamps, stale timeout, and zero sequence.
- PCD/grid conversion rules if that phase is implemented.

### Launch/integration tests

- Fake local/slam odometry produces the required TF tree.
- Nav2 lifecycle stays inactive when readiness is false.
- RViz-equivalent `/goal_pose` starts `NavigateToPose` in `map`.
- Controller output follows the exact remapping chain.
- No publisher other than Collision Monitor reaches `/cmd_vel_safe`.
- Stale cloud, stale odom, lifecycle deactivation, action cancel, and process
  termination all lead to zero/stale bridge behavior.
- Explicit STOP cancels the action before re-arming is allowed; clearing only a
  bridge fault cannot resume an old goal.
- A transient obstacle stop preserves the goal, while a persistent sensor fault
  cancels and latches according to supervisor policy.
- Bag replay runs with `use_sim_time` configured deliberately; live robot always
  uses system time.

### Hardware test ladder

```text
read-only -> dry-run output -> zero-only RPC -> axis pulses -> short clear goal
          -> stationary obstacle -> moving obstacle stop -> longer goal
```

Each rung has recorded logs, a named operator, clear rollback/stop procedure,
and the physical remote ready. Do not skip rungs after firmware changes.

### Performance checks

- `tegrastats`, CPU/memory, callback latency, missed controller deadlines.
- Point cloud bandwidth and costmap update duration.
- RPC round-trip latency distribution, not only average.
- TF age/extrapolation and odometry-to-command latency.
- Nav2 runs as separate processes first; composition is measured, not assumed.

## 11. Operational safety and rollout

- Disable the legacy ZMQ navigation/high-level command path before arming ROS.
- Keep legacy code available for comparison, but never allow two API 7105
  writers.
- Bind CycloneDDS to the verified onboard robot interface (currently expected
  `eth1`, domain 0). RViz runs locally; WLAN DDS is not required.
- Do not expose state-changing services outside the trusted robot network.
- Store maps only below a configured directory such as `/home/unitree/maps`;
  reject traversal and unexpected extensions.
- Startup never auto-stands or auto-walks.
- Shutdown/cancel sends zero and remains FSM 500. It does not damp or zero
  torque a free-standing robot.
- A process crash cannot guarantee a cleanup callback. Short Unitree command
  duration, bridge freshness checks, Collision Monitor, and the physical remote
  are independent layers.
- After firmware, SDK, ROS, sensor mounting, or network changes, repeat the
  inspection and the hardware ladder.

### Legacy gateway retirement

Do not move the gateway scripts during initial ROS implementation. They are the
behavioral reference for verified FSM and stop sequences, and moving them now
would create unrelated import, test, and documentation breakage.

After Phase 5 reaches hardware parity:

1. Disable the ZMQ high-level gateway in deployment/startup configuration.
2. Mark scripts 08, 09, 11, 12, and the PC navigation GUI deprecated with a
   pointer to the ROS workspace commands.
3. Run the old repository test suite and identify modules still shared with
   low-level research control; do not archive shared safety code blindly.
4. Move only self-contained obsolete ZMQ navigation/operator entry points into
   a clearly named archive in a separate commit, or preserve them at the last
   working Git tag if no runtime user remains.
5. Re-run documentation link checks and tests, then confirm that no service or
   startup unit still launches a second sport API writer.

Archiving is therefore a migration cleanup, not a prerequisite for ROS/Nav2.

## 12. Non-goals for the first walking milestone

- FAST-LIVO2 or replacement of Unitree SLAM.
- Direct low-level joint or torque control.
- Automatic stair climbing, recovery stand, backing, or spinning behaviors.
- Remote PC DDS, ZMQ UI, or autonomous operation without a local safety
  operator.
- Semantic obstacle recognition or camera-based planning.
- Treating Nav2 Collision Monitor or software zero velocity as a certified
  emergency stop.

## 13. Open questions that remain inspection gates

1. What are the exact frame IDs, child frame IDs, rates, covariances, and twist
   semantics of `/dog_odom` and Unitree SLAM odometry?
2. Are both sources stamped from the same clock, and what is their measured
   skew?
3. Does SLAM perform discrete corrections during mapping, and how large are
   they?
4. Which physical point does each pose describe: pelvis, torso, footprint, or
   LiDAR?
5. What are the calibrated transforms from that pose frame to Livox and D435i?
6. Which cloud is current, self-filtered, and reliable enough for the protective
   stop?
7. Are `/gridmap`, `/planner_map`, or `/global_map` usable OccupancyGrid
   sources?
8. What footprint and stop-cylinder dimensions are approved for the robot's
   normal arm posture and stepping envelope?
9. What sustained request rate and timeout does `/api/sport` support without
   3104 errors?
10. Does the upgraded firmware still require exactly the verified
    `ai -> FSM 1 -> FSM 4 -> FSM 500` preparation sequence?

None of these is silently converted into a requirement. Placeholders remain
fail-closed until measured.

## 14. Rejected or deferred alternatives

- **Custom waypoint P-controller first:** rejected because it duplicates Nav2
  goal ownership, controller lifecycle, cancellation, and diagnostics.
- **Unitree API 1102 as the primary navigator:** deferred because it is a
  vendor straight-line controller with less observable planning and safety
  behavior; it may be used only as a comparison test.
- **`SwitchToUserCtrl()` for Nav2:** rejected; it selects direct joint user
  control, not high-level velocity ownership.
- **Standalone Unitree SDK2 linked into the ROS bridge:** deferred because the
  official ROS API topic path is available and avoids duplicate DDS linkage.
- **SLAM 10 Hz pose as the sole production odometry:** deferred pending evidence;
  it is unlikely to be smooth/fast enough for a good local controller.
- **Identity `map -> odom`:** rejected as a default because it hides corrected
  global pose and smooth local odometry behind one frame.
- **Accumulated mapping cloud for emergency proximity stop:** rejected because
  old points can remain and trigger false stops.
- **Automatic Nav2 recovery motion:** rejected for initial humanoid tests.

## 15. Decision record and next action

Confirmed requirements:

- ROS 2 Humble and Nav2 execute onboard.
- RViz2 sends `map`-frame goals and visualizes the complete state.
- Nav2 retains and continuously executes goals without a UI keepalive.
- G1 motion uses high-level `(vx, vy, wz)` while Unitree balances in FSM 500.
- PointCloud2 height filtering plus a circular zone provides cylindrical
  protective stopping.
- Inspection and dry-run precede walking.

Current assumptions, all testable:

- `/dog_odom` can provide smooth local odometry.
- Unitree SLAM pose can anchor `map -> odom`.
- Raw Livox or a Unitree filtered cloud can satisfy Collision Monitor latency.
- ROS API sport topics support a safe periodic high-level velocity bridge.

Recommended next action:

Implement only Phase 0 and Phase 1: workspace scaffolding plus the read-only
inspection tool. Run it onboard, attach the generated report and bag summary,
then replace every frame/rate/QoS/geometry placeholder before implementing TF,
Nav2 control, or any state-changing Unitree RPC.

## 16. Primary references

- Nav2 Humble default parameters:
  <https://github.com/ros-navigation/navigation2/blob/humble/nav2_bringup/params/nav2_params.yaml>
- Nav2 Humble navigation launch and velocity remappings:
  <https://github.com/ros-navigation/navigation2/blob/humble/nav2_bringup/launch/navigation_launch.py>
- Nav2 Humble Collision Monitor example (`max_points`):
  <https://github.com/ros-navigation/navigation2/blob/humble/nav2_collision_monitor/params/collision_monitor_params.yaml>
- Nav2 transformations:
  <https://docs.nav2.org/setup_guides/transformation/setup_transforms.html>
- Nav2 DWB kinematic parameters:
  <https://docs.nav2.org/configuration/packages/dwb-params/kinematic.html>
- Nav2 costmap and PointCloud2 obstacle layers:
  <https://docs.nav2.org/configuration/packages/costmap-plugins/obstacle.html>
- Nav2 Collision Monitor:
  <https://docs.nav2.org/configuration/packages/collision_monitor/configuring-collision-monitor-node.html>
- Humble-to-Iron Collision Monitor parameter migration:
  <https://docs.nav2.org/migration/Humble.html>
- Nav2 lifecycle manager:
  <https://docs.nav2.org/configuration/packages/configuring-lifecycle.html>
