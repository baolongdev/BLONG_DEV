# Pipeline bring-up and integration check — 23/10/2026

## Code change

Updated `g1_nav_tools/scripts/nav_doctor.py` with an opt-in
`--activate-navigation` path. The default remains read-only. With the explicit
flag, it requires an active controller service, ready robot control state
(`owner=ai`, FSM 500, no fault), fresh/healthy safety components, fresh map/odom
TF, no active navigation goal, and a fresh velocity-mux state before calling
`/lifecycle_manager_navigation/manage_nodes` with `STARTUP`. It never submits a
navigation goal. Rebuilt only `g1_nav_tools`; the new CLI flag loads with
`ros2 run g1_nav_tools g1_nav_doctor --help`.

## Live integration run

The diagnostic must run under the robot's production ROS environment
(`unitreeg1_ws/scripts/env.sh`, CycloneDDS, domain 0). Running only after
`install/setup.bash` can produce incomplete DDS discovery and false reports.

1. Read-only preflight: robot control reported `ready=true`, `armed=true`,
   `owner=ai`, FSM 500, no fault; all five safety components were healthy and
   map→odom / odom→base TF fresh. Nav2 lifecycle nodes were `unconfigured`,
   which is expected because the service deliberately launches with
   `autostart=false`.
2. Called `/lifecycle_manager_navigation/manage_nodes` with `STARTUP`; response
   `success=true`. This activates the navigation stack but sends no goal.
3. Doctor then reported `ready=true`: controller, planner, BT navigator and
   velocity smoother active; `NavigateToPose` action available; local and
   global costmaps publishing; robot center cost 0/non-lethal; safety and TF
   healthy. The mux output remained zero while idle and no goal was active.
4. Started the installed `g1_grasp_alignment` dry-run action server and sent
   `large_box_v1`. FoundationPose supplied the live box pose
   `(0.540, -0.065, -0.230)` in the profile's alignment frame. The action
   proposed `yaw_right`, returned `DRY_RUN`, and reported
   `primitives_executed=0`. The server was stopped cleanly afterward.

This confirms the live perception→grasp-stance **decision** path and guarded
Nav2 activation. It does not confirm a navigation-to-box goal, a physical base
correction, or arm IK/approach. No base/arm/hand command or navigation goal was
sent.

## Remaining integration blockers

- Current `large_box_v1` graspability region, camera/body transform and primitive
  durations are explicitly provisional. The current pose is outside that
  region; `yaw_right` is a proposal, not an approved safe motion.
- No trustworthy target pose in `map` is available: the camera-to-body
  extrinsic has not been independently validated. Do not convert this image
  pose directly into a Nav2 goal.
- `g1_grasp_alignment` has no arm/hand motion. The existing dashboard IK uses a
  provisional robot-attached frame and is not connected to an arm trajectory
  executor with simultaneous collision-checked approach and synchronized
  completion criteria.
- The B0–B4 offline policy module is not yet wired to a fixed stance candidate
  generator, calibrated uncertainty samples, real IK/collision evaluation, or
  trial logger. This run is not a B0–B4 outcome.

The next safe software milestone is to validate the camera/body/object and
object-to-palm transforms, then implement and replay the synchronized arm
trajectory in simulation/offline logs. Only after that is a supervised physical
approach trial meaningful. Nav2 is currently left lifecycle-active but idle;
its mux output was verified zero and no goal was sent.
