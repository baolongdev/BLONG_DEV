# G1 pilot static trial 007 — 2026-10-20

**Scope:** read-only pose/latency pilot, target close to the image's upper boundary. The preflight RGB-D dashboard `preflight_rgbd_view.jpg` shows the AprilTag and most of the Heineken box; the upper box edge is slightly cropped. This condition was declared before recording and is not a clear/full-box main-evaluation trial. The robot and target were kept stationary by operator instruction. No body, arm or hand command was sent.

## Setup and integrity

- Onboard RealSense D435i, AprilTag `tag36h11` ID 0, measured tag edge 130 mm, target box 355 × 235 × 145 mm on a larger support carton. AprilTag and FoundationPose used the same RGB-D camera.
- Preflight: 76/76 reference status samples were `valid=true/OK`; minimum detected tag edge 103.08 px, maximum reprojection error 0.688 px. The reported reference translation std was 0 mm in this short check, likely reflecting pixel-level quantization or repeated corner estimates; it does not demonstrate zero physical measurement uncertainty.
- Deployed ROS workspace commit `876d73cb424b8cc2d1cb891df3bd72de142f4830`, tracked worktree clean when checked. Pilot contract and reference config unchanged from S006/R002.
- Raw bag: `rosbag/`, 76.22 s, 21,317 messages, about 667 MB. It includes aligned RGB/depth and CameraInfo, FoundationPose pose/status, AprilTag reference status, TF, odometry, safe velocity and mux/safety status.

## Source-time matched result

Use `source_time_analysis/source_time_pairs.csv` and `source_time_summary.json`. The FoundationPose RGB source timestamp matched the AprilTag reference source timestamp **exactly** for all 112 valid pose messages. No pose was rejected by the frozen 33 ms source-skew rule. Across these temporally correlated frames:

| Metric | Mean | p95 |
| --- | ---: | ---: |
| Box-centre translation disagreement | 6.69 mm | 7.01 mm |
| Task-aware/identity-only rotation disagreement | 1.06° | 1.09° |

The mean YOLO/CAD IoU of paired poses was 0.762. All 450 recorded AprilTag status messages were `OK`. These are same-camera algorithm disagreements in one scene, not independent ground-truth errors or 112 separate trials.

## Timing and motion audit

- RGB source timestamp to FoundationPose pose **bag-record** time: mean 596.24 ms, p95 717.31 ms, maximum 2467.00 ms (registration transition). This is not sensor-to-decision latency or pose age at a command; no arm/body command was issued.
- RGB source timestamp to AprilTag reference bag-record time: mean 114.08 ms.
- `motion_safety_summary.json`: 0/1,525 `/cmd_vel_safe` samples were nonzero. Maximum `/odom` displacement from the first sample was 0.71 mm; odometry is not an independent physical motion instrument.
- FoundationPose returned to `warm_idle`, `pose_valid=false` after stopping. Idle heartbeat health fields may remain stale and must not be treated as a live pose.

## Paper use

This is an additional near-image-boundary pilot. It can be reported descriptively alongside S006 as a separate placement. It does **not** establish calibrated uncertainty, stance benefit, active sensing, physical two-hand approach success or statistical superiority. Do not pool its frames as independent trial replicates or call the AprilTag pose an independent-sensor reference.
