# RGB-D synchronization and live FoundationPose capture — 2026-10-23

## What was run

- Compared delivery timing for exact-header-stamp pairs on the aligned D435i RGB
  and depth topics: raw `/camera/aligned/color/image_raw` and compressed
  `/camera/aligned/color/compressed`, each against
  `/camera/aligned/depth/image_raw`.
- Saved a short live rosbag while FoundationPose was tracking. No navigation
  goal or body/arm command was issued during this capture.
- Analyzed unique FoundationPose source-frame samples with the accompanying
  script. The bag includes RGB, depth, CameraInfo, camera diagnostics,
  FoundationPose pose/status, TF, odometry and IMU.

## Measurements

| Measure | Result | Interpretation |
|---|---:|---|
| Raw RGB/depth exact-header pairs | 85 in 8 s (~10.55 Hz) | Header stamps matched exactly; callback arrival skew was depth minus RGB, median 71.405 ms, p95 80.026 ms, max 93.794 ms. |
| Compressed RGB/depth exact-header pairs | 84 in 8 s (~10.55 Hz) | Header stamps matched exactly; callback arrival skew median −3.042 ms, p95 −0.821 ms, max 0.618 ms. |
| Live capture duration / bag size | 34.485 s / 238.8 MiB | ROS bag writer continued through startup/stop and split into two SQLite files. |
| Camera streams in bag | 373 compressed RGB, 372 aligned depth, 373 CameraInfo | Approximately 10.8 Hz for each stream over the bag duration; bag recorder may drop/cache fewer messages than the publisher. |
| Unique FoundationPose source frames | 92 | All 92 emitted valid poses and reported `tracking`. |
| RGB/depth source-frame IDs equal | 92/92 (100%) | On these emitted pose records, the worker identified the same RGB and depth source frame. This is stronger evidence about actual pairing than callback arrival skew alone. |
| `cycle_compute_ms` | median 363.348 ms; p95 450.604 ms | Worker compute-cycle timing only, not a complete policy/decision/action latency. |
| Pose source → bag record timestamp | median 53.436 ms; p95 101.068 ms | Source-to-recorder delay only; not sensor-to-decision or sensor-to-command latency. |
| Projected visibility / depth coverage | median 1.000 / 0.983 | Healthy-looking observation in this clear static capture; not a calibrated uncertainty measure. |
| YOLO/CAD IoU / confidence | median 0.739 / 0.818 | Detector/registration health signals, not ground-truth pose error. |
| Translation dispersion in camera frame | population std: X 7.01 mm, Y 1.17 mm, Z 1.95 mm | Repeatability/variation over this short capture. X is visibly more variable; this is not absolute pose accuracy. |
| Rotation dispersion from SO(3) medoid | median 1.286°, p95 2.631° | Ordinary geodesic angle; no box-symmetry quotient applied. Not an orientation-error claim. |

The raw-vs-compressed callback skew suggests compressed delivery is more
time-balanced on this host. However, the live worker still ran with
`--rgb-transport raw`; during the capture it emitted 92 valid poses whose RGB
and depth source-frame IDs matched 92/92 times. Therefore raw callback skew did
**not** demonstrate a tracking/pairing failure in this run. The code now permits
`FOUNDATIONPOSE_RGB_TRANSPORT=compressed` (default for a newly started
supervisor), but the existing supervisor process has not reloaded that code.
This change remains pending a normal restart of `foundationpose.service` by an
operator with systemd authorization; restarting it briefly interrupts
FoundationPose only and does not move the robot.

## Files

- Bag: [`rgbd_tracking_capture_001_2026-10-23/`](rgbd_tracking_capture_001_2026-10-23/)
- Per-source-frame CSV: [`POSE_ANALYSIS_source_samples.csv`](rgbd_tracking_capture_001_2026-10-23/POSE_ANALYSIS_source_samples.csv)
- Summary JSON: [`POSE_ANALYSIS_summary.json`](rgbd_tracking_capture_001_2026-10-23/POSE_ANALYSIS_summary.json)
- Reproducible analyzer: [`analyze_foundationpose_bag.py`](../tools/analyze_foundationpose_bag.py)
- Synchronization visuals: [`rgbd_sync_raw_001.jpg`](rgbd_sync_raw_001.jpg), [`rgbd_sync_compressed_001.jpg`](rgbd_sync_compressed_001.jpg)

Re-run analysis with:

```bash
python3 g1_paper_experiments/tools/analyze_foundationpose_bag.py \
  g1_paper_experiments/experiment_data_g1_2026-10-23/rgbd_tracking_capture_001_2026-10-23
```

## What this does not establish

This is a clear-view perception/timing capture, not independent pose validation,
calibrated uncertainty, a body-adjustment trial, an arm approach, grasp/lift,
active sensing, or any B0–B4 physical outcome. No reference pose was recorded
for this run. The tag/reference from the same camera would not be independent
ground truth. B0–B4 completion counts and physical approach success still need
trial-level source records or new, instrumented trials.

## Immediate next step

After the operator authorizes/restarts the FoundationPose service so the new
compressed-transport configuration is actually loaded, rerun the same short
capture and confirm source-frame matching plus tracking continuity. Then
collect a target/reference measurement with an independent surveyed pose and
validate palm frames/IK. Only after those gates pass should a supervised arm
approach trial be scheduled; do not treat the current alignment proposal or IK
evaluator output as physical success.
