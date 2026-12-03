# Capture checklist

## Before freezing the main protocol

- Establish an independent object-pose reference and measure its transform/calibration residual.
- Publish or record the real camera-to-body transform; the existing `base_to_camera_*` values are provisional.
- Freeze camera/head posture or measure it per sample.
- Add articulated Inspire-hand/palm geometry or explicitly define the palm frame used for target error and collision checking.
- Verify arm approach can be canceled and returns to a safe state.
- Validate every outcome threshold on pilot data, then freeze `main-v1` without using final-evaluation outcomes.

## Before each trial

- Assign `trial_id` from the schedule; never reuse it.
- Record Git commits, dirty diffs, config bundle hash, model/weight identifier and calibration revision.
- Place the robot, box and occluder using the frozen layout marks.
- Start independent reference tracking and confirm clock synchronization.
- Start overview video with visible trial slate.
- Start rosbag before any navigation or observation action.
- Confirm safety stop and operator are ready.

## Required streams

Record at original timestamps where available:

- `/camera/aligned/color/image_raw`
- `/camera/aligned/depth/image_raw`
- `/camera/aligned/camera_info`
- `/camera/aligned/status`
- `/foundationpose/pose`
- `/foundationpose/status`
- `/foundationpose/overlay/compressed`
- independent reference-pose topic
- `/tf`, `/tf_static`, `/dog_odom`, `/odom`
- `/lowstate`, `/secondary_imu`
- alignment/readiness state and selected stance/candidate diagnostics
- `/cmd_vel_alignment`, `/cmd_vel_selected`, `/cmd_vel_safe`
- `/g1/velocity_mux/state`, `/g1/safety/status`
- arm/hand commands and measured joint/finger feedback
- active-sensing candidate scores and selected-view reason
- phase events with decision and command timestamps

If a required non-image diagnostic does not yet exist as a ROS topic, log it as JSONL with source and receive timestamps and link it by `trial_id`.

## During each trial

- Follow the assigned method; do not switch methods after observing difficulty.
- Record every readiness blocker and every selected active view.
- Execute physical approach for every `ready=true` decision unless a safety abort occurs.
- Record all human intervention, including repositioning, manual reset or emergency stop.
- Keep recording through terminal status and safe stop.

## After each trial

- Complete the one-row summary even for rejection or failure.
- Verify bag readability and topic counts.
- Save before/after images for active-view trials.
- Hash logs and video.
- Mark exclusions only using the frozen exclusion list; create a new ID for reruns.

