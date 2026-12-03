# pilot_static_005

- Date: 2026-09-25
- Condition: static robot and box; right-side partial occlusion
- Occlusion fraction: not metrically measured; operator targeted 20--25 percent
- Robot motion commanded: no
- FoundationPose: tracking before and throughout recording
- Fiducial: tag36h11 ID 0 remained unoccluded; outer black-square edge 130 mm
- Box: 355 x 235 x 145 mm
- Mean tag optical-axis distance before recording: 0.698 m
- Reference precheck: 30/30 valid frames
- Reference minimum tag edge before recording: 90.8 px
- Recording duration: 19.178 s
- Bag size: 244.7 MiB
- RGB / depth / CameraInfo messages: 113 / 113 / 114
- FoundationPose pose messages: 71
- AprilTag reference pose messages: 114
- FoundationPose status: 38/38 pose-valid and tracking
- Detector status: 27/38 `miss`, 11/38 `detected`; maximum consecutive miss count 12
- Human intervention during recording: none reported

## Paired partial-occlusion result

- Paired samples: 71
- Mean / median / p95 centre error: 11.03 / 11.05 / 11.35 mm
- Mean / median / p95 symmetry-aware rotation error: 1.03 / 1.00 / 1.28 deg
- Mean health: YOLO confidence 0.071 (zeros retained for misses),
  YOLO/CAD IoU 0.572, projected visibility 0.918, projected depth coverage 0.990
- Mean / maximum pairing gap using rosbag receive timestamps: 38.60 / 80.74 ms

This pilot shows detector degradation while the temporal tracker remained
stable in this particular static condition. It does not establish robustness
under arbitrary occlusion. It remains a same-camera reference and is not
independent-sensor ground truth.
