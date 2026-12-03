# CAL05 — new live camera/body measurement and spatial holdout

The operator moved the supported box/carton/chair assembly while G1 stayed standing. The newly surveyed box center was X=0.640 m forward, Y=−0.050 m (robot right), Z=0.826 m above floor, with the tag still facing G1. The survey uncertainty is carried as the operator's ±10 mm estimate; yaw was visually aligned, **not** independently angle-surveyed. This was a real new physical arrangement, unlike CAL04_REPEAT.

## Recorded streams and direct results

| Evidence | Result |
| --- | --- |
| `CAL05.csv` | 150 valid source-time tag-box-pose/odometry pairs over 9.94 s, zero rejects, zero robot commands |
| `CAL05_TIMING_REPEAT.csv` | 88 valid pairs over 5.80 s after the timestamp matcher fix; one unmatched end-of-capture pose; zero robot commands |
| Corrected pose–odometry source-time skew | 5.07 ms median, 9.18 ms p95, 9.59 ms maximum on `CAL05_TIMING_REPEAT.csv` |
| `CAL05_reference_quality/status_timeline.csv` | 76/76 valid tag status messages in 5 s; median reprojection error 0.694 px; median minimum tag edge 89 px |
| Body state | Median odometry height ~0.71954 m; CAL03→CAL05 orientation change ~0.088°; no observed commanded robot motion |

The timestamp bug was that the recorder accepted an older odometry sample within the 50 ms limit immediately. It now waits until odometry crosses the image source timestamp and chooses the nearest sample on either side. Old capture CSVs remain untouched for audit; only the corrected repeat has the improved skew numbers and signed `odom_minus_pose_ms` column.

## Geometry check

The corrected `fit-points` estimator uses the physically surveyed box centers for camera-translation fitting, while using setup-balanced tag/box orientation only as a rotation prior. Training on CAL02 and CAL03 (two distinct physical placements) gives 10.53 mm separation between their implied camera translations. On independent CAL05, the box-center translation residual is **17.04 mm median / 17.29 mm p95** for the original 10 s capture. Repeating CAL05 with corrected timestamp pairing gives **15.33 mm median / 17.29 mm p95** over 88 correlated frames. The files are `CAL05_spatial_holdout_fit_points_001/` and `CAL05_spatial_holdout_fit_points_timing_corrected_002/` respectively. The output is explicitly `candidate_unvalidated`; no TF/config was deployed.

The older full-SE(3) fit was sensitive to planar-tag orientation error: CAL01 is inconsistent with later placements, and its physical survey may have been taken before the tag/box was adjusted. It remains in the record, not silently discarded. CAL05 is a *single independent placement* with many correlated frames; it does not turn 150 frames into 150 trials. Rotation reference, exact `base_footprint` floor origin, palm frames and command-time target error remain unvalidated. These data support a provisional camera-center consistency statement, **not** calibrated pose uncertainty, B0–B4 approach success, or safe arm authorization.
