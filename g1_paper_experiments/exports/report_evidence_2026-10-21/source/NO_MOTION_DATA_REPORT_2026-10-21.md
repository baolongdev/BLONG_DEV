# No-motion data collection and cross-check — 2026-10-21

All robot/body/arm command publishers were left untouched. The only commanded lifecycle change was starting and then stopping the local FoundationPose perception session. FoundationPose returned to `warm_idle` after capture.

Compact per-capture summary: `NO_MOTION_TRIAL_SUMMARY_2026-10-21.csv`.

## 1. FoundationPose against the fiducial pseudo-reference

Use `preflight_live/ref_check_003_analysis/` for the existing synchronized same-camera capture. It contains 127 source-time pairs (33 ms maximum skew, no interpolation), with 6.75 mm mean / 7.06 mm p95 translation disagreement and 1.03° mean / 1.16° p95 D2 box-symmetry rotation disagreement. FoundationPose reported tracking in 64/64 status messages; AprilTag was valid in 193/193 reference-status messages. The two estimators used the same D435i. This is estimator agreement against a fiducial-derived pseudo-reference, not independent ground-truth accuracy; the 127 frames are correlated and come from one object placement.

## 2. New stationary tracking repeat

`static_feedback_003/capture_002/` contains a 20.0 s typed read-only capture. FoundationPose produced 46 valid pose messages and 39/39 sampled status messages were `tracking` / `pose_valid=true`. Mean mask/CAD IoU was 0.918, mean projected depth coverage 0.989, mean visible fraction 1.0 and median pipeline rate 2.37 Hz.

Across 45 adjacent valid pose pairs, the measured temporal change was 0.193 mm mean / 0.367 mm p95 translation and 0.094° mean / 0.136° p95 D2-symmetry rotation. This is short-term repeatability while the scene was held still; it does not establish accuracy, calibrated uncertainty, robustness across placements, or a physically measured error. Source-frame-to-host-receipt lag was 601 ms median / 721 ms p95 for the 45 later samples; clock alignment must be verified, and this is not decision or command latency.

No `/cmd_vel_safe` sample in the 20 s capture was nonzero (261/261 were zero). However, only one lowstate/IMU/odometry sample was received, and no dex3 motor-state rows arrived. Therefore the capture cannot quantify body or joint movement from feedback. Safety status was `ready=true` for 147/355 samples; other samples included `waiting for SLAM localization` and `stop_latched`, so this is not a motion-readiness test. See `static_feedback_003/capture_002/analysis_summary.json` for counts and exact definitions.

The first capture (`capture_001`) occurred while FoundationPose was `warm_idle` and produced no valid poses. It is retained as a setup/start-state record, not a tracking result. A rosbag attempt at `/lf/lowstate` was also retained under `static_feedback_002/`; rosbag2 rejected the topic because two ROS interface types were associated with that name. The successful typed subscriber capture is `capture_002/`.

## 3. URDF/config/TF and offline IK cross-check

The configuration is numerically consistent with the model constants: URDF torso-in-footprint `[-0.00396, 0, 0.84086]` plus URDF D435i mount `[0.0576235, 0.01753, 0.41987]` equals configured base-to-camera translation `[0.0536635, 0.01753, 1.26073]`; the D435i mount pitch and configured pitch are both `0.8307767239493009 rad`. This checks internal bookkeeping only, not the physical camera extrinsic.

The ref_check_003 bag TF graph contains only `odom → base_footprint → robot_center → livox_frame`; it has no D435/camera optical frame. Thus the camera-to-body transform is not validated by live TF. The current offline solver was replayed on three representative paired frames from the 127-pair capture. Both palm targets failed in all three: left position residual about 313 mm, right about 162 mm. The replay assumes zero body roll/pitch and provisional extrinsics; it has no joint feedback, validated Inspire contact frames, collision checking or approach path. Treat this as a diagnostic warning, not proof of infeasibility or a physical approach outcome. Details and input poses are in `preflight_live/ref_check_003_analysis/ik_replay_current_solver_20261021/`.

## Paper-use boundary and next low-risk step

These results support a descriptive pilot subsection on same-camera estimator agreement and short-term static tracking stability. They do not support calibrated pose uncertainty, independent accuracy, active-sensing benefit, stance-selection benefit, or bimanual approach success.

The next no-robot-motion test with the best information gain is a second manually arranged box pose (different distance and/or yaw), with the camera/tag/box all visible, followed by the same static capture. Keep it as a separate setup/trial; do not pool its frames as independent runs. Before any arm or body approach, validate the camera-to-body extrinsic and run collision-aware feasibility/path checks.
