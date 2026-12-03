# FoundationPose box alignment controller

Status: **dry-run by default; separately gated attended hardware commissioning
is in progress. The first yaw trial safely faulted after no measurable robot
response at 0.15 rad/s**.

`g1_box_alignment` consumes the existing `foundationpose.service` JSON status
and `camera_T_object` pose, applies the dashboard-validated camera mount,
optical-axis conversion, and `+pi/2` object correction, selects and locks the
box side facing the robot, and calculates a planar target at 0.35 m horizontal
robot-center to object-center distance.

The default launch and supplied systemd unit keep `dry_run=true` and create no
`geometry_msgs/Twist` publisher. The separate commissioning launch creates
`/cmd_vel_alignment` only when both `dry_run=false` and the explicit
`enable_motion_output=true` launch gate are present.

Two separately gated active profiles are available:

- `alignment_commissioning.launch.py` retains one-axis pulses, settle/observe
  checks, odometry-direction diagnostics, pulse count, and commanded-travel
  limits for calibration.
- `alignment_continuous.launch.py` is the simple operational visual-servo
  profile. It continuously publishes a combined bounded `(vx, vy, wz)` at the
  control rate until all errors remain within tolerance for the settle period,
  or the action duration expires. It does not use pulse count, per-pulse
  observation, progress counters, commanded-travel caps, or odometry-direction
  checks.

Continuous mode still fails closed on Ctrl+C/cancel, action timeout, stale or
jumping FoundationPose, lost robot readiness, stale odometry, lost mux
ownership/freshness, or an unhealthy final velocity guard. Those are command
and perception prerequisites rather than convergence heuristics.

The command model includes empirical gait-deadband compensation. Outside the
configured position/orientation bands, nonzero `vx` and `vy` are raised to at
least 0.12 m/s and yaw is raised to 0.30 rad/s. Active commissioning caps
linear motion at 0.12 m/s and yaw at 0.30 rad/s. It commands exactly one of
yaw, lateral, or forward motion for a bounded 0.25 s pulse, commands zero,
waits 0.45 s for the robot and estimator to settle, and evaluates the median
of three newer FoundationPose samples before permitting another pulse.

Active mode also requires fresh `/odom` (`odom -> base_footprint`) before and
during every pulse. Odometry confirms that the robot actually responded and
that its response was not opposite the requested direction. FoundationPose
remains the alignment-error source; odometry is an independent commissioning
response check and does not relax commanded-travel limits. The attended
commissioning launch faults after one pulse without odometry response; the
base configuration permits two. Two pulses without axis-specific
FoundationPose progress fault and stop-latch the controller.

The final velocity guard follows the mux's exclusive active source. Navigation
still requires `localization_adapter` health. Alignment does not require map
localization because it is a base-relative visual-servo action, but it still
requires healthy `cloud_filter`, `body_tf`, and `robot_interface`. The
alignment node independently subscribes to `velocity_guard` health and cannot
start or continue a pulse unless that final downstream guard reports ready. It
also observes `/cmd_vel_safe` during every pulse and faults if its command is
not seen at that final guarded output, separating command-path suppression from
an actual robot non-response.

## Interfaces

```text
Action server: /g1/box_alignment/align
State:         /g1/box_alignment/state
Object pose:   /g1/box_alignment/object_pose
Target pose:   /g1/box_alignment/target_pose
Inputs:        /foundationpose/status, /foundationpose/pose
Motion check:  /odom
Active output: /cmd_vel_alignment (commissioning launch only)
Mux service:   /g1/velocity_mux/set_source
Mux state:     /g1/velocity_mux/state
```

Example dry-run request:

```bash
ros2 action send_goal /g1/box_alignment/align \
  g1_nav_interfaces/action/AlignToBox \
  '{object_center_distance_m: 0.35, max_duration_s: 30.0}' --feedback
```

The dashboard block **Căn chỉnh robot để lấy vật** should submit this action
and display feedback/result. It must not calculate velocity.

Every accepted active goal owns its alignment transition: it selects
the alignment mux source, calls `/g1/robot/prepare_locomotion`, waits for the
robot interface and final guard to become ready, acquires valid perception, and
then starts pulsed or continuous control. Clients and dashboard blocks must not
duplicate those preparation state machines. The supplied managed client owns
the terminal transition: zero first, cancel/stop as necessary, then restore
the navigation source and locomotion readiness only when navigation safety is
healthy.

## Build and test

```bash
source /opt/ros/humble/setup.bash
colcon build --packages-select g1_nav_interfaces g1_box_alignment --symlink-install
source install/setup.bash
colcon test --packages-select g1_nav_interfaces g1_box_alignment
colcon test-result --verbose
```

Run manually:

```bash
source scripts/env.sh
ros2 launch g1_box_alignment alignment_dry_run.launch.py
```

The repository systemd unit remains dry-run-only. Active commissioning is
manual and attended; it is intentionally not a systemd service.

## Shared command path

```text
Nav2 controller -> velocity_smoother -> /cmd_vel_nav_smoothed --+
                                                               +-> g1_velocity_mux
Alignment controller -------------> /cmd_vel_alignment --------+       |
                                                                        v
                                                          /cmd_vel_selected
                                                                        |
                                                     collision monitor (optional)
                                                                        |
                                                            g1_velocity_guard
                                                                        |
                                                               /cmd_vel_safe
```

The mux forwards only `navigation`, `alignment`, or `stopped`. Every source
switch includes a 0.30 s zero interval and every selected source has a 0.25 s
deadman. Alignment cancellation and faults select `stopped` and call
`/g1/robot/stop_motion`, which requires `prepare_locomotion` before later
nonzero commands.

## First attended hardware trial

The current `g1-nav-controller.service` must be restarted once to load the new
mux topology. This cancels navigation and, because `autostart=false`, leaves
Nav2 waiting for the normal Ready operation.

```bash
sudo systemctl restart g1-nav-controller.service
source scripts/env.sh
ros2 node info /g1_velocity_mux
ros2 topic echo --once /g1/velocity_mux/state
```

Start FoundationPose tracking and confirm the box pose is stable. Cancel any
navigation goal. If `/controller_server/get_state` reports `active`, pause the
Nav2 lifecycle nodes; after a fresh service restart with `autostart=false`,
leave the already inactive/unconfigured Nav2 nodes alone. The mux, guard, robot
interface, and localization health nodes continue running either way:

```bash
ros2 service call /controller_server/get_state lifecycle_msgs/srv/GetState '{}'
# Only when the response label is "active":
ros2 service call /lifecycle_manager_navigation/manage_nodes \
  nav2_msgs/srv/ManageLifecycleNodes '{command: 1}'
```

The accepted action performs `prepare_locomotion` and waits for `ready: true`,
`owner: ai`, `fsm_id: 500`, and an empty fault. With a spotter, physical stop
control, and a cleared fall/motion area, launch:

```bash
ros2 launch g1_box_alignment alignment_commissioning.launch.py \
  enable_motion_output:=true \
  max_pulses:=1 \
  motion_axis:=yaw
```

In another terminal, pre-enter the emergency stop command, then use the
signal-aware client for a first 5 cm-class trial (for example, a box center near
0.55 m with a 0.50 m request):

```bash
ros2 run g1_box_alignment alignment_commission \
  --distance 0.50 --max-duration 8.0
```

Ctrl+C in this client cancels the action and calls the stop path. It then
performs the zero-first Nav2 restoration transaction and prints either
`cleanup=OK` or a fail-closed `cleanup=BLOCKED` reason. The underlying stop is:

```bash
ros2 service call /g1/robot/stop_motion \
  g1_nav_interfaces/srv/StopMotion '{}'
```

During an accepted action the client prints distinct `detail[PREPARE]=...` and
`detail[ACQUIRE]=...` messages from `/g1/box_alignment/state`, making robot
preparation, perception, mux, odometry, or final-guard waits visible.

Do not begin with a 0.35 m request. Validate 0.50, then 0.45, 0.40, and only
then 0.35 m, retaining the 0.10 m total-translation limit until recorded trials
show repeatable motion.

## Continuous pursuit

After the command signs and guarded output path have been physically checked,
stop any commissioning launch and start the separate continuous profile:

```bash
ros2 launch g1_box_alignment alignment_continuous.launch.py \
  enable_motion_output:=true
```

Start an attended action; the action prepares locomotion and clears any prior
stop latch automatically:

```bash
ros2 run g1_box_alignment alignment_commission \
  --distance 0.35 --max-duration 20.0
```

In this mode `max_pulses`, `motion_axis`, `max_total_translation_m`, and
`max_total_rotation_rad` do not terminate pursuit. The action duration is the
operator-selected convergence envelope. Velocity caps remain 0.12 m/s for
each linear axis and 0.30 rad/s yaw. Because Collision Monitor is disabled in
the present service profile, continuous operation requires an attended clear
area and immediate access to Ctrl+C or `/g1/robot/stop_motion`.

### One-command standalone run

For hardware testing without a dashboard, stop any other alignment launch and
run the controller plus client as one operation:

```bash
ros2 launch g1_box_alignment alignment_standalone.launch.py \
  enable_motion_output:=true \
  distance:=0.35 \
  max_duration:=20.0
```

The wrapper starts the continuous action server, submits one goal, streams
feedback, and shuts the controller down when the goal finishes. Ctrl+C cancels
and stop-latches. This wrapper is only an operator convenience; dashboard
integration should run the continuous server persistently and submit the same
`/g1/box_alignment/align` action directly.

The first yaw commissioning attempt at 0.15 rad/s produced no visible robot
motion; its apparent 0.006 rad FoundationPose change was within a measured
stationary span of about 0.022 rad. A subsequent 0.30 rad/s probe also produced
zero odometry response, but inspection showed that the navigation-mode final
guard had rejected it because SLAM localization was inactive. That result is
not evidence of a G1 yaw deadband. The source-aware guard correction must be
loaded before repeating the same 0.30 rad/s by 0.25 s probe. The launch
terminal reports each settled comparison in this form:

```text
pulse N axis=yaw FP error before -> median after; odom body=(dx, dy, dyaw)
```

Do not reverse the yaw sign based only on FoundationPose jitter. A clear
opposite-direction odometry response faults immediately and is the evidence
needed to review the Unitree yaw convention.

With `max_pulses:=1`, a correctly executed probe normally ends with
`FAULT: maximum pulse count reached`; that is the intended one-pulse
calibration stop, not a control-loop failure. Review the launch-terminal
FoundationPose/odometry comparison before increasing the budget. Only after
the response direction and magnitude are correct should a later attended run
use `max_pulses:=6 motion_axis:=auto` for multi-axis convergence. If yaw is
already within tolerance, the yaw-restricted probe faults before publishing a
nonzero lateral or forward command.

Active commissioning faults after one pulse if odometry reports less than the
configured minimum response. Thus `no odometry-confirmed motion after command
pulses` specifically means the higher-rate motion estimate did not confirm
that the gait executed the probe.

After commissioning, keep the mux stopped until the operator explicitly
returns to navigation. If a trial canceled or faulted, clear the stop latch
first. Resume with command `2` only if Nav2 was paused; use the dashboard Ready
operation (command `0`) if Nav2 was never started after the service restart.
Then restore its command source:

```bash
ros2 service call /g1/robot/prepare_locomotion \
  g1_nav_interfaces/srv/PrepareLocomotion '{}'
ros2 service call /lifecycle_manager_navigation/manage_nodes \
  nav2_msgs/srv/ManageLifecycleNodes '{command: 2}'
# Or command 0 when performing a fresh Ready/startup operation.
ros2 service call /g1/velocity_mux/set_source \
  g1_nav_interfaces/srv/SetVelocitySource '{source: navigation}'
```

## Remaining production gates

Do not promote the gated commissioning controller to an unattended dashboard
or systemd production workflow until all of the following are complete:

- physical verification of `base_footprint` to D435i optical transform;
- live arbitrary-yaw trials and measured 0.35 m center distance;
- physical validation of the mux and per-source deadman on the robot;
- target-aware safety/collision policy for the expected box and unrelated obstacles;
- progress, maximum-travel, acceleration, and pose-loss tests;
- recorded low-speed hardware commissioning results.
