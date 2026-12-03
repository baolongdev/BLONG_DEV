# G1 grasp-stance alignment

Standalone, dry-run-first final alignment for a known box and known grasp.
It does not use Nav2 and does not execute arm or hand motion. It observes
FoundationPose, accepts any pose inside a calibrated graspability region, and
otherwise performs one bounded gait primitive followed by zero + settle.

## Non-negotiable preparation

- Fix the head/camera in the posture represented by `base_to_camera_*`.
- Keep arms in a compact barehand posture during primitive commissioning.
- Start FoundationPose, Nav2 safety/velocity mux, localization/odometry, and
  prepare locomotion. Collision monitor and velocity guard remain enabled.
- The included `large_box_v1` region and primitive durations are provisional.

## Build

```bash
cd /home/unitree/unitreeg1_ws
source /opt/ros/humble/setup.bash
colcon build --packages-up-to g1_grasp_alignment
source install/setup.bash
```

## 1. Record the known-good stance (no motion)

Manually place the robot and box at a proven grasp posture, keep the robot
stationary, and run:

```bash
ros2 run g1_grasp_alignment grasp_pose_calibrate --samples 30
```

Repeat while perturbing x/y/yaw and record which hardcoded barehand grasp
would still succeed. Put conservative bounds in `config/grasp_profiles.yaml`.

## 2. Dry-run decision test

```bash
ros2 launch g1_grasp_alignment grasp_alignment_dry_run.launch.py
ros2 run g1_grasp_alignment grasp_align --profile large_box_v1
```

If outside the region, the result is `DRY_RUN` and reports exactly one proposed
primitive. No `/cmd_vel_alignment` publisher exists in dry-run mode.

## 3. Barehand single-primitive commissioning

Start the node in another attended terminal:

```bash
ros2 launch g1_grasp_alignment grasp_alignment_standalone.launch.py \
  enable_motion_output:=true max_primitives:=1 allowed_primitive:=forward
```

Place the box so `forward` is the required correction. Repeat separately for
`left`, `right`, `yaw_left`, and `yaw_right`. Backward is disabled by default.
Measure odometry before/after each trial and update primitive durations only
after repeated trials. For commissioning, prefer the two-terminal node/client
method below: Ctrl+C in the **client terminal** cancels the action while the
controller remains alive long enough to publish zero and restore the Nav2 mux.
Ctrl+C on the whole launch still fails safe because the mux input becomes
stale and outputs zero, but may not restore navigation ownership automatically.

For machine-readable odometry deltas, start the active node without its
automatic client, then run the trial helper. The simplest method is:

```bash
ros2 run g1_grasp_alignment grasp_alignment_node --ros-args \
  --params-file install/g1_grasp_alignment/share/g1_grasp_alignment/config/grasp_profiles.yaml \
  -p dry_run:=false -p enable_motion_output:=true

ros2 run g1_grasp_alignment grasp_primitive_trial forward
```

The helper permits exactly one named primitive and prints body-frame dx/dy/
dyaw. Repeat each direction 5–10 times. A backward trial additionally requires
`backward --allow-backward`.

## 4. Attended automatic barehand alignment

Only after all primitive signs and measured displacements are verified:

```bash
ros2 launch g1_grasp_alignment grasp_alignment_standalone.launch.py \
  enable_motion_output:=true max_duration:=30 max_primitives:=12 \
  allowed_primitive:=auto
```

Success means the observed box remained inside the entire x/y/yaw region for
`stable_time_s`; it does not mean error converged to a single perfect pose.

## Remaining calibration unknowns

- Actual pelvis-to-camera transform for the exact fixed head posture.
- Proven graspability x/y/yaw bounds for the hardcoded grasp.
- Mean and variance of every primitive on the operating floor.
- Whether the selected FoundationPose object-axis correction matches the box
  CAD frame in every detection orientation.
- Stable final foot stance and whether lateral primitives leave both feet flat.
