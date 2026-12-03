# Trial record — stationary tracking/feedback 003

- Date: 2026-10-21
- Object: box with 130 mm AprilTag; same static setup as the ref_check_003 capture.
- Robot action: no body or arm command was published. FoundationPose perception was started for the tracking capture and stopped afterward; it returned to warm_idle.
- Primary segment: `capture_002/`, 20.007 s. 46 valid FoundationPose poses; 39/39 status messages tracking and pose-valid.
- Secondary segment: `capture_001/`, 15.004 s while FoundationPose was warm-idle; 0/30 status samples pose-valid. Retained as a failed start-state attempt, not a tracking result.
- Summary table: `../NO_MOTION_TRIAL_SUMMARY_2026-10-21.csv`.
- Analysis definition: `analyze_static_feedback.py`; typed read-only collector: `capture_static_feedback.py`.

The primary segment showed 0.193 mm mean / 0.367 mm p95 translation change and 0.094° mean / 0.136° p95 D2-symmetry rotation change between adjacent poses. These are temporal deltas only. All 261 observed `/cmd_vel_safe` samples were zero. Only one lowstate/secondary-IMU/odometry sample arrived, with no dex3 motor samples, so feedback does not establish physical stationarity over the full segment.

Pair this with the separate same-camera FP/AprilTag disagreement from `../preflight_live/ref_check_003_analysis/`; do not merge frame samples as independent trials. Neither segment validates camera-to-body extrinsics or physical bimanual reach.
