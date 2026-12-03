# pilot_static_004

- Date: 2026-09-25
- Condition: static robot and box; oblique view
- Reference-measured rotation from `pilot_static_003`: 26.49 deg, approximately about box +Z
- Robot motion commanded: no
- FoundationPose: tracking before and throughout recording
- Fiducial: tag36h11 ID 0, outer black-square edge 130 mm
- Box: 355 x 235 x 145 mm
- Mean tag optical-axis distance before recording: 0.692 m
- Reference precheck: 30/30 valid frames
- Reference minimum tag edge before recording: 91.4 px
- Recording duration: 19.262 s
- Bag size: 245.6 MiB
- RGB / depth / CameraInfo messages: 114 / 113 / 115
- FoundationPose pose messages: 72; 71 met the 150 ms pairing limit
- AprilTag reference pose messages: 113
- FoundationPose status: 38/38 pose-valid and tracking
- Human intervention during recording: none reported

## Paired oblique-view result

- Paired samples: 71
- Mean / median / p95 centre error: 8.22 / 8.21 / 8.39 mm
- Mean / median / p95 symmetry-aware rotation error: 0.94 / 0.91 / 1.12 deg
- Mean health: YOLO confidence 0.798, YOLO/CAD IoU 0.523,
  projected visibility 0.933, projected depth coverage 0.971
- Mean / maximum pairing gap using rosbag receive timestamps: 41.58 / 92.80 ms

The lower IoU did not correspond to a large pose error in this trial. This is
useful for fitting a multi-signal health model rather than applying a single
IoU threshold. It remains a same-camera pipeline pilot, not independent-sensor
ground truth or a final statistical result.
