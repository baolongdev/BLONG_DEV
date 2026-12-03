# G1 pilot static trial 006 — 2026-10-20

Status: completed read-only perception/latency trial. The G1 body and hands
were not commanded to move. This is one independently placed scene, not
121 independent trials.

## Setup and recording

- Object: tagged Heineken box, 355 × 235 × 145 mm; AprilTag `tag36h11` ID 0,
  130 mm outer black-square edge, centred on its 355 × 145 mm face by the
  previously confirmed placement contract. A separate larger carton served
  as a support under the target object.
- Onboard D435i, aligned 640×480 stream; same-camera AprilTag reference.
- The `rgb_before.png` snapshot includes the operator handling the target and
  is **not** a valid trial frame. `rgb_ready.png` shows the target fully in
  view; an operator remains in the background but does not occlude or touch
  the target. The five-second reference precheck had 76/76 valid samples with
  per-axis translation standard deviations 0.162, 0.063 and 0.390 mm.
- Bag path: `rosbag/`; 98.79 s, 238,417 messages, about 1.2 GiB. The bag
  includes RGB, aligned depth, CameraInfo, FoundationPose pose/status,
  AprilTag reference/status, TF, odometry, lowstate/IMU, safe velocity and
  mux/safety status. The perception session ran only during part of this bag.
- Deployed workspace commit:
  `876d73cb424b8cc2d1cb891df3bd72de142f4830` (clean at preflight).
- Frozen pilot contract: `experiment_contract_g1_2026-09-25/OUTCOME_LOCK.yaml`.

## Source-time-matched pilot result

Use `source_time_analysis/source_time_pairs.csv` and
`source_time_analysis/source_time_summary.json`. FoundationPose
`diagnostic.rgb_source_frame_id` matched AprilTag `source_timestamp_ns`
**exactly** for all 121 valid pose messages; no pair was rejected by the
frozen 33 ms source-skew rule. The same-camera disagreement was:

| Metric | Mean | p95 |
|---|---:|---:|
| Box-centre translation | 8.01 mm | 9.10 mm |
| Task-aware/identity-only rotation | 1.34° | 1.55° |

The AprilTag reference was valid/`OK` in all 586 recorded reference status
messages. Mean YOLO/CAD IoU of paired poses was 0.680. This demonstrates
pilot agreement in this one scene, not absolute pose accuracy or calibrated
uncertainty.

## Latency and motion audit

- RGB source timestamp → FoundationPose pose bag-record time: mean 608.58 ms,
  median 596.96 ms, p95 710.50 ms; one registration-transition outlier
  reached 2,417.95 ms. These are receive-side measurements, not decision time.
- RGB source timestamp → AprilTag reference bag-record time: mean 125.02 ms.
- The pilot contract allows maximum 200 ms pose age **at command**. This
  perception output does not satisfy that threshold if command follows pose
  receipt without a different timing mechanism; the controller path still
  requires direct measurement and enforcement before physical approach.
- `motion_safety_summary.json`: all 1,975 recorded `/cmd_vel_safe` samples
  were zero; maximum `/odom` displacement from its first reading was 0.81 mm
  (odometry is not independent physical ground truth).
- FoundationPose returned to `warm_idle`, `pose_valid=false` after stop.

## Scope for the paper

Report this only as an additional static pilot and latency diagnostic.
The reference shares the camera with FoundationPose, there was no independent
pose instrument, and no body adjustment, active sensing, approach, grasp or
lift was performed. Do not pool its 121 correlated frames as independent
replicates or add it post hoc to a frozen main-evaluation set.
