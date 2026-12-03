# pilot_static_003

- Date: 2026-09-25
- Condition: static robot and box; usable front/top view after repositioning
- Robot motion commanded: no
- FoundationPose: tracking before and throughout recording
- Fiducial: tag36h11 ID 0, outer black-square edge 130 mm
- Box: 355 x 235 x 145 mm
- Mean tag optical-axis distance before recording: 0.687 m
- Reference precheck: 30/30 valid frames
- Reference minimum tag edge before recording: 90.9 px
- Recording duration: 19.249 s
- Bag size: 245.1 MiB
- RGB / depth / CameraInfo messages: 113 / 113 / 115
- FoundationPose valid pose messages: 70
- AprilTag reference pose messages: 113
- FoundationPose status: 38/38 pose-valid and tracking
- Human intervention during recording: none reported

## Paired static result

- Paired samples: 70
- Mean / median / p95 centre error: 8.98 / 8.88 / 10.02 mm
- Mean / median / p95 symmetry-aware rotation error: 1.66 / 1.64 / 1.99 deg
- Mean health: YOLO confidence 0.893, YOLO/CAD IoU 0.850,
  projected visibility 0.945, projected depth coverage 0.996
- Mean / maximum pairing gap using rosbag receive timestamps: 42.88 / 128.44 ms

This is a successful pipeline-validation trial, not a final statistical result.
The AprilTag and FoundationPose estimates share the RealSense D435i, so the
reference is algorithmically independent but not independent-sensor ground truth.
