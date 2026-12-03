# pilot_static_001

- Date: 2026-09-25
- Condition: static robot, static box, frontal visible AprilTag
- Robot motion commanded: no
- FoundationPose: tracking before recording; registration accepted
- Fiducial: tag36h11 ID 0, outer black-square edge 130 mm
- Box: 355 x 235 x 145 mm
- Tag placement: user-confirmed centred and edge-aligned on the 355 x 145 mm face
- Reference limitation: AprilTag and FoundationPose share the RealSense D435i;
  this is an algorithmically independent reference, not independent-sensor ground truth
- Recording duration: 19.141 s
- Bag size: 242.9 MiB
- RGB / depth / CameraInfo messages: 112 / 112 / 113
- FoundationPose valid pose messages: 69
- AprilTag reference pose messages: 113
- Human intervention during recording: none reported

## Paired static result

- Paired samples: 69
- Mean / median / p95 centre error: 8.84 / 8.60 / 10.02 mm
- Mean / median / p95 symmetry-aware rotation error: 0.63 / 0.60 / 0.93 deg
- Mean health: YOLO confidence 0.950, YOLO/CAD IoU 0.874,
  projected visibility 1.000, projected depth coverage 0.992
- Mean / maximum pairing gap using rosbag receive timestamps: 45.05 / 91.05 ms

This is a pipeline-validation trial only. It is not part of a final statistical
evaluation and must not be presented as independent-sensor ground truth.
