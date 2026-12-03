# D — Current deployed code/config

## Primary robot workspace

`unitreeg1_ws` revision: `876d73cb424b8cc2d1cb891df3bd72de142f4830` on `main`, clean at snapshot time.

Included source packages:

- `g1_box_alignment`
- `g1_grasp_alignment`
- `g1_nav_bringup` (launch, Nav2, calibration, safety, collision and DDS config)
- `g1_nav_interfaces`
- `g1_nav_safety` (`body_tf`, localization adapter, velocity mux and guard)
- `g1_robot_interface`
- `realsense_rgbd_service`

Included runtime scripts cover FoundationPose DDS/service/supervision, RGB-D transport and the exact launch wrappers. Selected design/runbook documents are included beside them.

The active navigation service command was:

```text
ros2 launch g1_nav_bringup robot_nav.launch.py \
  launch_collision_monitor:=false allow_state_changes:=true \
  enable_velocity_commands:=true autostart:=false use_composition:=false
```

Thus Collision Monitor was explicitly disabled in the active launch profile. The downstream velocity mux/guard and robot interface were running. `runtime/` contains the installed systemd units and FoundationPose environment file.

## FoundationPose runtime

The active worker used the included `scripts/box.obj`, mesh scale 1.0, 10 Hz pipeline, resilient tracking, health fail/recover counts 3/2, reacquire confirmation count 3, max translation speed 1.5 m/s, max rotation speed 360 deg/s, finetuned-YOLO detector confidence 0.25, and no visualization output window. Large detector weights are excluded.

At snapshot time FoundationPose reported `model_state=warm`, `session_state=warm_idle`, `pose_valid=false`, no last error, and runtime interface `eth0`.

Configuration discrepancy to review: `/etc/default/foundationpose` still contains `G1_NAV_DDS_INTERFACE=eth1`, while the robot LAN and running navigation stack used `eth0`; the worker status also reported `eth0`.

## Dashboard adapters

Selected backend and transform/kinematics frontend files are from `web_dashboard` revision `4fb33c1288b63d6f9213c89cfc52f3c0dd9fdc2d`, branch `dev`, clean at snapshot time. This includes `foundationpose_dds.py`, its API/client, camera supervisor/process, box alignment/grip IK, body-frame/odometry/localization adapters, locomotion, joint/hand interfaces, related YAML/XML and state plumbing.

## Third-party versions (repositories omitted)

- NVLabs FoundationPose: `a1b694b83e633c2cb6115b9063d940a687759392`, with local changes captured in `patches/FoundationPose_local_changes.patch`; debug outputs excluded.
- carton-scene-segmentation: `ba233c6a883581c090f62949ab8a8456e74be66a`; untracked partial model/vendor content excluded.
- BotBrain: `b646f5ee2a2d9bc43ddc006c67a12ad366900f98`; untracked logs excluded.

Key runtime versions: ROS 2 Humble; Nav2 1.1.20; `rmw_cyclonedds_cpp` 1.3.4; librealsense 2.58.3; Torch 2.0.0+nv23.05; NumPy 1.24.4 in the FoundationPose venv; OpenCV 4.8.1; trimesh 4.4.9; SciPy 1.10.1.

