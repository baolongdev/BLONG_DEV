# pilot_static_002

- Date: 2026-09-25
- Intended condition: farther static full-view observation
- Observed condition: partial / near image boundary; retain as a degraded-view pilot
- Robot motion commanded: no
- FoundationPose: registered initially, then alternated between tracking and reacquiring
- Fiducial: tag36h11 ID 0, outer black-square edge 130 mm
- Box: 355 x 235 x 145 mm
- Mean tag optical-axis distance before recording: 0.773 m
- Reference precheck: 30/30 valid frames
- Reference minimum tag edge before recording: 89.8 px
- Recording duration: 19.319 s
- Bag size: 244.9 MiB
- RGB / depth / CameraInfo messages: 113 / 113 / 115
- FoundationPose pose messages: 11
- AprilTag reference pose messages: 114
- Human intervention during recording: none reported

## Paired degraded-view result

- Paired samples: 11
- Mean / median / p95 centre error: 88.43 / 88.58 / 90.07 mm
- Mean / median / p95 symmetry-aware rotation error: 87.51 / 87.51 / 87.81 deg
- Mean YOLO confidence: 0.955
- Mean YOLO/CAD IoU: 0.438
- Mean projected visible fraction: 0.637
- Mean projected depth coverage: 1.000
- FoundationPose status messages: 39; `pose_valid=false` in 33 and `true` in 6
- Tracking-state counts: 21 reacquiring, 17 tracking, 1 unset

This trial is not a valid full-view accuracy sample. It is retained as evidence
of a gross wrong-pose / reacquisition failure mode in a boundary view. It must
not be presented as independent-sensor ground truth because both estimators
share the RealSense D435i.
