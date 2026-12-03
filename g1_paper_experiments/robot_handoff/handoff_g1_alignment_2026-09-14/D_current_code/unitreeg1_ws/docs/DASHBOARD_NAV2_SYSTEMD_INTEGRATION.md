# Dashboard x Nav2 systemd integration contract

Status: **implementation contract**. Updated 2026-08-24 against the deployed
`g1-nav-controller.service`, `foundationpose.service`, navigation workspace,
and `/home/unitree/ACLAB_DEV/BLONG_DEV/web_dashboard`.

This document is for an implementation agent. **MUST** and **MUST NOT** are
requirements.

## 1. Ownership boundary

The dashboard is an operator interface: it visualizes live robot data and
requests bounded operations. It does not own a navigation, waypoint-following,
visual-alignment, safety, or velocity-control loop.

Robot-side processes own:

- Nav2 planning, replanning, following, progress checking, and completion;
- lifecycle and robot-state sequencing, cancellation, and stop;
- exclusive motion-source arbitration;
- FoundationPose `(vx, vy, wz)` visual servoing;
- command freshness, deadman timeouts, collision handling, and forwarding.

The dashboard owns:

- rendering live map/costmap, pose, Nav2 path, goal, feedback, and health;
- converting an intentional map click into a map-frame pose request;
- editing proposed waypoint lists before submission;
- invoking fixed allow-listed operations after explicit user input;
- displaying robot-side acceptance, feedback, results, and faults.

The dashboard **MUST NOT**:

- calculate or publish autonomous `(vx, vy, wz)`;
- advance waypoints using a browser/backend timer or distance calculation;
- infer goal success or readiness from UI history;
- re-publish goals to keep them alive;
- publish directly to Unitree sport RPC topics;
- allow legacy `WalkController`, Nav2, and alignment motion concurrently.

## 2. Deployed service contracts

### 2.1 Navigation

Repository sources:

```text
systemd/g1-nav-controller.service
scripts/run_g1_nav_controller.sh
```

Installed unit: `/etc/systemd/system/g1-nav-controller.service`.

The wrapper launches `robot_nav.launch.py` with:

```text
allow_state_changes:=true
enable_velocity_commands:=true
autostart:=false
launch_collision_monitor:=false
use_composition:=false              # default, environment-overridable
```

`autostart:=false` is intentional. Starting/restarting systemd neither arms
locomotion nor activates Nav2. Restarting loses active goals.

Current guarded command path:

```text
Nav2 -> /cmd_vel_nav -> velocity_smoother -> /cmd_vel_nav_smoothed --+
Box alignment ---------------------------> /cmd_vel_alignment ------+
     -> exclusive g1_velocity_mux -> /cmd_vel_selected
     -> collision-monitor output or configured bypass
     -> /cmd_vel_collision_filtered -> g1_velocity_guard
     -> /cmd_vel_safe -> g1_robot_interface -> Unitree sport RPC
```

The dashboard may request alignment but never selects velocity topics directly.
Collision Monitor being disabled in this commissioning profile is not
permission for another process to bypass the mux, guard, or interface.

An `AlignToBox` action is a self-contained task boundary. On acceptance the
controller selects alignment ownership, calls `prepare_locomotion`, waits for
readiness/perception, and executes continuous pursuit. The managed action
client then performs a zero-first cleanup and restores navigation ownership
on success, cancellation, timeout, or fault. It only clears a stop latch when
the full navigation safety set is healthy; otherwise it restores the
navigation mux source but reports cleanup as blocked and leaves locomotion
fail-closed. A dashboard workflow block sends one action goal and waits for
both its result and cleanup result; it must not reproduce those transitions.

The final guard applies source-specific health requirements from the mux state:
`navigation` requires cloud filtering, body TF, localization, and the robot
interface; `alignment` requires cloud filtering, body TF, and the robot
interface while the alignment action separately requires fresh odometry and
FoundationPose. `stopped`, a missing/stale mux state, or a missing required
health report always produces zero. The dashboard must use the action result
and `/g1/box_alignment/state`; it must not attempt to change these guard
requirements.

### 2.2 FoundationPose

`foundationpose.service` runs:

```text
foundationpose_service.py -> foundationpose_dds.py GPU worker
```

It is perception-only. Its DDS contract is in
`docs/FOUNDATIONPOSE_DDS_SERVICE.md`, including:

```text
rt/foundationpose/control
rt/foundationpose/status
rt/foundationpose/pose
rt/foundationpose/overlay/compressed
```

The deployed alignment controller runs robot-side and consumes this contract.
The dashboard displays its telemetry and requests a bounded action; it never
runs its control loop.

## 3. Target architecture

```text
                         ROBOT SIDE

 Unitree SLAM -> localization/TF -> Nav2 costmaps -> planner -> controller
                      |                 |             |          |
                      | robot pose      | map         | /plan    | velocity
                      +-----------------+-------------+----------+
                                                                  |
 FoundationPose -> box alignment controller -> exclusive mux -------+
                                                                  |
             velocity smoother -> safety gates -> robot interface-+

                         DASHBOARD

 DDS readers: map/costmap, path, pose, health, perception, diagnostics
 Fixed operation client: lifecycle, mapping, goal, cancel, stop, save/load
 UI: all existing 3D/perception views plus Nav2 map/path/goal/status
```

A browser reload or disconnect causes no state change. Robot-side freshness
and safety mechanisms, not the browser connection, are the motion deadman.

## 4. Authoritative state

| State | Source of truth |
|---|---|
| Nav2 lifecycle | lifecycle manager and managed nodes |
| Robot readiness | `/g1/robot/get_control_state` |
| Robot map pose | `map -> base_footprint` TF; use SLAM odometry only after validating its frame contract |
| Active navigation | NavigateToPose action/supervisor state, not an old `/plan` |
| Current path | fresh `/plan` with frame validation |
| Obstacles/costs | Nav2 costmap topics |
| Safety | `/g1/safety/status` and robot-interface state |
| FoundationPose | fresh status plus fresh valid pose |
| Motion owner | robot-side mux/supervisor state |

The `GetControlState.ready` boolean is the robot interface's authoritative
permission-to-forward result. Do not require `bridge_state == "ready"`:
`bridge_state` reports current bridge activity and is overwritten by the
velocity loop after owner/FSM validation. A motion-ready robot may normally
report `idle`, `stopped`, `stale_stopped`, or `active`.

### 4.1 Exact `GetControlState` and bridge semantics

`/g1/robot/get_control_state` returns:

```text
bool ready
bool armed
int32 fsm_id
string owner
string bridge_state
float64 command_age_s
int32 last_rpc_code
string fault
```

The implementation computes `ready` as:

```text
owner == expected_owner (currently "ai")
AND fresh observed fsm_id == 500
AND velocity_ready == true
```

`armed` is broader: the expected owner is selected and the FSM is not zero
torque. `armed == true` does not imply that velocity forwarding is ready.

Interpret `bridge_state` as diagnostics:

| `bridge_state` | Meaning | May `ready` be true? |
|---|---|---:|
| `disabled` | State changes or velocity forwarding disabled by configuration | No |
| `validating` | `prepare_locomotion` succeeded; waiting for periodic owner/FSM validation | Normally not yet |
| `ready` | Owner/FSM validation just established velocity readiness | Yes |
| `idle` | Ready bridge has no command to forward and no stop refresh pending | Yes |
| `stopped` | A fresh zero Twist was acknowledged | Yes |
| `stale_stopped` | A stale command was replaced by zero and acknowledged | Yes, until independent readiness becomes stale/fails |
| `active` | A fresh nonzero Twist was acknowledged | Yes |
| `not_ready` | Owner or FSM validation did not meet the contract | No |
| `state_stale` | Periodic owner/FSM validation expired | No for safe UI gating, even if a concurrent query briefly races the transition |
| `stop_latched` | Explicit stop/default startup latch blocks nonzero forwarding | No |
| `fault` / `stop_fault` | Validation or velocity/stop RPC failed | No |

`bridge_state == "stopped"` means zero velocity was most recently forwarded;
it does **not** mean the explicit stop latch is engaged. Conversely,
`bridge_state == "stop_latched"` means `/g1/robot/stop_motion` (or startup)
blocks future nonzero commands until a successful `prepare_locomotion` clears
the latch and validation completes.

The dashboard's **Ready** transaction is:

```text
1. Ensure Nav2 lifecycle is active (STARTUP only when appropriate).
2. Call /g1/robot/prepare_locomotion.
3. Poll /g1/robot/get_control_state until ready == true or timeout/fault.
4. Independently require fresh localization/TF and required safety health.
```

Enable **Run/Chạy** from the combined predicate:

```text
control_state.ready == true
AND control_state.owner == "ai"
AND control_state.fsm_id == 500
AND control_state.fault is empty
AND control_state.bridge_state is one of
    {"ready", "idle", "stopped", "stale_stopped", "active"}
AND Nav2 lifecycle is active
AND map/localization/TF are fresh
AND required safety components are healthy
AND navigation owns the motion mux (when the mux exists)
```

Do not gate **Run/Chạy** on the one literal value `"ready"`. Use the allowed
activity-state set above to reject transitional, stale-validation, latched,
disabled, and fault states while accepting a ready bridge that is simply
idle or currently forwarding zero. `"active"` indicates an existing motion;
submitting a replacement goal must be presented explicitly as preemption, not
as an ordinary first start. After explicit `stop_motion`, Run remains disabled
until the Ready transaction calls `prepare_locomotion` again and observes the
combined predicate.

## 5. Dashboard data plane

The backend is DDS-native through `unitree_sdk2py`. Follow the shared
participant, lifetime, and locking patterns in:

```text
backend/drivers/dds.py
backend/drivers/foundationpose_dds.py
```

Create `backend/drivers/nav2_dds.py`. It must tolerate absent publishers,
use queue depth one for latest-state streams, keep monotonic receive times,
validate source frames/timestamps, expose stale state, avoid heavy work in DDS
callbacks, and shut down cleanly.

Suggested getters:

```python
get_global_costmap()
get_local_costmap()
get_plan()
get_robot_pose()
get_navigation_health()
```

An old plan must disappear or be marked stale after cancel, completion,
lifecycle reset, service restart, or timeout.

### 5.1 Preserve visualization

Keep all existing useful components, including:

- G1 model and joints;
- LiDAR cloud and FOV;
- RealSense RGB-D;
- FoundationPose object, axes, mask/overlay, and diagnostics;
- arm and IK visualization;
- non-navigation status panels.

Add or replace only navigation data sources. The 2D navigation view renders:

- Nav2 global costmap or chosen robot-side map product;
- its origin, orientation, resolution, dimensions, and frame;
- robot pose in the same frame;
- the fresh Nav2-published `/plan` path;
- requested goal position and heading;
- action feedback/result and safety/lifecycle state;
- optional local-costmap overlay.

Do not remove `MappingViewer3D.jsx` components merely because `Map2D.jsx`
switches to Nav2 data.

### 5.2 Verify types and DDS names first

Do not copy guessed IDL. Record the installed Humble contracts:

```bash
ros2 topic type /global_costmap/costmap_raw
ros2 topic type /global_costmap/costmap_metadata
ros2 topic type /local_costmap/costmap_raw
ros2 topic type /plan
ros2 topic type /unitree/slam_mapping/odom
ros2 topic info -v /global_costmap/costmap_raw
ros2 interface show nav2_msgs/msg/Costmap
ros2 interface show nav2_msgs/msg/CostmapMetaData
ros2 interface show nav_msgs/msg/Path
ros2 interface show nav_msgs/msg/Odometry
```

`costmap_raw` is expected to use `nav2_msgs/msg/Costmap`, not a fictional
`nav2_msgs/OccupancyGrid`. Reproduce exact type names, fields, order,
signedness, sequences, nested types, and QoS.

ROS normally maps `/plan` to DDS `rt/plan`. Prove which name the Unitree
channel wrapper receives by testing both forms for `/plan` and
`/global_costmap/costmap_raw`; document the observed convention.

## 6. Map browser contract

Do not reuse a format that assumes the robot/map origin is at the array
center. Return:

```text
width, height, resolution
origin x/y and yaw or full quaternion
frame_id, source timestamp, backend version
raw uint8 cost cells
```

ROS indexing is:

```text
index = y_cell * width + x_cell
```

Canvas top-left coordinates are a rendering concern; invert rows exactly once
without redefining ROS indexing. Apply origin rotation:

```text
lx = (x_cell + 0.5) * resolution
ly = (y_cell + 0.5) * resolution
world_x = origin_x + cos(theta)*lx - sin(theta)*ly
world_y = origin_y + sin(theta)*lx + cos(theta)*ly
```

Use the inverse for clicks. Rolling costmap origins change, so associate a
click with the metadata version used to render it.

## 7. Path, goals, and waypoints

### 7.1 Published path

Draw the fresh path Nav2 publishes on `/plan`. Do not show the legacy
dashboard A*/Theta*/MPPI preview as though it were Nav2's path. Robot pose,
path, goal, and grid must share a validated frame, normally `map`.

### 7.2 Click-to-goal

A click selects position; confirmation also establishes yaw. Supported UI
patterns include click-drag heading or click, rotate an arrow, then **Go**.
Show the pose and heading before submission.

Validate finite values, map frame/bounds, metadata version, lifecycle, and
robot readiness. Send exactly one request. Current Humble `bt_navigator`
accepts one `geometry_msgs/PoseStamped` on `/goal_pose` and internally creates
or preempts NavigateToPose. This is acceptable initially; a robot-side action
adapter is preferred for authoritative feedback/result/cancel state.

### 7.3 Waypoints

The UI may create, reorder, edit headings, and remove proposed waypoints. It
must not execute them by watching distance and publishing the next one.

Waypoint execution is one robot-side operation owning current index,
tolerances, feedback, results, pause/cancel/stop, and failure policy. It must
survive browser refresh.

This workspace currently disables `NavigateThroughPoses` using
`navigate_through_poses_disabled.xml`. Each dashboard `Go to point` block must
therefore submit one managed `NavigateToPose` action and wait for its terminal
result before advancing the graph. This is sequential task orchestration, not
a browser/backend waypoint-following control loop: Nav2 still owns every path,
replan, velocity command, progress check, and goal completion. A generic route
must not be emulated using pose-distance calculations or periodic goal sends.

## 8. Command plane

Fixed low-rate operations may initially use bounded `ros2 service call` or
action-cancel subprocesses because the dashboard is DDS-native:

- mapping start/close;
- lifecycle startup/pause/resume/reset;
- prepare locomotion/stand and get control state;
- navigation cancel and robot stop;
- zero torque;
- map save/load.

Requirements:

- allow-listed constants choose services, types, and commands;
- request bodies cannot choose executables, topics, services, or paths;
- calls run outside the FastAPI event loop with timeouts;
- conflicting operations are serialized;
- results include structured stdout/stderr/failure reasons;
- map names are basenames constrained to `/home/unitree/maps`;
- shell helpers are never used for periodic control or velocities.

Cancel, stop, and zero torque are distinct:

- cancel ends NavigateToPose but keeps prepared state;
- stop serializes cancel plus robot-side stop and verifies stopped state;
- zero torque is a separate explicit high-consequence operation.

Every state change requires a user gesture. Mount, poll, reconnect, navigation,
or refresh is read-only.

## 9. HTTP API

`backend/api/navigation_api.py` is currently a proxy scaffold for a
nonexistent bridge. Replace it with a live adapter:

| Endpoint | Contract |
|---|---|
| `GET /api/navigation/state` | Live lifecycle, readiness, SLAM, goal/action, motion owner, and stream freshness |
| `GET /api/navigation/map` | Origin-aware current map/costmap and version |
| `GET /api/navigation/pose` | Fresh map-frame robot pose |
| `GET /api/navigation/plan` | Fresh Nav2-published path |
| `POST /api/navigation/goal` | Submit one validated `{x,y,yaw,frame_id:"map"}` |
| `DELETE /api/navigation/goal` | Cancel active navigation robot-side |
| `POST /api/navigation/stop` | Serialized cancel plus verified robot stop |
| `POST /api/navigation/start_mapping` | Fixed start-mapping operation |
| `POST /api/navigation/stop_mapping` | Fixed close-SLAM operation |
| `POST /api/navigation/arm` | Lifecycle/locomotion transaction with verification |
| `POST /api/navigation/disarm` | Explicit zero-torque operation |
| `POST /api/navigation/maps/save` | Constrained map save |
| `POST /api/navigation/maps/load` | Constrained load and initial-pose contract |
| `GET /api/navigation/health` | Stream, safety, lifecycle, and interface health |
| `POST /api/navigation/diagnose` | Explicit read-only `g1_nav_doctor --json`; never periodically polled |

Do not infer `goal.active` from `/plan`; action/supervisor state is authoritative.

The normal UI should translate live state into one compact operator message
such as **Ready to navigate**, **Map is not ready**, or **Robot is not ready
to walk**, followed by a short technician hint (`FSM 1 · stop_latched`). Raw
doctor blockers/stdout belong behind an explicit **Technical diagnosis**
control. Do not run a new ROS CLI process on the normal 2-second UI poll.

## 10. Frontend and legacy motion

Add a Nav2 map mode first if useful for regression testing, then make it the
navigation default. Add a controller panel with service availability,
lifecycle, readiness/FSM/owner/bridge/fault, SLAM, goal feedback, data
freshness, motion owner, safety, and busy operation.

Keyboard shortcuts must not fire in inputs/editors/modals, must ignore key
repeat, invoke the same APIs as visible buttons, and provide pending/result
feedback. Require confirmation for high-consequence operations.

The dashboard still contains `occupancy_2d`, `path_planner`,
`drivers/locomotion.py`, `DriveControl.jsx`, and direct `WalkController`
paths. Before deployment:

1. inventory every walking command path;
2. provide one feature flag selecting legacy or guarded Nav2, never both;
3. disable legacy follow/manual drive in Nav2 mode unless later routed through
   a robot-side exclusive mux and guarded chain;
4. preserve visualization-only legacy components.

## 11. FoundationPose alignment workflow

The implemented managed block follows this transaction:

```text
1. Nav2 reaches a conservative staging pose.
2. The completed Nav2 action has stopped commanding motion.
3. Mux switches NAVIGATION -> zero -> ALIGNMENT.
4. Robot-side controller consumes fresh FoundationPose transforms.
5. It publishes bounded `(vx, vy, wz)` through the guarded chain.
6. The managed client cancels/stops on any exit and restores NAVIGATION only
   after the zero-before-switch interval and safety/readiness checks.
7. Dashboard displays face, target, errors, commands, state, cleanup, and result.
```

The code-block graph uses `Go to point -> Align robot to object -> Go to
point`. The backend waits for each managed action; the browser only edits,
starts, stops, and displays the graph. Ctrl+C or dashboard Stop is delivered
as action cancellation and the alignment cleanup still runs.

Dashboard endpoints may expose the same robot-side task boundary:

```text
GET  /api/navigation/alignment/state
POST /api/navigation/alignment/start
POST /api/navigation/alignment/stop
POST /api/navigation/alignment/reacquire
```

The dashboard duplicates a `+pi/2` FoundationPose object-axis
correction and D435i mount math between visualization and backend IK. Before
motion alignment, establish one calibrated robot-side transform contract
shared by visualization, IK, and control.

## 12. Workspace prerequisite

`src/g1_nav_interfaces/srv/GetNavigationState.srv` is present and the
interfaces build cleanly. Keep that schema and the dashboard's navigation
state adapter synchronized; do not silently infer missing fields in the UI.

## 13. Implementation order

1. Capture live topic types, QoS, frames, publishers, and DDS names.
2. Resolve the missing interface build contract.
3. Implement/test exact DDS types and latest-state readers.
4. Test origin-aware map serialization and coordinate round trips.
5. Implement stale-aware pose/path/state getters.
6. Implement serialized fixed administrative adapters.
7. Replace the navigation API scaffold.
8. Add Nav2 map/path/pose/goal UI while preserving 3D/perception components.
9. Add click-and-heading one-shot goal submission.
10. Add waypoint editing only; defer execution to a robot-side contract.
11. Feature-gate every legacy walking path.
12. Test stationary, then commission short goals, cancel, stop, restart,
    stale-DDS, and dashboard-refresh behavior.

## 14. Acceptance criteria

- Dashboard restart/refresh causes no robot state change.
- An accepted robot-side goal does not depend on the browser remaining open.
- The UI path is the fresh Nav2-published path.
- Map clicks round-trip through moving/nonzero origins.
- Goal yaw is explicit; one confirmation sends one goal request.
- Cancel, stop, and zero torque have distinct verified outcomes.
- Stale data is marked and never treated as live.
- No legacy controller commands walking concurrently with Nav2.
- Autonomous commands pass through the configured guarded chain.
- Existing FoundationPose, RGB-D, LiDAR, robot, joint, arm, and 3D views remain.
- Sequential Go/Align/Go blocks advance only on robot-side terminal results.
- Alignment restores Nav2 transactionally without a dashboard control loop.

## 15. Operator diagnostics

Use the read-only doctor before changing services or parameters:

```bash
source /home/unitree/unitreeg1_ws/scripts/env.sh
ros2 run g1_nav_tools g1_nav_doctor
ros2 run g1_nav_tools g1_nav_doctor --watch
ros2 run g1_nav_tools g1_nav_doctor --goal 2.0 -0.5 0.0
```

It reports systemd, Nav2 lifecycle/action status, control FSM/owner/fault,
safety freshness, mux ownership/freshness, TF/odometry, costmap availability,
and the selected goal cell. Exit `0` means ready and exit `2` means at least
one blocking gate. A stale navigation source is informational while no goal
is active, but is blocking during an active goal.

## 16. Key files

| Repository | File | Role |
|---|---|---|
| `unitreeg1_ws` | `systemd/g1-nav-controller.service` | Navigation unit source |
| `unitreeg1_ws` | `scripts/run_g1_nav_controller.sh` | Fixed launch profile |
| `unitreeg1_ws` | `src/g1_nav_bringup/launch/robot_nav.launch.py` | Guarded launch |
| `unitreeg1_ws` | `src/g1_nav_bringup/config/nav2.yaml` | Nav2 parameters |
| `unitreeg1_ws` | `src/g1_nav_bringup/config/safety.yaml` | TF/localization/guard |
| `unitreeg1_ws` | `systemd/foundationpose.service` | Perception unit source |
| `unitreeg1_ws` | `docs/FOUNDATIONPOSE_DDS_SERVICE.md` | Perception contract |
| `web_dashboard` | `backend/api/navigation_api.py` | Scaffold to replace |
| `web_dashboard` | `backend/drivers/foundationpose_dds.py` | DDS pattern |
| `web_dashboard` | `backend/drivers/dds.py` | Shared DDS factory |
| `web_dashboard` | `frontend/src/features/mapping/Map2D.jsx` | 2D map/path/goal UI |
| `web_dashboard` | `frontend/src/features/mapping/MappingViewer3D.jsx` | Views to preserve |
| `web_dashboard` | `frontend/src/features/mapping/DriveControl.jsx` | Legacy authority to gate |
