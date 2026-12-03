# RealSense-only static pilot comparison — 2026-09-25

| Trial | Condition | Paired poses | Mean / p95 translation | Mean / p95 rotation | Mean IoU | Mean visibility | Tracking outcome |
|---|---|---:|---:|---:|---:|---:|---|
| `pilot_static_001` | clear static view | 69 | 8.84 / 10.02 mm | 0.63 / 0.93 deg | 0.874 | 1.000 | stable |
| `pilot_static_002` | partial/image-boundary | 11 | 88.43 / 90.07 mm | 87.51 / 87.81 deg | 0.438 | 0.637 | reacquiring |
| `pilot_static_003` | restored front/top view | 70 | 8.98 / 10.02 mm | 1.66 / 1.99 deg | 0.850 | 0.945 | stable |
| `pilot_static_004` | 26.49 deg oblique view | 71 | 8.22 / 8.39 mm | 0.94 / 1.12 deg | 0.523 | 0.933 | stable |
| `pilot_static_005` | right-side partial occlusion | 71 | 11.03 / 11.35 mm | 1.03 / 1.28 deg | 0.572 | 0.918 | stable; detector mostly missed |

Trial 002 is retained as a failure case and must not be pooled with clear-view
accuracy samples. These pilots show that the logging and health signals can
distinguish this observed gross failure, but three trials do not establish
calibration or any statistical claim. All references use the same D435i as
FoundationPose and are not independent-sensor ground truth.

Trial 004 is also a warning against treating IoU alone as calibrated risk: its
IoU was much lower than trials 001/003 while its reference disagreement stayed
small. Calibration must use the frozen combination of health signals and a
held-out evaluation split.

In trial 005, YOLO reported a miss in 27/38 status samples (maximum miss count
12), while FoundationPose remained pose-valid and its disagreement with the
fiducial reference increased only modestly. This is a static temporal-tracking
case; it does not demonstrate recovery after motion.
