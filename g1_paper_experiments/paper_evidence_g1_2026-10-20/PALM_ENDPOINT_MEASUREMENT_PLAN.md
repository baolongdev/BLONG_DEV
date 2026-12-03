# Proposed physical measurement of both palm endpoints

Status: **protocol proposal, not acquired data or a proven measurement setup**.
The box AprilTag measures only box pose. The current pilot has no independent
measurement of either palm and no physical two-arm approach result.

## Recommended main-experiment geometry

1. Define and freeze left/right palm frames and paired target poses in the box
   frame (`box_T_left_palm_target`, `box_T_right_palm_target`). A robot model
   wrist frame alone is not a measured palm endpoint. Verify the hand geometry,
   open-hand posture and target clearances before motion.
2. Rigidly mount small, unique fiducial marker clusters on the backs/wrists of
   the two hands, outside swept grasp/contact regions. Measure each fixed
   `marker_T_palm` transform using a jig or calibrated fixture and test
   repeatability after remounting. Flexible finger-mounted markers are not a
   stable palm frame. Record exact marker IDs and mount photographs.
3. Observe the box and both hand clusters with an external, fixed, calibrated
   stereo/depth or at least two calibrated RGB views with overlapping coverage.
   Measure a box reference independent of the robot's onboard D435i. Arrange
   views so the box and both hands remain visible through the final approach;
   add a second known box marker if the front tag is occluded. Calibrate all
   box-marker transforms and cross-camera transforms. Time-synchronize the
   cameras and robot logs; retain capture and publication timestamps.
4. At every valid synchronized sample, compute for hand `h`:

   `box_T_palm_h = inverse(world_T_box) * world_T_marker_h * marker_T_palm_h`.

   Compare this measured pose with the **frozen** box-frame target. Save
   translation norm, task-aware rotation error, visibility, reprojection error,
   measurement age and calibration version separately for left and right.
   Reject samples with missing/ambiguous markers rather than interpolating
   through occlusion; retain the trial with a measurement-unavailable flag.
5. Before main-v1, verify measurement repeatability/accuracy on known rigid
   offsets and varied viewpoints. The measurement uncertainty must be
   materially smaller than the locked 30 mm / 10° success threshold; set and
   document acceptance limits from that validation, then freeze them. Have an
   independent observer or instrument record collision, safety stop and human
   intervention.

The frozen pilot success rule is simultaneous left **and** right palm within
30 mm and 10° of their respective targets for at least 1.0 s, without
collision, safety stop or operator intervention. Use the full set of assigned
trials as the primary denominator; also report conditional success among
authorized attempts. A rejected or timed-out trial is not silently removed.

## If only the existing onboard D435i is available

First do a stationary, no-arm-motion visibility check with temporary markers
on the hands and the box; use it only to assess whether the view contains all
three rigid bodies. A single frontal camera may lose sight of the hand backs
or box tag during approach. If it does, add an external view or a validated
physical gauge before reporting numerical 3D endpoint errors. Camera-image
overlays, URDF forward kinematics and joint encoders are useful diagnostics,
but alone they do not independently verify where the physical palms reached.
Until the measurement system is validated, report only observed binary
contact/approach outcomes, not sub-30-mm/10° endpoint claims.

## Minimum per-trial output

One trial row: `trial_id`, `session_id`, `method`, `layout_id`, `code_commit`,
`config_hash`, `ready`, `approach_attempted`, `left_success`, `right_success`,
`both_success`, `rejected_or_timeout_reason`, `collision`, `safety_stop`,
`operator_intervention`, `measurement_available`, `total_time_s`,
`body_motion_m`, `extra_views`, `log_path`, `video_path`.

One time-series row per hand/sample: `trial_id`, `capture_timestamp_ns`,
`hand`, `box_pose_source`, `hand_marker_id`, `box_marker_id`, `box_T_palm`,
`box_T_palm_target`, `translation_error_mm`, `rotation_error_task_deg`,
`marker_reprojection_error_px`, `visibility`, `valid`, `invalid_reason`.
Also retain actual joint commands/states and robot/body pose for diagnosis.

No approach should be commanded solely from this document. First verify the
guard, joint/velocity limits, collision model, controller behavior and an
operator-tested emergency stop.
