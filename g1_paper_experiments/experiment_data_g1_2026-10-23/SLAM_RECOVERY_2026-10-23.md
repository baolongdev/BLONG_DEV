# SLAM recovery check — 23/10/2026

## Result

SLAM mapping was inactive. Unitree DDS endpoints for `/unitree/slam_mapping/odom` and `/unitree/slam_relocation/odom` were visible, but neither was producing messages. The localization adapter parameters already matched `/unitree/slam_mapping/odom`, parent frame `map`, child frame `livox_frame`; no code or configuration change was needed.

Robot interface reported owner `ai`, FSM 500, `ready=true`, and no fault. Through its managed service I issued `/g1/robot/start_mapping`; response: `success=true`, `error_code=0`, `Successfully started mapping.`

After start:

- `/unitree/slam_mapping/odom`: ~9.97 Hz over an 8 s check.
- `localization_adapter` and `velocity_guard`: `ready=true`, `healthy`.
- `robot_interface`, `body_tf`, `cloud_filter`: healthy during the check.
- `map→odom` and `odom→base_footprint` TF were fresh.
- No velocity or arm command was issued by this recovery check.

This starts an active mapping session; it does not load a saved persistent map. `/home/unitree/maps` contained no files at inspection time.

## Navigation and experiment execution status

The read-only `g1_nav_doctor` check still reports navigation not ready: Nav2 controller/planner/BT/velocity smoother lifecycle nodes are `unconfigured`, costmaps are unavailable, and the `NavigateToPose` action server is absent. This matches the navigation service launched with `autostart=false`; no navigation goal was sent.

The installed box/grasp packages currently describe dry-run alignment and do not expose an arm IK or synchronized two-arm trajectory executor implementing B0–B4. Their configs have `dry_run: true` and `enable_motion_output: false`. SLAM is publishing and the localization safety gate recovered, but physical B0–B4 approach trials cannot be run from this deployed implementation. I did not activate Nav2 or arm/base motion as a substitute for the missing trial policies.

After SLAM recovery, I did run one `large_box_v1` grasp-stance **dry-run**. It returned proposed primitive `yaw_right`, reported box state `(0.540 m, -0.063 m, -0.227 rad)`, and `primitives_executed=0`. The launch log confirmed `DRY RUN (no Twist publisher)`. Full result: [ALIGNMENT_DRY_RUN_2026-10-23.md](ALIGNMENT_DRY_RUN_2026-10-23.md). This verifies the dry-run software path only; it is not a B0 physical outcome.

## Reproduction and evidence

- Start request: `ros2 service call /g1/robot/start_mapping g1_nav_interfaces/srv/SlamTrigger "{}"`
- Read-only SLAM rate: `/unitree/slam_mapping/odom`, ~10 Hz.
- Safety verification: `g1_nav_doctor --json --sample-seconds 2`; all five safety components and TF were healthy/fresh, while Nav2 lifecycle/action/costmaps remained unavailable.
- Relevant implementation/config: `/home/unitree/unitreeg1_ws/src/g1_nav_safety/src/localization_adapter_node.cpp`, `/home/unitree/unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml`, `/home/unitree/unitreeg1_ws/src/g1_grasp_alignment/README.md`.

The `start_mapping` service remains active to preserve current SLAM output. G1 has not moved during this recovery check.
