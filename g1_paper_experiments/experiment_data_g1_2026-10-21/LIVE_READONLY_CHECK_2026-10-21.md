# Live read-only data-path check — 2026-10-21

Status: diagnostic check only; **not an experiment trial**. No body or arm command was sent, no new rosbag was recorded, and no prior static trial was repeated.

## Observed

- USB enumeration showed one directly connected depth camera: Intel RealSense D435i, serial `242322075905`.
- The RealSense service reported aligned RGB-D streaming at 640 × 480, 15.55 measured native FPS, matching native color/depth timestamp domains, and 0.121 ms reported native color-minus-depth offset. These are service diagnostics, not a synchronized robot-to-camera calibration result.
- During a short read-only ROS subscription check, `/camera/aligned/color/image_raw` was observed at approximately 5.14–5.25 Hz and `/camera/aligned/depth/image_raw` at approximately 12.85–13.38 Hz. This short subscriber-side sample is not a stable throughput benchmark; the mismatch needs investigation before runtime claims.
- The ROS graph reported zero publishers for `/camera/aligned/camera_info`; a live `CameraInfo` message could not be read in this check. Existing calibration YAML therefore remains the available intrinsics record, not a live-stream cross-check.
- Before the perception-only run, `/foundationpose/status` reported `session_state=warm_idle` and `pose_valid=false`.
- The live TF samples contained `odom → base_footprint → robot_center` and static `robot_center → livox_frame`; no camera optical frame was present. This matches the earlier preflight limitation and leaves camera-to-body TF unvalidated.
- After sourcing `/home/unitree/unitreeg1_ws/install/setup.bash`, the custom Unitree/G1 interfaces were readable. A live `/g1/safety/status` sample reported `ready=false`, reason `waiting for SLAM localization`. A live `/g1/velocity_mux/state` sample reported `source_fresh=false`, `output_zero=true`, message `selected source stale; output zero`. No command was sent.
- Short four-second frequency probes observed no `/lowstate` or `/dog_odom` messages. Treat this as missing feedback in this check, not proof that those publishers are permanently absent. Without those samples, synchronized joint/body feedback could not be confirmed.
- During the same brief probes, safety status published at roughly 66–83 Hz and velocity-mux state at roughly 30.3 Hz. These are short observed topic rates, not full-system runtime or decision latency.

## Perception/runtime-only capture

A single live RGB preflight image and a short FoundationPose run were collected in `live_runtime_check_2026-10-21/`. The image shows the box and AprilTag in view. FoundationPose reached `tracking`; first observed tracking was about 24.5 s after the start request under approximately 1 Hz status polling. The session was stopped afterward and verified `warm_idle` with `pose_valid=false`. No robot or arm command was sent.

- `foundationpose_runtime_samples.csv` / `foundationpose_runtime_summary.json`: 31 unique diagnostic snapshots over 24.24 s; all 31 were pose-valid, with exact RGB/depth source-frame ID matches in 31/31 samples. These are correlated snapshots from one stationary arrangement, not 31 independent trials.
- Perception-worker timing: pipeline rate median 2.28 Hz / p95 2.41 Hz; cycle compute median 431 ms / p95 591 ms; YOLO inference 73 / 123 ms; tracking inference 300 / 456 ms. These exclude downstream decision, planning, command and pose-at-command latency.
- Diagnostic signals: projected depth coverage median 0.958 / p95 0.966; visible fraction 1.0; YOLO/CAD IoU median 0.776 / p95 0.783. This is health/repeatability information only; no independent reference pose was available, so it is not accuracy or calibrated uncertainty.
- The worker-reported `pose_age_ms` was 0 for every sample. Do not interpret that as pose age at a readiness decision or command.
- `system_load_samples.csv` / `system_load_summary.json`: 11 approximately 1 Hz whole-system `tegrastats` samples while FoundationPose was running. Median CPU utilization averaged over 8 cores was 60.1% (p95 76.9%); GR3D 14% (p95 38%); RAM 9.66/15.39 GB median. These are host-level, not FoundationPose process-only utilization. The detector diagnostic reports device 0.

## What this does and does not establish

This check confirms that the D435i service and FoundationPose perception pipeline can produce a valid pose in the current view. It also confirms that the current safety gate is not ready and the mux is holding zero output. It does **not** provide an independent object-pose reference, calibrated pose uncertainty, synchronized body/joint feedback, palm endpoint error, physical approach outcome, or full-system latency. The earlier 2026-10-21 report remains the source for the existing static FP/AprilTag agreement and repeatability numbers; those were not re-collected here.

## Next prerequisites

1. Resolve the current localization/safety readiness cause and verify that the mux reports a fresh source; do not bypass its zero-output guard.
2. Restore/publish `CameraInfo`, confirm `/lowstate` and `/dog_odom` feedback, and add/validate the camera optical-to-body transform.
3. Establish an independent physical reference for the box and both palms before reporting calibrated uncertainty or numeric palm endpoint errors.
4. Re-run collision-aware, joint-state-aware bimanual feasibility/path checks before any approach command. The existing live IK diagnostic fails both targets under the provisional transform, so this check did not authorize robot motion.
