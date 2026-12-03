# Results and claim gate tracker

| Results subsection | Minimum artifact | Primary statistics | Claim gate now |
|---|---|---|---|
| Reliability Calibration | matched `pose_health_samples.csv` with independent reference and frozen calibration/evaluation split | translation/rotation/palm error; 90% coverage error; sharpness; risk-coverage | **Blocked**: no independent reference and no calibrated uncertainty model |
| Stance Selection | core 60-trial summary plus physical arm approach logs | paired approach success; false-ready; rejection/timeout; distance; time | **Blocked**: physical two-arm approach and nominal/robust stance selectors are not integrated |
| Active-Sensing Ablation | core robust/full trials plus 15 geometry-active matched trials | extra views; predicted/realized uncertainty and feasibility gain; budget-matched success/time | **Blocked**: both active view policies and decision logger are missing |
| Real-Robot Validation | end-to-end bags/videos with phase events and fixed success thresholds | full success; success given ready; loss/reacquisition; phase latency; pose age | **Blocked**: unified trial logger and grasp/lift outcome detection are missing |

## Claims allowed before these experiments

The current implementation and static evidence support describing:

- the system architecture and frame/data contracts;
- FoundationPose health diagnostics and fail-closed tracking states;
- geometric alignment, velocity mux/guard and robot-interface mechanisms;
- the proposed uncertainty-aware stance/readiness and active-sensing algorithms.

They do not yet support claiming calibrated uncertainty, improved bimanual approach success, a distinct active-sensing benefit or end-to-end grasp/lift reliability.

## RealSense-only pilot evidence (2026-09-25)

- `pilot_static_001`: full-view pipeline check, 69 paired poses; mean centre
  difference 8.84 mm and mean symmetry-aware rotation difference 0.63 deg.
- `pilot_static_002`: retained as a partial/image-boundary failure case; only 11
  FoundationPose poses, mean centre difference 88.43 mm and mean rotation
  difference 87.51 deg, followed by reacquisition.
- `pilot_static_003`: restored front/top view, 70 paired poses; all recorded
  status samples remained tracking, with mean centre difference 8.98 mm and
  mean rotation difference 1.66 deg.
- `pilot_static_004`: reference-measured 26.49 deg oblique view, 71 paired
  poses; stable tracking with mean centre difference 8.22 mm and mean rotation
  difference 0.94 deg despite lower mean IoU (0.523).
- `pilot_static_005`: right-side partial occlusion, 71 paired poses; YOLO missed
  in 27/38 status samples while the tracker stayed pose-valid, with mean centre
  difference 11.03 mm and mean rotation difference 1.03 deg.
- `pilot_recovery_001`: strong occlusion caused 29.28 s integrated invalid time.
  The system reported stable pose-valid recovery 4.25 s after the removal
  marker, but the recovered pose still differed by 81.16 mm and 88.28 deg on
  average. This is a false-recovery case that must be rejected by readiness.
- These use a same-camera AprilTag reference. They validate logging and expose a
  failure mode, but do not clear the independent-reference claim gate.

## Incremental writing order

1. Write Related Work and Problem Formulation now.
2. Write Method against `METHOD_SPEC.md`, clearly separating implemented modules from proposed modules until code lands.
3. Fill Reliability Calibration as soon as the reference-pose dataset and held-out evaluation exist.
4. Fill Stance Selection after core physical approaches.
5. Fill Active-Sensing Ablation after the extra geometry-active arm.
6. Fill Real-Robot Validation continuously from complete end-to-end trials; do not wait for all other sections.
