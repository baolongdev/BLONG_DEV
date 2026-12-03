# Camera/body calibration review — 2026-10-21

Status of the initial CAL01–CAL03 full-pose fit: **measurement-validation failed; do not deploy that extrinsic or authorize arm motion from it**. A later corrected center-based fit was checked on a new CAL05 arrangement; see `CAL05_SPATIAL_HOLDOUT_REVIEW.md`. Neither result is a B0–B4 physical approach trial.

| Setup | Box center X/Y/Z in robot-forward/left/up frame | Source-time pose/odom pairs | Notes |
| --- | --- | ---: | --- |
| CAL01 | 0.620 / +0.050 / 0.850 m | 149 | Operator estimated ±10 mm; yaw visually aligned, not angle-surveyed |
| CAL02 | 0.750 / +0.020 / 0.825 m | 150 | Z remeasured from initial 0.820 m; see `CAL02_survey_v2.audit.json` |
| CAL03 | 0.800 / +0.020 / 0.830 m | 152 | Box moved 50 mm farther from CAL02; XYZ remeasured directly; see `CAL03_survey_v2.audit.json` |

The physical box and tag were reported fixed to each other, and the G1/camera did not move between setups. The valid-pair counts are frame counts, **not independent placement counts**; there were only 4, 5 and 3 distinct camera-pose values in the three stationary 10 s captures.

Direct checks:

- CAL01-based projection of the CAL02 tag pose gives box center about (0.676, +0.059, 0.848) m. The remeasured CAL02 center is (0.750, +0.020, 0.825) m: about **86.8 mm** disagreement, far above the operator's ±10 mm tape estimate.
- For the deliberate CAL02→CAL03 50 mm forward step, the tag pose implies displacement **(+59.4, −7.5, +6.1) mm** in the CAL01-estimated robot axes. The discrepancy is **13.5 mm** against a perfectly horizontal 50 mm step, or **12.1 mm** against the independently remeasured center change (+50, 0, +5) mm. Box yaw inferred from tag pose also changed 2.92° despite the intended no-rotation move.
- The current diagnostic fit collapses correlated frames within each physical placement and weights CAL01/CAL02 equally. Those two setup-level camera-mount candidates themselves differ by **133.21 mm and 5.19°**. With CAL03 held out, the fit gives **31.56 mm median / p95 translation residual** across correlated CAL03 frames. `diagnostic_fit_invalid_v3_setup_weighted/candidate_extrinsic.json` labels the output `candidate_unvalidated`; the folder name additionally marks it invalid for deployment. Its rotation residual is not a ground-truth orientation error because box yaw was only visually aligned, not surveyed. The older `diagnostic_fit_invalid_001`/`diagnostic_fit_invalid_v2` folders are retained for audit but used frame-weighted fitting and must not be cited as the final diagnostic.

The v2 CSVs change **only physical-survey metadata**; original sensor pose, odometry and timestamps are preserved in the unedited source CSVs, with audit JSONs. `CAL02.csv` was a failed first capture (zero accepted pairs) due to odometry-arrival ordering; `CAL02_retry.csv` is the sensor source for CAL02. No robot velocity, arm or hand command was sent.

Before accepting a camera/body transform, establish one unambiguous floor origin corresponding to `base_footprint`, independently measure at least three box centers and yaw angles from that origin, and repeat a setup-level holdout. A photo of the tape and floor marks would be measurement evidence, not a decorative figure. Confirm palm frames and collision-aware arm approach separately. More repeated static frames from the present arrangement will not resolve the 86.8 mm survey inconsistency.
