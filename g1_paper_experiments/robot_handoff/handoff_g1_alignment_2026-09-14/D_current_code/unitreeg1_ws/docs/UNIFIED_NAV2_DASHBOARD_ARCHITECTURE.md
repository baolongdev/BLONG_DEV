# Unified Nav2 and Dashboard Architecture

## Purpose

This document describes how to integrate the guarded ROS 2 navigation stack in
`/home/unitree/unitreeg1_ws` with the web dashboard in
`/home/unitree/ACLAB_DEV/BLONG_DEV/web_dashboard`.

The intended result is:

- the existing Nav2 controller runs as a supervised background service;
- Unitree SLAM provides one map used by both Nav2 and the dashboard;
- the dashboard displays that map instead of building an independent map;
- clicking in the dashboard asks Nav2 to calculate the path;
- starting path following sends a Nav2 `NavigateToPose` goal and uses the
  existing Rotation Shim and MPPI controller;
- mapping, saving, loading, stopping, and lifecycle changes are coordinated by
  one navigation supervisor;
- the dashboard can start, stop, and restart the Nav2 process and can request
  bounded lifecycle startup, pause, resume, reset, and recovery operations;
- only the guarded ROS command chain can write locomotion commands to the
  robot.

This is an architecture and implementation plan. It does not assert that the
remaining hardware commissioning gates have been completed.

## Existing Projects

### Guarded ROS 2 navigation workspace

The current workspace already provides the preferred navigation and motion
path:

```text
NavigateToPose goal
    -> BT Navigator
    -> NavFn global planner
    -> Rotation Shim
    -> MPPI controller
    -> /cmd_vel_nav
    -> Velocity Smoother
    -> /cmd_vel_nav_smoothed
    -> exclusive velocity mux (/cmd_vel_selected)
    -> Collision Monitor
    -> /cmd_vel_collision_filtered
    -> g1_velocity_guard
    -> /cmd_vel_safe
    -> g1_robot_interface
    -> Unitree sport API 7105
```

The workspace also provides guarded services for:

- preparing standing and locomotion states;
- stopping motion and latching nonzero commands off;
- starting and closing Unitree SLAM;
- saving and loading Unitree maps;
- reading robot control readiness.

`g1_robot_interface` is intended to be the sole first-party Unitree
state-changing and velocity-RPC authority. The launch preflight also rejects
known duplicate motion processes.

The current supported launch is:

```bash
ros2 launch g1_nav_bringup robot_nav.launch.py \
  launch_collision_monitor:=false \
  allow_state_changes:=true \
  enable_velocity_commands:=true \
  autostart:=false
```

The operator currently activates Nav2 with:

```bash
ros2 service call /lifecycle_manager_navigation/manage_nodes \
  nav2_msgs/srv/ManageLifecycleNodes '{command: 0}'
```

and prepares the robot for locomotion with:

```bash
ros2 service call /g1/robot/prepare_locomotion \
  g1_nav_interfaces/srv/PrepareLocomotion '{}'
```

When a new mapping session is wanted, the current manual sequence is commonly:

```bash
ros2 service call /g1/robot/close_slam \
  g1_nav_interfaces/srv/SlamTrigger '{}'

ros2 service call /g1/robot/start_mapping \
  g1_nav_interfaces/srv/SlamTrigger '{}'
```

### Existing web dashboard

The dashboard currently duplicates major navigation responsibilities. Its
backend:

- subscribes directly to raw Unitree DDS LiDAR and `dog_odom`;
- builds an independent 800 x 800 log-odds occupancy map;
- maintains a resettable dashboard-relative odometry origin;
- runs its own full-resolution A* planner;
- runs a Python pure-pursuit path follower;
- sends Unitree `Move()` commands through its own `WalkController`;
- exposes independent map, path, follow, velocity, FSM, and emergency-stop
  endpoints.

The dashboard frontend already has useful map interaction behavior:

- a 2D map display;
- click-to-select-goal behavior;
- path drawing;
- start/stop-follow controls;
- mapping and map-library UI;
- sensor, point cloud, camera, battery, pose, arm, and joint displays.

The UI should be preserved, but its navigation backend should be replaced.

The frontend also calls `/api/maps/*` map-library routes for which no matching
backend router was found. Those routes need to be implemented against the
guarded ROS map services or removed/reworked.

## Current Map Mismatch

There are presently at least three different map-like products:

1. The dashboard's independent log-odds occupancy grid.
2. Nav2's rolling local costmap.
3. Nav2's rolling 10 m global costmap.

Unitree SLAM also advertises `/global_map` as
`nav_msgs/msg/OccupancyGrid`. This is the candidate unified map, but the
current Nav2 global costmap does not consume it. The current global costmap is
a rolling LiDAR window containing only obstacle and inflation layers.

Nav2 itself does not build the persistent map. Unitree SLAM builds the map;
Nav2 consumes the resulting map for planning and combines it with current
sensor obstacles.

The target map ownership is therefore:

```text
Unitree SLAM
    |
    +-- /global_map -------------------+
    |                                  |
    |                                  +--> Nav2 static global costmap
    |                                  |
    |                                  +--> dashboard map display
    |
    +-- mapping/relocation odometry
    |       -> localization adapter
    |       -> map -> odom TF
    |
    +-- vendor saved-map operation
            -> guarded save/load services
```

The same occupancy cells, resolution, origin, and frame must be used by both
Nav2 and the dashboard. The dashboard must not re-center the map by resetting
its own odometry origin.

## Validate `/global_map` Before Integration

The existing inspection discovered `/global_map` with these properties:

- type: `nav_msgs/msg/OccupancyGrid`;
- publisher reliability: reliable;
- publisher durability: volatile;
- history: keep last;
- depth: 1.

No sample was captured because SLAM was inactive during that inspection.

During a real mapping session, record and verify:

- `header.frame_id` is `map`;
- timestamp behavior;
- map width and height;
- resolution;
- origin position and orientation;
- occupancy encoding and unknown-cell values;
- publication frequency;
- whether complete maps or incremental updates are published;
- whether the topic continues updating during live mapping;
- what happens after `save_map`;
- what happens after `load_map` and relocation;
- whether a newly subscribing volatile subscriber receives a map promptly.

The unified static layer and dashboard bridge should not be finalized until
these properties have been demonstrated.

## Target Architecture

```text
                         Unitree SLAM
                              |
                         /global_map
                              |
                    +---------+----------+
                    |                    |
                    v                    v
           Nav2 global costmap     ROS web bridge
           static + obstacle       map/pose/status
           + inflation layers             |
                    |                      v
                    |                 Web dashboard
                    |                 map visualization
                    |
Dashboard click ----+---- ComputePathToPose
Dashboard Go ------------ NavigateToPose
                              |
                              v
                    BT Navigator/NavFn
                              |
                    Rotation Shim + MPPI
                              |
                    guarded command chain
                              |
                         Unitree robot
```

There are three distinct responsibilities:

1. **Unitree SLAM owns the persistent map and localization.**
2. **Nav2 owns planning, goal execution, and path following.**
3. **The dashboard displays state and requests operations.**

The dashboard must not be a second map builder, planner, controller, lifecycle
manager, or Unitree locomotion writer.

The dashboard is nevertheless an authorized operator console. It may request
Nav2 process and lifecycle operations through a constrained supervisor API.
The distinction is that the dashboard selects a defined operation such as
`Start Navigation`, `Restart Navigation`, or `Lifecycle Reset`; it does not
execute arbitrary shell commands or implement the transition sequence itself.

## Nav2 Global Costmap Changes

The local costmap should remain a rolling `odom`-frame window built from the
current filtered LiDAR cloud. This is the correct source for immediate and
dynamic obstacles.

The global costmap should change from a rolling LiDAR-only window to a
non-rolling map-based costmap:

```yaml
global_costmap:
  global_costmap:
    ros__parameters:
      global_frame: map
      robot_base_frame: base_footprint
      rolling_window: false
      track_unknown_space: true
      plugins: [static_layer, obstacle_layer, inflation_layer]

      static_layer:
        plugin: nav2_costmap_2d::StaticLayer
        map_topic: /global_map
        map_subscribe_transient_local: false
        subscribe_to_updates: true

      obstacle_layer:
        plugin: nav2_costmap_2d::ObstacleLayer
        enabled: true
        footprint_clearing_enabled: true
        observation_sources: livox
        livox:
          topic: /g1/safety/livox_points
          data_type: PointCloud2
          marking: true
          clearing: true

      inflation_layer:
        plugin: nav2_costmap_2d::InflationLayer
        enabled: true
```

`map_subscribe_transient_local: false` is important because the observed
Unitree map publisher is volatile. The final QoS choice must still be verified
with a live map sample.

The live obstacle layer remains necessary. A saved or accumulated map is not a
safe source for furniture, people, or other obstacles that have moved since
the map was created.

The existing NavFn planner and Rotation Shim/MPPI controller should remain the
path planning and following implementation. The dashboard must not provide a
parallel A* or pure-pursuit path.

## ROS Navigation Supervisor

A navigation supervisor should be added to the ROS workspace. It should own
all multi-step navigation state transitions and serialize them with one
operation mutex.

The supervisor, rather than the browser, should call:

- `/lifecycle_manager_navigation/manage_nodes`;
- `/g1/robot/get_control_state`;
- `/g1/robot/prepare_locomotion`;
- `/g1/robot/stop_motion`;
- `/g1/robot/start_mapping`;
- `/g1/robot/close_slam`;
- `/g1/robot/save_map`;
- `/g1/robot/load_map`;
- `ComputePathToPose`;
- `NavigateToPose` and its cancel operation.

The dashboard must not reproduce the sequencing logic in JavaScript or in its
existing FastAPI process. A page refresh or two browser tabs must not be able
to interleave lifecycle, mapping, and locomotion operations.

The supervisor should also own the allowed Nav2 process-control operations.
This permits the dashboard to recover from lifecycle and launch failures
without giving the web application unrestricted command execution.

The supervisor process must remain available when the Nav2 process is stopped.
It therefore cannot live only inside the launch process that it manages.
Similarly, the guarded robot interface and mapping services must remain
available during the no-map bootstrap state if the selected launch topology
starts Nav2 only after mapping/localization is established.

### Nav2 lifecycle command values

The Humble `ManageLifecycleNodes` commands are:

| Command | Value | Meaning |
|---|---:|---|
| `STARTUP` | 0 | Configure and activate managed nodes |
| `PAUSE` | 1 | Deactivate active managed nodes |
| `RESUME` | 2 | Reactivate configured nodes |
| `RESET` | 3 | Return managed nodes to an unconfigured state |
| `SHUTDOWN` | 4 | Shut down managed nodes |

Use `STARTUP` only for the initial transition from unconfigured to active.
Use `PAUSE` and `RESUME` around a temporary SLAM/map disruption. Do not issue a
second `STARTUP` to nodes that are already configured.

## Supervisor State Machine

```text
PROCESS_DOWN
    |
    | background launch starts
    v
NAV_UNCONFIGURED
    |
    | establish or verify SLAM/localization
    v
LOCALIZATION_READY
    |
    | lifecycle STARTUP
    v
NAV_ACTIVE_DISARMED
    |
    | prepare_locomotion and verify ready=true
    v
READY_MAPPING or READY_LOCALIZED
    |
    | NavigateToPose goal
    v
NAVIGATING
```

Recommended externally visible states:

| State | Meaning | Goal allowed |
|---|---|---:|
| `PROCESS_DOWN` | ROS navigation process is not available | No |
| `NAV_UNCONFIGURED` | Launch is running; Nav2 is unconfigured | No |
| `SLAM_STARTING` | Mapping/loading/relocation is in progress | No |
| `LOCALIZATION_READY` | Required map, TF, and localization inputs are ready | No |
| `NAV_ACTIVE_DISARMED` | Nav2 is active but robot bridge is not ready | No |
| `READY_MAPPING` | Live mapping and navigation are ready | Yes |
| `READY_LOCALIZED` | Loaded-map localization and navigation are ready | Yes |
| `NAVIGATING` | One Nav2 goal is active | No second goal unless replacement is explicit |
| `PAUSED` | Nav2 inactive and motion is stopped/latched | No |
| `FAULT` | An operation failed and the system failed closed | No |

Additional process state should be reported independently from the navigation
phase:

| Process state | Meaning |
|---|---|
| `STOPPED` | No Nav2 process is running |
| `STARTING` | Service/process start requested; ROS graph is not ready yet |
| `RUNNING` | Expected Nav2 nodes and lifecycle manager are present |
| `STOPPING` | Controlled stop is in progress |
| `CRASHED` | Process exited unexpectedly or required nodes disappeared |
| `RESTARTING` | Controlled stop followed by a fresh launch is in progress |

`WAITING_FOR_LOCALIZATION` is an expected bootstrap condition, not a fault,
when Nav2 has not been activated. The same loss of localization while Nav2 is
active or a goal is executing is a fault and must trigger the fail-closed
policy.

The state reported to the dashboard must be derived from actual ROS state,
not only from the last requested operation.

## Normal Background Startup

The background service should launch:

```bash
ros2 launch g1_nav_bringup robot_nav.launch.py \
  allow_state_changes:=true \
  enable_velocity_commands:=true \
  autostart:=false
```

Keep `autostart` false. Process startup should not automatically:

- change Unitree FSM;
- take locomotion ownership;
- start or close SLAM;
- load a map;
- activate Nav2;
- restore or send a navigation goal.

After the process starts, the supervisor reports `NAV_UNCONFIGURED` until an
operator requests initialization.

Initially use `use_composition:=false` for a long-running background service
if the known composed-container shutdown fault remains reproducible. Return to
composition only after its teardown behavior is resolved.

### Cold start without `map -> odom`

The robot can boot without an active mapping or relocation session. In that
case `map -> odom` and `/global_map` do not exist yet. The dashboard still
needs access to mapping and map-loading controls.

If the current full launch remains alive and only prints missing-transform
readiness warnings, use this sequence:

```text
start robot_nav.launch.py with autostart=false
    -> report WAITING_FOR_LOCALIZATION
    -> dashboard starts mapping or loads a map
    -> wait for SLAM odometry
    -> wait for map -> odom -> base_footprint
    -> wait for /global_map
    -> lifecycle STARTUP
    -> prepare_locomotion
    -> READY
```

Nav2 must not be activated before the required TF and map exist. Missing TF
messages while unconfigured are expected and should not be promoted to a
dashboard fault unless a required process exits.

If the full launch actually exits or a required component cannot remain alive
without `map -> odom`, split the runtime into two planes:

```text
Persistent bootstrap plane
    g1_robot_interface
    mapping/save/load/stop services
    body TF and required sensor normalization
    navigation supervisor
    ROS web bridge

Restartable navigation plane
    localization adapter
    Nav2 planner/controller/BT/costmaps
    velocity smoother
    collision monitor
    velocity guard
    lifecycle manager
```

Suggested launch files in the split topology are:

```text
robot_base.launch.py
navigation_core.launch.py
```

`robot_base.launch.py` remains running and provides mapping and recovery
controls. `navigation_core.launch.py` can be started by the supervisor after
localization is available. The duplicate-writer preflight must be refactored
so the navigation-core launch expects the one existing robot interface rather
than treating it as an unauthorized duplicate.

Start with the full inactive launch if it survives the no-map state. Adopt the
split topology only when runtime evidence shows it is necessary, because the
split topology adds service ordering and process-supervision complexity.

## Dashboard Authority Over the Nav2 Process

The dashboard should provide explicit process controls backed by constrained
supervisor operations:

| Dashboard control | Permitted behavior |
|---|---|
| `Start Nav2` | Start only the configured navigation service/process |
| `Stop Nav2` | Cancel, stop robot, lifecycle shutdown when possible, then stop the service |
| `Restart Nav2` | Perform controlled Stop Nav2 followed by Start Nav2 |
| `Lifecycle Start` | Send `STARTUP` only after readiness checks |
| `Lifecycle Pause` | Cancel/stop when needed, then send `PAUSE` |
| `Lifecycle Resume` | Revalidate map/TF/health, then send `RESUME` and prepare locomotion |
| `Lifecycle Reset` | Stop motion, send `RESET`, and leave nodes unconfigured |
| `Recover` | Inspect actual process/lifecycle state and select a bounded recovery path |

These controls give the operator useful recovery authority without making the
browser a shell console.

### Start Nav2

```text
verify no conflicting operation is running
    -> verify the service is stopped
    -> start only the configured navigation unit/process
    -> wait for the lifecycle manager and expected node set
    -> report NAV_UNCONFIGURED or WAITING_FOR_LOCALIZATION
```

Starting the process must not automatically prepare locomotion, start SLAM, or
send a goal. A separate Initialize/Lifecycle Start operation performs those
state changes after verification.

### Stop Nav2

```text
cancel active goal
    -> /g1/robot/stop_motion
    -> lifecycle SHUTDOWN when the lifecycle manager is responsive
    -> stop the configured navigation service/process
    -> verify expected nodes disappeared
    -> report process_state=STOPPED
```

If lifecycle shutdown fails, retain the error but continue the bounded service
stop only after motion has been stopped and latched. Stopping Nav2 must not
stop the persistent mapping/control bootstrap plane in the split topology.

### Restart Nav2

Restart is never an immediate process kill. It executes the complete Stop Nav2
transaction, waits for the old process and nodes to disappear, starts one new
instance, and verifies that duplicate nodes were not created.

After restart, do not automatically restore an interrupted goal. Re-detect
SLAM, TF, map, and lifecycle state. The dashboard then initializes or resumes
through the normal verified path.

### Lifecycle Reset

Lifecycle Reset is appropriate when pause/resume or activation failed and the
managed nodes need to return to the unconfigured state:

```text
cancel goal
    -> stop_motion
    -> ManageLifecycleNodes RESET (command 3)
    -> verify managed nodes are unconfigured
    -> report NAV_UNCONFIGURED
```

Reset does not restart the process. If reset fails or nodes are missing, the
operator can use Restart Nav2.

### Process-control authorization boundary

The web bridge must expose only named operations. Never accept a command,
executable path, launch arguments, service name, or shell fragment from an HTTP
request.

Two supported implementations are:

1. A dedicated supervisor owns the `ros2 launch` child process and can start or
   stop only that fixed child specification.
2. The supervisor controls one fixed systemd unit such as
   `g1-navigation.service` through a narrowly scoped D-Bus/polkit rule or
   fixed helper.

Do not grant the dashboard unrestricted `sudo`, systemd control, or arbitrary
subprocess execution. The launch command and its arguments must live in a
root/operator-controlled configuration, not in browser input.

## Initialization With Existing SLAM

If mapping or loaded-map localization is already healthy, initialization is:

1. Verify mapping/relocation odometry is fresh.
2. Verify `map -> base_footprint` exists and is fresh.
3. Verify `/global_map` has been received when the static layer is enabled.
4. Call lifecycle `STARTUP` (`command: 0`).
5. Verify every managed node is active.
6. Call `/g1/robot/prepare_locomotion`.
7. Poll `/g1/robot/get_control_state` until `ready=true`, the expected owner is
   present, FSM is 500, and the bridge is ready.
8. Enter `READY_MAPPING` or `READY_LOCALIZED`.

Preparing locomotion last makes it the final explicit step that enables
nonzero command forwarding. The supervisor must reject goals before all of
these checks pass.

## Starting a New Mapping Session

With a unified static map, do not close and restart SLAM while Nav2 remains
active. Starting a new mapping session is one serialized transaction:

```text
cancel active NavigateToPose goal
    -> wait for cancellation result
    -> /g1/robot/stop_motion
    -> lifecycle PAUSE (command 1)
    -> /g1/robot/close_slam, if a SLAM session is active
    -> /g1/robot/start_mapping
    -> wait for fresh mapping odometry
    -> wait for map -> base_footprint
    -> wait for a valid /global_map
    -> lifecycle RESUME (command 2)
    -> /g1/robot/prepare_locomotion
    -> wait for control ready=true
    -> READY_MAPPING
```

Do not resume merely because `start_mapping` returned `success=true`. That
response says the request was accepted, not that localization, TF, and the map
are ready for planning.

Do not keep Nav2 paused for the whole mapping session. Pause only while the
SLAM frame/map is being replaced. Once the new mapping frame is established,
resume Nav2. The user can then click destinations and navigate while Unitree
SLAM continues expanding `/global_map`.

If no SLAM session is active at initial startup, `close_slam` should not be
blindly required. The supervisor should detect or track the real session mode.

## Planning and Navigating From the Dashboard

There should be separate Preview and Go operations.

### Preview path

1. Dashboard converts the click to a pose in the ROS `map` frame.
2. Dashboard calls the bridge planning endpoint.
3. Supervisor sends `ComputePathToPose` to Nav2.
4. The returned `nav_msgs/Path` is serialized for the frontend.
5. Dashboard draws the exact path Nav2 computed.

Preview must not create a second stored planner path or alter an active goal.

### Navigate

1. Verify supervisor state is `READY_MAPPING` or `READY_LOCALIZED`.
2. Verify map, TF, safety components, and robot control state are healthy.
3. Send a `NavigateToPose` goal.
4. Stream or poll Nav2 action status and feedback.
5. Display the current global plan and robot progress.
6. On success, cancellation, or failure, return to the appropriate ready
   state.

The Nav2 behavior tree already replans while following. The dashboard should
display Nav2's current plan instead of running its own periodic replanning.

Only one goal should be active. A new goal should either be rejected or use an
explicit replace-goal operation that cancels the old goal first.

## Stop Behavior

Dashboard Stop is a coarse supervisor operation:

```text
cancel active NavigateToPose
    -> wait briefly for cancellation
    -> /g1/robot/stop_motion
    -> verify zero/latched control state
```

An intentional stop need not always pause Nav2. Nav2 may remain active and
disarmed/latched so the map and costmaps remain visible. Before another goal,
the supervisor must call `prepare_locomotion` and revalidate readiness.

For a lifecycle, SLAM, save/load, or fault transition, Stop is followed by
lifecycle `PAUSE`.

The physical remote remains an independent operator safety mechanism.

## Saving a Map

`/g1/robot/save_map` invokes the Unitree end-mapping operation. Treat saving as
a disruptive transaction because the mapping/localization session may end:

```text
cancel active goal
    -> /g1/robot/stop_motion
    -> lifecycle PAUSE
    -> /g1/robot/save_map
    -> verify actual SLAM/map/TF state
```

Do not automatically resume Nav2 against a stale `map -> odom` transform.

After a successful save, expose two explicit choices:

1. **Continue mapping:** establish a valid mapping session again, wait for
   map/TF/localization, resume Nav2, and prepare locomotion.
2. **Use saved map:** load the saved map with an initial pose, wait for
   relocation/map/TF, resume Nav2, and prepare locomotion.

The supervisor should use the constrained map directory already enforced by
`g1_robot_interface`. The dashboard must not accept arbitrary server-side
filesystem paths.

## Loading a Saved Map

Loading a saved map is:

```text
cancel active goal
    -> /g1/robot/stop_motion
    -> lifecycle PAUSE
    -> close current SLAM session if necessary
    -> /g1/robot/load_map with filename and initial pose
    -> wait for fresh relocation/mapping odometry
    -> wait for map -> base_footprint
    -> wait for /global_map
    -> lifecycle RESUME
    -> /g1/robot/prepare_locomotion
    -> wait for ready=true
    -> READY_LOCALIZED
```

The initial pose is required by the existing `LoadMap` service. The dashboard
needs a deliberate UI for selecting or entering this pose. It must not silently
reuse a stale dashboard-relative origin.

## Failure and Recovery Policy

Every multi-step operation must:

- hold one supervisor operation lock;
- have a unique operation ID;
- expose the current step;
- use bounded timeouts;
- verify postconditions after each service call;
- reject conflicting requests with a clear busy response;
- never update the UI optimistically to `READY` before verification.

If a required step fails or times out, attempt this fail-closed sequence:

```text
cancel NavigateToPose
    -> /g1/robot/stop_motion
    -> lifecycle PAUSE when reachable
    -> retain the failed step and error
    -> FAULT
```

The velocity guard already rejects motion when required localization or safety
health disappears. That is the final safety backstop, not the normal lifecycle
coordination method.

Recovery from `FAULT` must be explicit. The recovery operation should inspect
actual lifecycle states, SLAM data, TF, map availability, and control state.
It must not assume the last requested state was reached.

`RESET` should be reserved for lifecycle recovery when configured state is no
longer trustworthy. `SHUTDOWN` is for controlled process teardown, not an
ordinary Stop button.

## ROS Web Bridge

Create a separate `g1_nav_web_bridge` process/package in the ROS workspace.
Keeping it separate is preferable because the existing dashboard FastAPI
backend already initializes bare Unitree DDS. Embedding `rclpy` and another
executor into that process increases lifecycle, DDS, and shutdown coupling.

The bridge may expose HTTP directly or expose a local interface that the
dashboard backend proxies. It should be a thin transport adapter around the
ROS navigation supervisor.

Suggested API:

| HTTP operation | Purpose |
|---|---|
| `GET /api/navigation/state` | Complete verified supervisor state |
| `POST /api/navigation/initialize` | Initialize using existing, new, or loaded map mode |
| `GET /api/navigation/map` | Current `/global_map` data and metadata |
| `GET /api/navigation/pose` | Current `map -> base_footprint` pose |
| `POST /api/navigation/plan` | Preview with `ComputePathToPose` |
| `POST /api/navigation/goal` | Send `NavigateToPose` |
| `DELETE /api/navigation/goal` | Cancel active goal |
| `POST /api/navigation/stop` | Cancel plus guarded stop/latch |
| `POST /api/navigation/mapping/new` | Serialized new-mapping transaction |
| `POST /api/navigation/maps/save` | Serialized map-save transaction |
| `POST /api/navigation/maps/load` | Serialized map-load transaction |
| `POST /api/navigation/pause` | Stop and lifecycle pause |
| `POST /api/navigation/resume` | Revalidate, resume, and prepare locomotion |
| `POST /api/navigation/recover` | Explicit recovery from `FAULT` |
| `POST /api/navigation/process/start` | Start the fixed Nav2 service/process |
| `POST /api/navigation/process/stop` | Controlled stop of the fixed Nav2 service/process |
| `POST /api/navigation/process/restart` | Controlled stop and fresh start |
| `POST /api/navigation/lifecycle/start` | Verified lifecycle `STARTUP` |
| `POST /api/navigation/lifecycle/pause` | Stop as required, then `PAUSE` |
| `POST /api/navigation/lifecycle/resume` | Revalidate and `RESUME` |
| `POST /api/navigation/lifecycle/reset` | Stop and return nodes to unconfigured |

The dashboard should never directly call the lifecycle manager or robot
state-changing services.

### Example state response

```json
{
  "phase": "READY_MAPPING",
  "process": {
    "state": "RUNNING",
    "service": "g1-navigation.service",
    "pid": 12345,
    "started_at": "2026-08-14T17:00:00+08:00",
    "restart_count": 0
  },
  "busy": false,
  "operation": null,
  "nav2": {
    "configured": true,
    "active": true,
    "managed_nodes": {
      "controller_server": "active",
      "planner_server": "active",
      "behavior_server": "active",
      "bt_navigator": "active",
      "velocity_smoother": "active",
      "collision_monitor": "active"
    }
  },
  "slam": {
    "mode": "mapping",
    "localization_ready": true,
    "localization_age_s": 0.04,
    "map_received": true,
    "map_version": 42,
    "map_frame": "map"
  },
  "robot": {
    "ready": true,
    "fsm_id": 500,
    "owner": "ai",
    "bridge_state": "ready",
    "fault": ""
  },
  "goal": {
    "active": false,
    "status": null,
    "distance_remaining_m": null
  },
  "last_error": null
}
```

Frontend button availability must derive from this response rather than a
separate browser-side guessed state.

The state response should also expose the last process exit status, last
lifecycle command/result, current operation step, and whether each recovery
button is presently permitted.

## Map Transport to the Browser

The current dashboard binary occupancy format contains only width, height,
resolution, and cells, and assumes the world origin is at the center of the
array. A ROS occupancy grid has an explicit origin pose, so the unified wire
format must also carry:

- format version or magic value;
- width and height;
- resolution;
- origin x, y, and yaw, or the complete origin quaternion;
- frame ID;
- map timestamp/version;
- signed occupancy cells preserving unknown values.

The frontend must use the map origin transform for:

- drawing occupancy cells;
- converting canvas clicks to ROS `map` coordinates;
- drawing Nav2 paths;
- drawing the robot pose;
- selecting an initial pose for map loading.

Do not re-center or rotate the map independently in the dashboard backend.

## Required Dashboard Changes

Preserve:

- `Map2D` and 3D visualization components;
- click and context-menu interactions;
- path drawing;
- map-library dialog design;
- cameras, point clouds, battery, audio, arm, joints, and sensor monitoring.
- an operator control panel for the constrained Nav2 process and lifecycle
  operations described above.

Replace:

- the occupancy endpoint with the bridge's `/global_map` representation;
- the pose endpoint with `map -> base_footprint` from ROS TF;
- the current path-planning hook with the Nav2 plan endpoint;
- the current follow hook with Nav2 goal/cancel operations;
- mapping buttons with supervisor mapping operations;
- map-library actions with guarded save/load operations;
- locally guessed locomotion state with supervisor state.

Disable or remove from dashboard startup and navigation use:

- `occupancy_2d.start()` and its map integrator;
- `path_planner` and native dashboard A*;
- the Python pure-pursuit follower;
- dashboard `WalkController` locomotion startup;
- dashboard FSM locomotion controls that overlap `g1_robot_interface`;
- dashboard-relative odometry-origin resets;
- dashboard occupancy tuning as a navigation-map authority.

The old modules may temporarily remain in the repository behind a disabled
legacy feature flag during migration, but they must not start automatically or
write motion commands in the unified deployment.

## Manual Dashboard Driving

The current dashboard manual drive bypasses the guarded ROS velocity chain and
must not remain active as-is.

The simplest initial policy is to disable manual dashboard driving and use
click-to-NavigateToPose exclusively.

If manual driving is required for mapping, add an explicit, supervised command
multiplexer:

```text
Nav2 controller  -> /cmd_vel_nav ------+
                                         +-> exclusive mode mux
Dashboard teleop -> /cmd_vel_teleop ---+      -> velocity smoother
                                                -> collision monitor
                                                -> velocity guard
                                                -> robot interface
```

Requirements for a mux design:

- exactly one active source;
- an explicit `navigation` or `teleop` mode;
- mode changes cancel goals and send zero first;
- teleop commands have a short deadman timeout;
- teleop never publishes directly to Unitree RPC;
- both sources pass through smoother, collision monitor, guard, and robot
  interface;
- Stop overrides either mode.

Do not merely let Nav2 and dashboard teleop publish to the same topic. That
would create nondeterministic command arbitration.

## Browser and Process Behavior

A browser refresh must only reload state. It must not:

- close or start SLAM;
- activate or pause Nav2;
- prepare locomotion;
- cancel a goal;
- reset a map or pose.

The background ROS supervisor owns the operation and goal state. The browser
is a client, so multiple browser tabs see the same state.

The policy for loss of the dashboard connection must be explicit. For the
background-controller design, an already accepted autonomous Nav2 goal can
continue without the browser, while physical remote stop and the guarded stop
service remain available. If attended commissioning instead requires a web
lease/deadman, implement that as a deliberate supervisor policy rather than an
accidental consequence of an HTTP connection closing.

After a ROS process restart, do not restore an interrupted goal automatically.
Report `NAV_UNCONFIGURED` and require explicit initialization.

Suggested UI controls and confirmations:

- `Start Nav2`: enabled only while the process is stopped;
- `Stop Nav2`: confirmation required if Nav2 is running;
- `Restart Nav2`: confirmation required and shows that the active goal will be
  cancelled;
- `Start Lifecycle`: enabled only when unconfigured and readiness gates pass;
- `Pause Lifecycle`: enabled only when active;
- `Resume Lifecycle`: enabled only when inactive and readiness gates pass;
- `Reset Lifecycle`: destructive-state confirmation required;
- `Start New Mapping`: warns that the active goal and current map session will
  stop;
- `Recover`: shows the failed step and the recovery operation selected by the
  supervisor.

Buttons must become disabled while `busy=true`. The UI must display operation
progress and must not treat an accepted HTTP request as completion.

## Service Supervision

The intended long-running processes are:

```text
g1-navigation.service
    -> robot_nav.launch.py, autostart=false

g1-navigation-supervisor.service
    -> persistent lifecycle/SLAM/control/action/process state machine

g1-nav-web-bridge.service
    -> ROS-to-HTTP transport

g1-dashboard-backend.service
    -> non-navigation sensor/camera/arm backend

nginx or frontend service
    -> static dashboard and API routing
```

Use `Restart=on-failure`, bounded startup timeouts, and ordered dependencies.
Stopping the navigation service must invoke the controlled stop path when ROS
is responsive. A service restart must not implicitly arm locomotion.

The supervisor and bridge must start before, or independently from, the Nav2
service so the dashboard can start Nav2 when it is stopped. In a split
bootstrap topology, `g1-robot-base.service` is also persistent and starts
before the navigation service.

The existing `robot_nav.launch.py` process lock remains useful and should be
retained.

## Implementation Phases

### Phase 1: Map evidence

1. Start a real Unitree mapping session.
2. Record `/global_map`, mapping odometry, TF, filtered cloud, and relevant
   health topics.
3. Validate the map frame, origin, QoS, update behavior, and save/load behavior.
4. Decide whether `/global_map` is sufficient without conversion.

### Phase 2: Nav2 consumes the unified map

1. Add the static layer to the global costmap.
2. Make the global costmap non-rolling.
3. Keep live obstacle and inflation layers.
4. Update configuration contract tests.
5. Verify planning with velocity forwarding disabled.
6. Verify map changes are reflected in Nav2 while mapping.

### Phase 3: Supervisor

1. Implement the explicit state machine.
2. Implement serialized initialize/new-map/save/load/pause/resume/stop/recover
   transactions.
3. Add lifecycle, TF, map, localization, safety, and robot-control
   postcondition checks.
4. Add timeout and failure-injection tests.
5. Add fixed Nav2 process start/stop/restart operations.
6. Add lifecycle reset and process-crash detection.
7. Verify that the supervisor remains reachable while Nav2 is stopped.

### Phase 4: Web bridge

1. Subscribe to the unified map and TF.
2. Expose versioned map and pose endpoints.
3. Expose supervisor state and coarse operations.
4. Bridge `ComputePathToPose`, `NavigateToPose`, feedback, and cancellation.
5. Ensure bridge restart does not mutate robot state.

### Phase 5: Dashboard migration

1. Update map parsing to preserve ROS origin and frame.
2. Change click conversion to ROS map coordinates.
3. Replace A* planning calls with Nav2 preview calls.
4. Replace pure-pursuit follow calls with Nav2 goal/cancel calls.
5. Replace raw lifecycle/SLAM concepts with supervisor operations.
6. Disable dashboard map building and locomotion writing.
7. Implement the missing map-library UI backend against guarded services.

### Phase 6: Background deployment

1. Add service units and API proxy routing.
2. Start with lifecycle autostart disabled.
3. Start with explicit operator initialization.
4. Test browser refreshes, duplicate tabs, backend restarts, ROS restarts, and
   shutdown ordering.
5. Test dashboard Start/Stop/Restart Nav2 and every lifecycle button.
6. Test cold boot with no `map -> odom` and confirm mapping controls remain
   available.

### Phase 7: Commissioning

1. Run stationary planning and lifecycle tests with velocity forwarding
   disabled.
2. Verify map/TF discontinuity handling during close/start/load operations.
3. Verify cancel and stop at every transition.
4. Verify dynamic-obstacle behavior uses the local/live obstacle layer.
5. Complete hardware speed, acceleration, delay, deadband, and stopping
   calibration.
6. Resolve the known composed Nav2 shutdown issue or retain standalone mode.
7. Only then enable attended motion trials.

## Acceptance Criteria

The integration is complete only when all of the following are true:

- Nav2 and the dashboard display the same `/global_map` cells and origin.
- Dashboard clicks are expressed in the ROS `map` frame.
- Previewed paths come from Nav2 `ComputePathToPose`.
- Executed paths use Nav2 `NavigateToPose` and the existing MPPI controller.
- The dashboard A*, pure-pursuit follower, and WalkController are not running.
- Only `g1_robot_interface` writes Unitree locomotion RPCs.
- New mapping pauses Nav2 only during SLAM frame replacement and then resumes.
- Save/load operations stop motion and do not reuse stale TF.
- All state-changing operations are serialized by the supervisor.
- Browser refresh and multiple tabs do not mutate lifecycle or robot state.
- The dashboard can start, stop, and restart only the configured Nav2 process.
- The dashboard can request bounded lifecycle start, pause, resume, and reset
  operations without arbitrary shell authority.
- A cold boot without `map -> odom` is reported as waiting for localization,
  and mapping/load controls remain usable.
- Any failed transaction cancels, stops, pauses when possible, and reports
  `FAULT` with the failed step.
- A ROS process restart never automatically arms locomotion or restores a goal.
- Relevant tests pass with velocity forwarding disabled before motion trials.

## Known Risks and Repository Conditions

- The navigation workspace remains an attended commissioning system.
- Hardware velocity, acceleration, deadband, delay, and stopping-distance
  calibration is not complete according to the current project documentation.
- The configured forward LiDAR self-mask creates a commissioning-only blind
  region that still needs validated geometry.
- MPPI timing still requires profiling.
- The composed Nav2 container has a known shutdown fault after activated use.
- The current workspace Git object database reported a corrupt empty loose
  object during inspection. Repair or make a safe repository backup before
  relying on history-changing Git operations.
- The dashboard worktree already contains unrelated modifications in camera
  files. Preserve them during integration.
- The dashboard README describes the backend as read-only, but the current code
  contains locomotion and other state-changing APIs. Documentation must be
  updated when the unified bridge is implemented.

## Final Ownership Rules

The final system should follow these non-negotiable ownership rules:

```text
Persistent map authority:     Unitree SLAM /global_map
Localization authority:       Unitree SLAM + g1_localization_adapter
Global planner authority:     Nav2 NavFn
Path follower authority:      Nav2 Rotation Shim + MPPI
Velocity safety authority:    smoother + collision monitor + velocity guard
Unitree locomotion authority:  g1_robot_interface
Lifecycle authority:          ROS navigation supervisor
Visualization/operator UI:    web dashboard
```

This produces one map, one planner, one controller, one lifecycle state
machine, and one guarded writer to the robot while retaining the dashboard's
mapping, path-selection, monitoring, and operator workflow.
