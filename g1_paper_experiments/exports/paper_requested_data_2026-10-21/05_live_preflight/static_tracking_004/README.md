# Static tracking repeat — 2026-10-21

`capture_002/` is the 20 s stationary FoundationPose tracking segment. `capture_001/` is retained as the immediately preceding warm-idle attempt (zero valid FP poses), so do not pool it with the tracking segment. Both captures were read-only with respect to robot movement; the local FoundationPose service was started for `capture_002` and stopped afterward.

Included CSVs store the receive-time samples. `pose_temporal_deltas.csv` compares successive valid FoundationPose camera-frame poses using translation norm and the cuboid D2 symmetry group. `analysis_summary.json` reports medians, p95s, counts, health fields, command samples and limitations. The reusable subscriber and analyzer are included one level above.

Main `capture_002` results: 46 valid poses; 39/39 sampled statuses tracking; 0.193 mm mean / 0.367 mm p95 adjacent translation change; 0.094° mean / 0.136° p95 D2 rotation change; 601/721 ms median/p95 source-to-host receive lag. These measure within-segment stability, not pose accuracy or command latency. Only one lowstate/IMU/odometry message was received, so the package does not claim a measured body-motion trace.

For the previous 127-frame same-camera FoundationPose/AprilTag pseudo-reference comparison and three-frame offline IK replay, see `../ref_check_003_analysis/` and `../../02_model_evaluation/ref_check_003_live_ik_replay_2026-10-21/`. Overall cross-check: `../NO_MOTION_DATA_REPORT_2026-10-21.md`.
