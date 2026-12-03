# Current implementation coverage and gaps

## Already available in the deployed stack

- FoundationPose pose/status with timestamps and tracking state.
- Mask/CAD IoU, projected depth coverage, visible fraction, pose age and motion-consistency diagnostics in `foundationpose_dds.py`.
- Recovery/readiness must reject a reacquired pose until task-space consistency
  is re-established: `pilot_recovery_001` reported stable tracking while still
  differing from the fiducial by about 81 mm and 88 deg.
- The FoundationPose stop path can leave the worker processing in
  `session_state=starting`; the 2026-09-25 recovery pilot required a worker
  restart to return to a clean `warm_idle` state.
- RGB, aligned depth and calibrated `CameraInfo` from D435i.
- Body odometry, TF, IMU, Unitree low-level state, velocity mux/guard and safety health.
- Geometric box alignment and a provisional grasp-region controller.
- Arm joint and Inspire-hand command/feedback examples.

## Blocking Reliability Calibration

- No independent reference-pose stream is integrated.
- Camera-to-body extrinsic is provisional and the camera optical frame is absent from live TF.
- Health signals are thresholds/diagnostics, not calibrated uncertainty bounds.
- No frozen object-symmetry policy or automatic palm-target error logger exists.

Without these additions, the defensible claim is tracking-health gating, not calibrated pose uncertainty.

## Blocking Stance Selection

- Current grasp region is geometric and explicitly provisional.
- No complete nominal bimanual IK + collision candidate scorer is integrated into stance selection.
- No uncertainty-sampled robust feasibility scorer exists.
- Physical two-arm approach is not part of the current grasp-alignment action and must be logged independently.
- The supplied URDF does not model articulated Inspire fingers.

## Blocking Active Sensing

- No view-candidate generator or expected task-impact scoring is currently deployed.
- No geometry-only view-selection baseline exists.
- Predicted versus realized benefit is not logged.

## Blocking Real-Robot Validation

- No unified trial logger currently propagates `trial_id` across pose, decision, navigation, arm and video evidence.
- Grasp/lift outcome detection is not implemented.
- Existing logs do not contain a controlled loss/reacquisition sequence with independent reference.

## Minimum implementation order

1. Trial ID/event logger and independent reference pose.
2. Validated camera/body calibration and synchronized palm-target error computation.
3. Physical approach executor with measurable outcome and safe cancellation.
4. Nominal and robust stance selection.
5. Geometry-driven and task-impact-driven active sensing under matched budgets.
6. Pilot, parameter freeze, then disjoint main evaluation.
