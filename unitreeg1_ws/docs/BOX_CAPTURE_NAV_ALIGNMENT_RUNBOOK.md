# Navigate to, align with, and leave a box

This runbook describes the current attended operation for moving the Unitree
G1 from pose A to a staging pose B, visually aligning its body with a box, and
then navigating from B to a placement pose C.

The implemented box action aligns the robot body; it does **not** command the
arms, hands, or gripper. In the current system, `ALIGNED` means the robot is at
the requested robot-center-to-box-center distance and is facing the selected
box face. A physical grasp/capture action must be inserted at the marked step
after a separately tested manipulation controller exists.

## Current operation

```text
start mapping and activate Nav2
              |
              v
managed navigation preflight
              |
              v
NavigateToPose(A -> B) -- failure --> stop; do not align
              |
          SUCCEEDED
              v
managed AlignToBox at 0.35 m -- failure --> restore Nav2; do not continue
              |
           ALIGNED
              v
future grasp/capture action (not implemented)
              |
              v
managed cleanup has restored navigation
              |
              v
NavigateToPose(B -> C)
```

Nav2 may remain active while box alignment runs. The velocity mux gives only
one controller ownership at a time, so a normal successful transition back to
navigation does not require restarting Nav2.

## Safety and operating assumptions

- Run active alignment only as an attended hardware test with a spotter and
  immediate access to the physical stop control.
- Keep the travel area clear. Collision Monitor is disabled in the current
  `g1-nav-controller.service` profile.
- Cancel any active navigation goal before starting alignment if navigation
  did not already end in `SUCCEEDED`.
- Use `0.35 m` or more for `object_center_distance_m`. The controller rejects
  values below its configured `0.35 m` hard minimum; `0.32 m` is invalid.
- Ctrl+C in `alignment_commission` cancels and stops the action, then performs
  a zero-first attempt to clear the stop latch and restore Nav2. Continue only
  when it prints `cleanup=OK`; `cleanup=BLOCKED` means resolve the reported
  safety/readiness fault manually.
- Do not proceed to the next operation after an aborted, rejected, canceled,
  timed-out, or faulted action.

## 1. Source the workspace

Run this in every terminal used for ROS commands:

```bash
cd /home/unitree/unitreeg1_ws
source scripts/env.sh
```

## 2. Verify the persistent services

Check the systemd processes:

```bash
systemctl is-active g1-nav-controller.service
systemctl is-active foundationpose.service
```

Both should print `active`. For diagnostics:

```bash
sudo systemctl status g1-nav-controller.service
sudo systemctl status foundationpose.service
```

Check that the required ROS services exist:

```bash
ros2 service list | grep -E \
  '/g1/robot/(start_mapping|prepare_locomotion|get_control_state|stop_motion)|/g1/velocity_mux/set_source|/lifecycle_manager_navigation/manage_nodes'
```

Check whether a persistent alignment action server is already running:

```bash
ros2 action list -t | grep /g1/box_alignment/align
```

If it is running, the expected entry is:

```text
/g1/box_alignment/align [g1_nav_interfaces/action/AlignToBox]
```

Do not start a second alignment node when that action already exists.

An installed `g1-box-alignment.service` is deliberately dry-run-only. Check
both its systemd state and the parameters of any discovered action server:

```bash
systemctl is-active g1-box-alignment.service
ros2 param get /g1_box_alignment dry_run
ros2 param get /g1_box_alignment enable_motion_output
ros2 param get /g1_box_alignment control_mode
```

An active controller capable of the operation in this runbook must report
`dry_run: false`, `enable_motion_output: true`, and `control_mode: continuous`.
If the dry-run systemd unit owns the action, stop only that unit before
starting an attended active launch:

```bash
sudo systemctl stop g1-box-alignment.service
```

## 3. Start mapping and activate Nav2

Start the Unitree mapping session once:

```bash
ros2 service call /g1/robot/start_mapping \
  g1_nav_interfaces/srv/SlamTrigger '{}'
```

Wait for a successful response and for the map/localization streams to become
healthy. A useful transform check is:

```bash
ros2 run tf2_ros tf2_echo map base_footprint
```

Wait until it prints a current transform, then press Ctrl+C. This Ctrl+C only
stops the read-only transform viewer.

Inspect the Nav2 lifecycle state:

```bash
ros2 service call /controller_server/get_state \
  lifecycle_msgs/srv/GetState '{}'
```

Apply exactly one of these cases:

- If the label is `unconfigured`, start Nav2:

  ```bash
  ros2 service call /lifecycle_manager_navigation/manage_nodes \
    nav2_msgs/srv/ManageLifecycleNodes '{command: 0}'
  ```

- If the label is `inactive`, resume Nav2:

  ```bash
  ros2 service call /lifecycle_manager_navigation/manage_nodes \
    nav2_msgs/srv/ManageLifecycleNodes '{command: 2}'
  ```

- If the label is `active`, do not send another lifecycle command.

Confirm that the navigation action is available:

```bash
ros2 action list -t | grep /navigate_to_pose
ros2 action info /navigate_to_pose
```

## 4. Record valid map poses B and C

When the robot is physically at a pose that should be reused, inspect its
current `map -> base_footprint` transform:

```bash
ros2 run tf2_ros tf2_echo map base_footprint
```

Copy the translation into `position` and the quaternion into `orientation`.
Stop the viewer with Ctrl+C. Record separate poses for the box staging point B
and placement point C. The staging point must leave enough obstacle clearance
for Nav2; the alignment controller performs only the final box-relative
approach.

Example pose B used below:

```yaml
position:    {x: 2.0, y: -0.5, z: 0.0}
orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
```

Example pose C used below:

```yaml
position:    {x: 0.5, y: 1.5, z: 0.0}
orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
```

These are examples, not validated locations for a particular map.

## 5. Prepare navigation

Prepare the G1 locomotion state:

```bash
ros2 service call /g1/robot/prepare_locomotion \
  g1_nav_interfaces/srv/PrepareLocomotion '{}'
```

Check readiness:

```bash
ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'
```

Do not move until the response has all of the following:

```text
ready: true
fsm_id: 500
owner: ai
fault: ''
```

Select Nav2 as the velocity owner:

```bash
ros2 service call /g1/velocity_mux/set_source \
  g1_nav_interfaces/srv/SetVelocitySource \
  '{source: "navigation"}'
```

The mux intentionally commands zero for 0.30 seconds while changing sources.

## 6. Navigate from A to staging pose B

Use the Nav2 action, because it provides feedback and a terminal result that
can safely gate alignment:

```bash
ros2 action send_goal /navigate_to_pose \
  nav2_msgs/action/NavigateToPose \
  '{
    pose: {
      header: {frame_id: "map"},
      pose: {
        position: {x: 2.0, y: -0.5, z: 0.0},
        orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
      }
    }
  }' \
  --feedback
```

Wait for `SUCCEEDED`. If the result is anything else, stop the sequence and
resolve navigation/localization/costmap health before alignment.

For manual UI testing only, `/goal_pose` may be published once. Never omit
`--once`, or the CLI will repeatedly republish the goal:

```bash
ros2 topic pub --once /goal_pose geometry_msgs/msg/PoseStamped \
  '{
    header: {frame_id: "map"},
    pose: {
      position: {x: 2.0, y: -0.5, z: 0.0},
      orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
    }
  }'
```

The topic form has no authoritative result for sequencing, so the dashboard
workflow should use `NavigateToPose`.

## 7. Confirm FoundationPose tracking

The box must be visible and its pose stable before active alignment. Confirm
that FoundationPose topics and the alignment action are present:

```bash
ros2 topic info /foundationpose/status
ros2 topic info /foundationpose/pose
ros2 topic echo --once /foundationpose/status
```

If the box is not being tracked, do not start alignment. Start or reset the
FoundationPose tracking session using its existing operator workflow first.

## 8. Align the robot with the box

Choose exactly one of the following operating models.

### Option A: one-command attended operation

Use this when no persistent `/g1/box_alignment/align` action server is running:

```bash
ros2 launch g1_box_alignment alignment_standalone.launch.py \
  enable_motion_output:=true \
  distance:=0.35 \
  max_duration:=18.0
```

This starts the continuous controller, submits one goal, prints feedback, and
shuts the controller down after the action finishes.

### Option B: persistent server plus action client

Start the server in a dedicated terminal only if it is not already running:

```bash
ros2 launch g1_box_alignment alignment_continuous.launch.py \
  enable_motion_output:=true
```

In the operator terminal, request alignment:

```bash
ros2 run g1_box_alignment alignment_commission \
  --distance 0.35 \
  --max-duration 18.0
```

The alignment action internally calls `prepare_locomotion`, selects the
`alignment` mux source, waits for readiness and perception, and continuously
commands bounded `(vx, vy, wz)` until convergence or timeout. Clients must not
duplicate that internal preparation while the action is running.

The supplied `alignment_commission` client prints successful completion as:

```text
result=ALIGNED: <completion message>
```

The underlying action result carries `success: true` and
`final_state: ALIGNED`.

On rejection, fault, timeout, or Ctrl+C, do not perform a grasp or advance the
sequence. Inspect the action message and require `cleanup=OK` before a later
independent navigation request.

## 9. Capture/grasp the box

No executable manipulation action is currently connected to this workflow.
At this point the robot is only body-aligned and ready for a separately
validated grasp operation.

Future dashboard orchestration should insert a robot-side action such as:

```text
NavigateToPose(B) -> AlignToBox -> GraspBox -> NavigateToPose(C)
```

`GraspBox` must return success before navigation to C is permitted. Do not add
a sleep timer or assume that `AlignToBox` physically captured the object.

## 10. Confirm control returned to Nav2

The managed alignment client performs this transaction automatically on every
terminal path. A successful cleanup prints:

```text
cleanup=OK: navigation source and locomotion readiness restored
```

For operator verification, recheck the control and mux states:

```bash
ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'
ros2 topic echo --once /g1/velocity_mux/state
```

Require `ready: true`, `fsm_id: 500`, `owner: ai`, an empty fault, and
`active_source: navigation`. Do not repeat preparation/source calls after
`cleanup=OK`.

Normally Nav2 is still `active`. Verify it if uncertain:

```bash
ros2 service call /controller_server/get_state \
  lifecycle_msgs/srv/GetState '{}'
```

Only send lifecycle command `2` if the state is `inactive`. Use command `0`
only for `unconfigured`; do nothing when it is already `active`.

## 11. Navigate from B to placement pose C

Replace the example coordinates and quaternion with the recorded pose C:

```bash
ros2 action send_goal /navigate_to_pose \
  nav2_msgs/action/NavigateToPose \
  '{
    pose: {
      header: {frame_id: "map"},
      pose: {
        position: {x: 0.5, y: 1.5, z: 0.0},
        orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
      }
    }
  }' \
  --feedback
```

Wait for `SUCCEEDED`. A future placement/release action belongs after this
result; it is not currently implemented by the alignment package.

## 12. Stop safely when needed

The software stop command sends zero velocity and latches nonzero bridge
commands off:

```bash
ros2 service call /g1/robot/stop_motion \
  g1_nav_interfaces/srv/StopMotion '{}'
```

After invoking it, the next motion operation must call `prepare_locomotion`
and verify readiness again.

Do not close SLAM merely to switch between Nav2 and box alignment. Keep the
same map session for A, B, and C so every pose remains in the same `map` frame.
Saving or closing the map is a separate end-of-session operation and should
only occur after navigation is stopped.

## Failure checklist

### Alignment goal rejected

Check for an existing active goal and verify that the requested distance is at
least `0.35`:

```bash
ros2 action info /g1/box_alignment/align
```

### Robot does not move

Run the consolidated read-only doctor first:

```bash
ros2 run g1_nav_tools g1_nav_doctor
```

For raw readiness, mux ownership, and safety state:

```bash
ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'
ros2 topic echo --once /g1/velocity_mux/state
ros2 topic echo --once /g1/safety/status
```

For logs:

```bash
journalctl -u g1-nav-controller.service -n 100 --no-pager
journalctl -u foundationpose.service -n 100 --no-pager
```

### Alignment failed or was canceled

Leave the sequence stopped. After resolving the cause, either retry alignment
or explicitly prepare locomotion and return the mux to navigation. Never let a
dashboard advance to the grasp or destination block from a non-success result.

## Dashboard block contract

The later dashboard sequence should contain only task-level blocks:

```text
Đi đến điểm lấy vật (B)
Điều chỉnh tư thế robot để lấy vật (0.35 m)
Lấy vật                              [future]
Đi đến điểm đặt vật (C)
Đặt vật                              [future]
```

The backend graph is a task orchestrator, not a control loop. Each navigation
block runs the managed preflight, submits one `NavigateToPose`, and waits for
its terminal result while Nav2 owns all path/control behavior. The alignment
block submits `AlignToBox`, waits for `ALIGNED`, and waits for its transactional
Nav2 cleanup. Any failure terminates the graph rather than advancing.
