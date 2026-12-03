# G1 report evidence — measurements from 2026-10-21

This package contains the usable **measured** outputs from 21 October 2026, their per-sample records, and the analysis/acquisition code needed to audit them. It is a pilot and measurement-validation package, **not** a B0–B4 physical-results package. See `REPORT_USE_INDEX.csv` for the intended use of each result and `source/` for original records.

## Results that can be reported, with qualifications

| Topic | Measured result | Permissible interpretation |
| --- | --- | --- |
| FoundationPose–AprilTag agreement, `ref_check_003` | 127 source-time matched pairs; translation disagreement 6.75 mm mean / 7.06 mm p95; D2-symmetry rotation disagreement 1.03° mean / 1.16° p95 | Same-D435i, one-placement **pseudo-reference agreement**; neither independent pose accuracy nor calibrated uncertainty. Frames are correlated. |
| Stationary tracking, `static_feedback_003/capture_002` | 20.0 s, 46 valid poses, 39/39 tracking statuses; 45 adjacent-pose changes: 0.193 mm mean / 0.367 mm p95 translation, 0.094° mean / 0.136° p95 D2 rotation | Short-term repeatability for one stationary scene, not object-pose accuracy or robustness. |
| Perception-worker runtime | 31 correlated samples; cycle compute 431.04 ms median / 590.51 ms p95; YOLO inference 73.00 / 122.83 ms; tracking inference 300.37 / 455.67 ms | Worker-only timing; **not** full decision-cycle or command latency. |
| Camera/body spatial holdout | Train on surveyed CAL02/CAL03 placements, evaluate a new CAL05 placement: box-center translation residual 17.04 mm median / 17.29 mm p95; corrected-timestamp repeat 15.33 / 17.29 mm | Preliminary point-constrained camera translation consistency, subject to operator survey ±10 mm and unverified frame origin/yaw. Extrinsic is `candidate_unvalidated`, not deployed. 150 frames represent **one** holdout placement. |
| CAL05 pose–odometry matching | Corrected repeat: 88 pairs, 5.07 ms median / 9.18 ms p95 source-time skew | Timestamp-pairing diagnostic only; not sensor-to-decision latency. |
| CAL05 tag quality | 76/76 valid tag status messages; median reprojection error 0.694 px | One observation condition, not independent reference-pose accuracy. |
| Feedback observability | 10 s CycloneDDS probe: 70 lowstate/IMU rows, 86 odometry rows, 78/78 zero safe-velocity commands | Confirms some read-only telemetry paths; no approach was run and no hand feedback was established. |

The exact definitions, counts, limitations, and individual samples are in the source CSV/JSON and review notes. The earlier full-SE(3) calibration attempts are retained under `source/calibration/diagnostic_*` for audit; **do not quote them as validated calibration**. The offline IK replay is retained as diagnostic only: three sampled frames failed current solver targets and do not establish physical infeasibility.

## Package layout

- `source/preflight_live/ref_check_003_analysis/`: paired poses, status timelines, summary; `ref_check_003_bag/` is the small original source bag for verification.
- `source/static_feedback_003/capture_002/`: typed telemetry and repeatability analysis.
- `source/live_runtime_check_2026-10-21/`: timing and system-load samples/summaries.
- `source/calibration/`: surveyed observations, CAL05 spatial holdout and timing repeat, tag-quality checks, candidate fits and audit history.
- `source/b0_b4_feedback_probe_002_cyclone/`: read-only joint/body feedback probe.
- `source/`: original no-motion and preflight reports plus the per-capture summary.
- `scripts/`: analysis, calibration, reference, and acquisition scripts/config; these are snapshots of code used for today's measurements, not a frozen `main-v1` release.

## Not measured today

There are **zero physical B0–B4 approach trials**. This ZIP provides no Table III completion or failure rates, no two-palm target error, no active-sensing ablation, no held-out uncertainty coverage, no authorization–physical-failure trade-off, and no B4 navigation-to-grasp sequence. Do not fill those paper fields with replay or idealized numbers. `OUTCOME_LOCK.yaml` remains a pilot contract, not a measured result.
