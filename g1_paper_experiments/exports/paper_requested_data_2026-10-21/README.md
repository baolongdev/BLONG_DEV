# Paper requested data bundle — 2026-10-21

This package gathers the existing, lightweight evidence relevant to the requested Table III, Figures 1–2, Sections V-C/V-D, and Method details. It excludes multi-gigabyte ROS bags; compact 2026-10-20/21 source bags and the full capture logs remain in `g1_paper_experiments/experiment_data_g1_2026-10-20/` and `experiment_data_g1_2026-10-21/` if a reviewer needs reanalysis.

## What is here

- `01_main_trials/`: current one-row-per-trial pilot summary and the templates/planned trial matrix. These are pilot records, not B0–B4 comparative approach trials.
- `02_model_evaluation/pilot_reference_package/`: existing S006, R001 and R002 source-time pairs, status/reference timelines, analysis scripts, pilot image and setup definitions. Its README documents the matching rules and same-camera-reference limitation.
- `02_model_evaluation/S007_foundationpose_ik/`: S007 FoundationPose pose inputs paired by source timestamp, its trial notes, and a three-frame offline replay through the current `box_grip_ik.py` solver. The script and exact solver snapshot are included.
- `03_figures_runtime/`: existing pilot images and timing evidence. It does not contain a B4 action-to-approach sequence or full decision-cycle profiling.
- `04_method_contract/`: frozen pilot outcome thresholds and the current method specification, gaps and active-sensing log template.
- `05_live_preflight/`: 2026-10-21 live camera/FP preflight, three AprilTag reference-check segments, source-time/status tables, small ROS bags, setup images, and the later 20 s stationary FoundationPose repeat in `static_tracking_004/`. The restored-view comparison yielded 127 exactly source-time-matched pairs; the new 46-pose segment measures temporal stability only. Camera/body TF is unavailable.
- `02_model_evaluation/ref_check_003_live_ik_replay_2026-10-21/`: three-frame offline replay of the current bimanual solver on the 127 paired ref_check_003 frames. Both palms fail under the provisional transform; the result is diagnostic, not a physical approach outcome.
- `EVIDENCE_STATUS.csv`: item-by-item availability and the scope the data can support.
- `../../experiment_data_g1_2026-10-21/B0_B4_PREFLIGHT_2026-10-21.md`: later live B0–B4 startup check. SLAM odometry and `map → base_footprint` became available; CameraInfo was read with transient-local QoS. The production CycloneDDS environment restored continuous joint/body feedback. The camera optical TF and palm frames remain unverified. No B0–B4 trial or arm approach was executed.
- `../../tools/CAMERA_BODY_CALIBRATION.md`: read-only surveyed camera/body calibration capture and held-out fitting procedure. The initial full-pose fit failed; the corrected point-constrained fit trained on CAL02/CAL03 and checked on a new CAL05 placement gives 17.04 mm median / 17.29 mm p95 box-center residual. See `../../experiment_data_g1_2026-10-21/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md` for the new live data, corrected timestamp pairing and limitations. **No camera extrinsic was deployed or used for arm motion.**
- `05_live_preflight/NO_MOTION_DATA_REPORT_2026-10-21.md` and `../../experiment_data_g1_2026-10-21/NO_MOTION_TRIAL_SUMMARY_2026-10-21.csv`: cross-check summary and compact per-capture table; the latter stays with the source experiment folder.

## S007 FP + IK diagnostic

S007 contains 112 valid FoundationPose poses with exact source-time pairs to the AprilTag estimate. Across those correlated frames, the same-camera pose disagreement was 6.69 mm mean / 7.01 mm p95 and 1.06° mean / 1.09° p95 task-aware rotation. This is algorithm agreement against a fiducial processed from the same D435i, not independent ground truth.

The current bimanual open-mode IK solver was replayed on the first, middle and last S007 poses using the configured 90 mm open-grip clearance and the box size 355 × 235 × 145 mm. Neither hand passed in any of the three frames. Position residuals were about 149 mm (left) and 284–285 mm (right). Treat this only as a diagnostic: S007 lacks body/joint-state feedback; zero body roll/pitch and the deployed camera transform are assumed; Inspire contact frames have not been validated; no collision, path or physical approach was checked. It cannot be reported as Table III approach failure or success, nor as proof that the stance is infeasible.

## What the requested paper results still need

- **Table III:** no B0–B4 trials were executed with arm approach and physical outcomes. The current pilots have `approach_attempted=false`.
- **Figure 1(a):** no held-out uncertainty bounds and no independent reference pose set; no empirical coverage can be calculated.
- **Figure 1(b):** no policy-threshold replay with authorization labels and reference-based feasibility, and no corresponding physical outcomes.
- **Figure 2 / B4:** no executed task-aware acquisition-to-approach sequence with synchronized images, decisions, commands and outcomes.
- **Section V-C:** no acquisition action log with predicted and measured post-action feasibility. Existing recovery events were operator occlusion/removal, not active viewpoint selection.
- **Section V-D:** S006/S007/R002 include RGB-source-to-pose-bag-record lag (p95 710.50/717.31/690.20 ms). This is not decision-cycle runtime, pose age at command, or per-block timing.
- **Method implementation details:** the method specification and pilot thresholds are included. The trained pose-error model, action-outcome predictor, full candidate/action configuration, compute profile and final protocol/commit freeze are not available as a validated implementation bundle.
- **Live preflight on 2026-10-21:** FP reached tracking (`pose_valid=true`, 0.964 mask/CAD IoU, 0.992 depth coverage, 0.0 ms reported pose age). The image crops the target at the top border and does not show the tag. The live pose-to-IK replay rejected both hands at 203/238 mm position residual under the provisional mount. No robot motion command was sent.
- **Repeated static AprilTag/FP preflight on 2026-10-21:** after restoring the view, a 32.6 s read-only capture produced 127 source-time-matched frames (all exact source-time matches; 33 ms maximum allowed skew). Translation disagreement was 6.75 mm mean / 7.06 mm p95; box-symmetry rotation disagreement was 1.03° mean / 1.16° p95. AprilTag was valid for 193/193 status messages and FP for 64/64 status messages during this segment. Earlier incomplete segments remain packaged: the first had 15 pairs and intermittent detection; the next lost the target for 33.6 s. The 127 frames are correlated and use the same D435i plus an assumed, not independently surveyed tag-to-box transform. This is a one-arrangement diagnostic, not independent ground-truth accuracy or an approach trial. Bags, per-frame tables, status timelines and setup images are in `05_live_preflight/`.
- **Live timing preflight:** over five retained, correlated frames, source-to-subscriber receipt was 620.5 ms median / 647.0 ms p95; FoundationPose compute was 416.9/434.3 ms; YOLO inference 70.0/100.1 ms; tracking inference 308.6/347.6 ms; pipeline rate 2.51 Hz median. This omits the proposed method's downstream decision and command stages and needs synchronized-clock confirmation before paper use.
- **Stationary tracking repeat (2026-10-21):** 20 s, 46 valid FP poses, 39/39 sampled statuses tracking. Mean mask/CAD IoU 0.918 and depth coverage 0.989. Across 45 adjacent frame pairs, translation change was 0.193 mm mean / 0.367 mm p95 and box-D2 rotation change 0.094° mean / 0.136° p95. These are within-segment temporal changes only, not pose accuracy or calibrated uncertainty. Source-to-host receipt was 601 ms median / 721 ms p95, not command latency. Safe velocity was zero for 261/261 samples, but only one lowstate/IMU/odometry sample was received; no temporal physical-stationarity conclusion follows.
- **Current-solver replay (2026-10-21):** three representative frames from ref_check_003 failed both palms, with about 313 mm left and 162 mm right position residual. The URDF and YAML extrinsic values are internally consistent, but camera/body TF is absent; the transform remains physically unverified. No motion was sent.

No paper PDF was present in this workspace when this evidence package was assembled, so no manuscript file is included or modified.

## Suggested use

Use the existing S006/R001/R002 files for Table II and pilot failure analysis, retaining their stated limitations. Keep S007 as an additional static FP/IK engineering diagnostic. Do not pool frame-level samples as independent trials and do not use these data to claim calibrated uncertainty, active-sensing benefit, or physical bimanual success.
