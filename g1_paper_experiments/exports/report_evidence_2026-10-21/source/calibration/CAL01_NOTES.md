# CAL01 — first camera/body survey placement

This is calibration input, **not** a B0–B4 approach trial or an accepted extrinsic.

| Field | Recorded value |
| --- | --- |
| Box-center location relative to projected G1 pelvis center | X = 0.62 m forward, Y = +0.05 m left, Z = 0.85 m above floor |
| Physical measurement uncertainty | Operator estimate: ±10 mm for X/Y/Z |
| Box yaw | Face visually aimed toward G1; nominal box yaw −90°; **not independently angle-surveyed** |
| Robot posture | Standing, motors on; head/body intended fixed (`FIXED_HEAD_BODY_01`) |
| Capture | 149 reference-pose/odometry pairs across 9.874 s; 4 distinct camera-pose values |
| Pose-to-odometry source-time skew | 23.23 ms median; 33.64 ms empirical p95 |
| Pose-source-to-recorder receipt | 28.42 ms median; this is **not** sensor-to-decision or command latency |
| Robot commands | None |

The 149 frames share one physical box placement and are highly correlated. The survey origin (projected pelvis center versus exact `base_footprint`) and box yaw need checking. Do not treat the individual frames as 149 independent extrinsic validation samples, and do not copy a single-placement fit into the deployed TF. At least two additional measured placements are required, one held out from fitting.
