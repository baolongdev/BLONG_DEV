# CAL04_REPEAT — new live capture, same physical placement as CAL03

The operator confirmed G1/camera and box stayed at the CAL03 placement, so the recorded survey was X=0.80 m, Y=+0.02 m, Z=0.83 m. This is a **repeatability capture**, not a new independent spatial holdout.

`CAL04_REPEAT.csv` contains 151 accepted source-time AprilTag box-pose/odometry pairs over 9.941 s, zero frame/odometry-skew rejects, and zero robot commands. It has four distinct camera-pose values. Relative to CAL03, the median camera-frame box translation was identical at the printed precision (0.0 mm) and the median orientation differed about 0.05°. A fresh RGB image is `CAL04_preflight_rgb.png` with its source timestamp in the adjacent JSON.

The corrected `fit-points` method uses the physical box-center measurements for translation, rather than composing noisy planar-tag orientation into every camera-origin translation. Using CAL02/CAL03 as training, its setup-level translation estimates differ by 10.53 mm. On this **same-placement** repeat, the residual was 5.27 mm median / 12.95 mm p95. Those numbers demonstrate short-term repeatability only; they do **not** validate accuracy at a new location, the yaw reference, or palm-target error. The output remains `candidate_unvalidated` in `diagnostic_repeat_not_spatial_holdout_001/` and was not deployed.
