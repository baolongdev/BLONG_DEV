# G1 paper evidence package — compiled 2026-10-20

This package consolidates the RealSense-only experiments recorded on
2026-09-25. It separates usable pilot evidence from claims that still require
new experiments.

## Bottom line

The current dataset is useful for:

1. documenting the experimental setup and reproducible logging pipeline;
2. reporting a **pilot perception validation** under clear, oblique and partial
   occlusion conditions;
3. presenting a concrete **false-reacquisition failure case** that motivates a
   post-reacquisition readiness guard; and
4. designing the main experiment and its ablations.

It is not yet sufficient for the main paper claims about calibrated
uncertainty, improved stance selection, active sensing, bimanual approach
success or end-to-end grasp/lift reliability.

## Experimental setup already evidenced

- Robot: Unitree G1; no robot motion or arm command was issued in these pilots.
- Camera: onboard RealSense D435i.
- Object: box measuring 355 x 235 x 145 mm.
- Reference marker: AprilTag `tag36h11`, ID 0, 130 mm outer black-square edge.
- Marker placement: user-confirmed centred and edge-aligned on the 355 x 145 mm
  face.
- Reference frame: AprilTag-derived box centre in
  `camera_color_optical_frame`.
- Estimator: FoundationPose `camera_T_object` using the exact centred cuboid CAD.
- Evidence: RGB, aligned depth, CameraInfo, FoundationPose pose/status, tag pose,
  TF, odometry, body state, velocity commands and mux state in ROS bags.
- Integrity: all completed-trial SHA-256 manifests were verified on 2026-10-20.

The AprilTag and FoundationPose estimates use the same camera. The marker is an
algorithmically independent reference, not independent-sensor ground truth.

## Pilot static results

| Trial | Condition | Paired frames | Translation mean / p95 | Rotation mean / p95 | Mean IoU | Mean visibility | Outcome |
|---|---|---:|---:|---:|---:|---:|---|
| `pilot_static_001` | clear view | 66 | 9.08 / 10.06 mm | 0.58 / 0.88 deg | 0.874 | 1.000 | stable |
| `pilot_static_002` | image-boundary failure | 11 | 88.43 / 90.07 mm | 87.51 / 87.81 deg | 0.438 | 0.637 | reacquiring; failure case |
| `pilot_static_003` | restored front/top view | 68 | 8.94 / 9.88 mm | 1.67 / 1.95 deg | 0.850 | 0.945 | stable |
| `pilot_static_004` | 26.49 deg oblique view | 70 | 8.23 / 8.39 mm | 0.94 / 1.12 deg | 0.523 | 0.933 | stable |
| `pilot_static_005` | right-side partial occlusion | 70 | 11.02 / 11.35 mm | 1.03 / 1.30 deg | 0.572 | 0.918 | stable; YOLO missed 27/38 status samples |

These are frame-level descriptive values from five individual trials. The
frames are temporally correlated and must not be treated as 285 independent
experimental replicates. Trial 002 must not be pooled with the clear-view
trials as a nominal accuracy sample.

The stable clear/oblique/partial-occlusion trials span mean disagreements of
8.23--11.02 mm and 0.58--1.67 deg. This range can be reported only as pilot
behavior under the recorded conditions, not as a population performance claim.

## Recovery failure evidence

The phase-marked recovery trial ran for 68.91 s:

| Phase | Paired frames | Pose-valid status | Translation mean / p95 | Rotation mean / p95 |
|---|---:|---:|---:|---:|
| Baseline | 104 | 62 true, 1 false | 9.35 / 9.83 mm | 0.97 / 1.12 deg |
| Strong occlusion | 2 | 1 true, 50 false | 89.20 / 104.49 mm | 90.49 / 169.45 deg |
| After occluder removal | 27 | 15 true, 7 false | 81.22 / 82.90 mm | 179.44 / 179.64 deg |

Pose rows are assigned to phases by RGB **source** time; status counts are
assigned by publication time, so they are not one-to-one row labels. The
rotation column is the task-aware, identity-only error because the printed
face/grasp semantics distinguish box orientations. The geometric D2-symmetric
mean rotation disagreement after removal is 88.40 deg. A pose published after
occluder removal originated from an image captured before the phase marker;
source-time classification correctly excludes it from the recovery phase.

- Integrated invalid time: 29.28 s.
- Reported stable `pose_valid=true` latency after the removal marker: 4.25 s.
- The 27 source-time-matched pose messages after removal all carried
  `diagnostic.pose_valid=true`, yet differed by 81.22 mm and 179.44 deg
  task-aware rotation on average. The slower status stream does not label
  every individual pose publication. At 26 of those pose bag-record times the
  latest preceding status also reported `pose_valid=true`; their mean errors
  were 81.18 mm and 179.44 deg. Status age reached 0.515 s, so this is an
  as-of-record diagnostic, not a synchronized per-pose status or 26
  independent authorization decisions.
- A clean worker restart and registration from a clear view restored agreement:
  35 paired samples, 7.80 mm and 0.96 deg mean disagreement.

This supports one narrow but important statement: **in the observed trial,
lifecycle recovery was not equivalent to physical pose recovery**. It does not
estimate the frequency of that failure mode because only one recovery trial was
performed.

## What can go into the paper now

### System / experimental setup

The camera, object dimensions, CAD origin, tag transform, topics, timestamp
fields, success thresholds and raw-data contract can be reported now. Point to
the SHA-verified ROS bags as supplementary evidence.

### Pilot perception validation

Use the static table as a pilot or engineering-validation table. Good uses are:

- confirming that the estimator and marker reference are expressed in the same
  camera frame;
- demonstrating that the logging pipeline captures pose, health and reference
  values together;
- showing behavior across one clear, one oblique and one partial-occlusion
  example; and
- motivating a multi-signal health model, since IoU alone was not monotonic
  with pose error (trial 004 had IoU 0.523 but only 8.23 mm mean disagreement).

### Failure analysis / design motivation

Use the recovery timeline as a qualitative or case-study result. It motivates:

- quarantining every reacquired pose;
- keeping readiness false until multi-frame task/world consistency passes;
- rejecting large pose jumps after accounting for body/camera motion and object
  symmetry; and
- separating lifecycle state from physical pose confidence.

### Safe paper wording in English

> In a RealSense-only pilot, a same-camera AprilTag reference enabled paired
> logging of FoundationPose outputs and health signals. Across four stable
> clear, oblique, or partially occluded trials, mean pose disagreement ranged
> from 8.23 to 11.02 mm and from 0.58 to 1.67 degrees. These values are
> descriptive and do not constitute independent-sensor ground-truth accuracy.

> A phase-marked occlusion trial exposed a false-reacquisition case: the system
> returned to `pose_valid` 4.25 s after occluder removal, while source-time-
> matched recovered pose messages still differed from the fiducial reference
> by 81.22 mm and 179.44 degrees (task-aware rotation) on average. This
> observation motivates a post-reacquisition consistency gate;
> repeated trials are required to estimate failure frequency.

## What must not be claimed yet

- Do not call the AprilTag measurement independent ground truth.
- Do not claim calibrated pose uncertainty or 90% coverage.
- Do not use frame count as sample size; the independent unit is a trial/layout.
- Do not claim stance selection improves bimanual reachability or approach
  success; no arm approach was run.
- Do not claim a distinct active-sensing benefit; no active-view policy was run.
- Do not claim readiness predicts physical outcome; readiness-to-approach was
  not tested.
- Do not claim grasp/lift success; neither grasp nor lift was executed.
- Do not estimate false-recovery frequency from one recovery trial.

## Protocol deviations that matter

1. The locked pilot contract specifies a maximum pose-reference skew of 33 ms.
   The original trial summaries used nearest rosbag receive timestamps with a
   150 ms acceptance threshold and are retained as historical exports. The
   source-time reanalysis in this package supersedes them: all included pairs
   match the same RGB timestamp exactly; eight static and five recovery pose
   messages have no reference within 33 ms and were excluded.
2. FoundationPose does carry the RGB source timestamp, but nested under
   `diagnostic.rgb_source_frame_id`; future logging should expose it as a
   first-class field alongside publish time. Source-to-bag-receipt lag was
   usually about 0.5--0.8 s and reached 9.0 s in the recovery bag. This is
   above the pilot contract's 200 ms maximum pose age at command, so controller
   age/latency must be profiled and enforced before approach trials.
3. Occlusion fraction was operator-targeted, not metrically measured.
4. The recovery phase was chat-directed and DDS-marked, not hardware-triggered.
5. The recovery experiment has one trial only.

## Evidence status by planned Results section

| Planned subsection | Current status | What is available | What is still required |
|---|---|---|---|
| Reliability Calibration | pilot only | source-time-matched pose/health frames and clear failure examples | independent reference or explicitly limited reference; calibration/evaluation split; repeated layouts |
| Stance Selection | no result | system/config scaffolding only | four-method paired trials plus physical two-arm approach outcomes |
| Active-Sensing Ablation | no result | failure cases motivating re-observation | no-active, geometric-active and task-aware-active policies under matched budgets |
| Real-Robot Validation | partial failure analysis | tracking loss/reacquisition timeline; latency pilot | navigation/alignment/readiness/approach chain, phase timing, physical outcomes, grasp/lift if implemented |

## Recommended next experiment order

1. Implement the reacquisition/readiness guard and repair lifecycle stop.
2. Promote the existing RGB source timestamp to a first-class pose field, and
   log publish time and age at readiness/command.
3. Repeat the recovery protocol at least five times during development; keep
   these separate from the final evaluation set.
4. Freeze `main-v1`, then collect independent trials across distance, positive
   and negative view angles, measured occlusion and post-body-adjustment views.
5. Fit the uncertainty model only on a calibration split and evaluate coverage
   on a disjoint held-out split.
6. Only after the guard passes, run paired stance-selection trials with actual
   two-arm approaches.
7. Run active-sensing ablations with matched time/view/motion budgets.

## Package contents

- `PILOT_STATIC_RESULTS.csv`: exact static-trial values used by the tables.
- `CLAIM_EVIDENCE_MATRIX.csv`: claim gate and missing evidence for each paper
  contribution.
- `ARTIFACT_INDEX.md`: paths to source bags, summaries and checksums.
- `figures/static_trial_summary.png`: trial-level pilot summary.
- `figures/error_vs_iou.png`: frame-level health/error diagnostic.
- `figures/recovery_timeline.png`: phase-marked recovery failure timeline.
- `make_pilot_figures.py`: reproducible figure generator.
- `analyze_source_time.py` and `source_time_reanalysis/`: authoritative pilot
  reanalysis with exact source-frame pairs and status timelines.

