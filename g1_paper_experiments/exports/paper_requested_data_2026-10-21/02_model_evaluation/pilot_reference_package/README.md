# Figure/Results inputs — G1 pose pilot (2026-10-20)

Lightweight, shareable copy of selected **existing** evidence. No rosbag, model weights, virtual environment or third-party repository is included. The CSV/JSON are derived from pilot data; S006, R002 and R001 are three trials, not independent repetitions for statistical inference.

## File map

| Folder | Use |
| --- | --- |
| `S006/` | Static trial: exact-source pose pairs, summary, status/reference timelines, D435i `rgb_ready.png`, trial notes. |
| `R002/` | Manual occlusion/recovery: the same tables plus both status timelines. |
| `R001_false_reacquisition/` | Historical `phase_pose_samples.csv`/`phase_summary.json`, **corrected** source-time pair/summary, pose-valid/tracking-state timeline, reference timeline, and an existing recovery timeline figure. |
| `scripts/` | `analyze_source_time.py` produced the source-time tables/timelines; `analyze_recovery_trial.py` produced R001's older receive-time phase files. `analyze_static_pair.py` is the older static analysis; `make_pilot_figures.py` generated the pilot figures. Re-running analysis needs the excluded ROS bags and ROS/Python dependencies; re-running the figure script also needs older S001–S005 figure-input CSVs outside this selected package. |
| `setup/` | Frozen pilot thresholds, box/tag config and measurement record needed to audit the setup and rotation convention. |
| `TRIAL_SUMMARY_2026-10-20.csv` | One-row-per-trial overview for S006 and R002. |

## How the numbers were computed

- `source_time_pairs.csv` **already contains both requested times**: `fp_source_timestamp_ns` (RGB source/capture timestamp carried by FoundationPose diagnostic) and `fp_record_timestamp_ns` (bag-record timestamp of its pose message). It also contains `reference_source_timestamp_ns` and `reference_record_timestamp_ns`. All are nanoseconds.
- `analyze_source_time.py` matches each valid FoundationPose pose to the nearest valid AprilTag reference by RGB source timestamp, with a maximum 33 ms skew; S006 and R002 matched the **same source frame** for their retained pairs. `source_skew_ms` is the pairing check.
- `translation_error_mm` is the Euclidean difference between the two `camera_T_box` translations. `rotation_error_raw_deg` is the SO(3) geodesic angle with identity-only symmetry and is the task-aware rotation metric for this printed-face box. `rotation_error_box_symmetry_deg` minimizes over cuboid D2 (identity plus 180° about each principal axis); it is a **separate geometric diagnostic**, not the main task metric.
- `fp_record_minus_source_ms = (fp_record_timestamp_ns - fp_source_timestamp_ns)/10^6` is the RGB-source-to-**bag-record** lag for FoundationPose. `reference_record_minus_source_ms` is defined analogously. `record_pair_gap_ms` is the absolute difference between pose and reference bag-record times; it is **not** image-source skew or controller decision latency. None of these is a measured sensor-to-decision or pose-age-at-command value.
- The R001 `phase_pose_samples.csv`/`phase_summary.json` use the older receive-time pairing; retain them for audit only. For Fig. recovery pose disagreement, prefer `R001_false_reacquisition/source_time_pairs.csv` and its `source_time_summary.json`. The R001 `status_timeline.csv` has `pose_valid`, `tracking_state` and `session_state`.
- R002 phase boundaries came from chat-confirmed markers **after** physical operator actions; do not interpret its JSON's apparent recovery-after-marker number as physical recovery latency. The R002 box reference also shifted by about 16 mm between selected windows. R001 and R002 are case studies, not guard-effectiveness estimates.
- AprilTag and FoundationPose both use the onboard D435i. Their disagreement is **same-camera reference agreement**, not independent-sensor pose accuracy. Frames within a trial are temporally correlated.

## Fig. 4 setup image status

`S006/rgb_ready.png` is a valid D435i view showing the tagged target box on a larger support carton. An operator is in the background but is not touching or occluding the target. This image **does not show the G1 or the camera mount**. No external overview photograph was available when this package was assembled; therefore a two-panel setup figure is not complete yet.

When available, take one external, unaltered overview photograph that shows G1, onboard D435i/mount location, target box with tag, and support carton in the same scene. Suggested layout: **(a)** external overview (pending), **(b)** `S006/rgb_ready.png`. Do not substitute a generated illustration for the photograph.

Provisional English caption after panel (a) exists: *“Experimental setup for the onboard RGB-D pose pilot. (a) External view of the G1, camera mounting position, tagged target box and support carton. (b) Onboard D435i RGB frame from S006. The target is a 355 × 235 × 145 mm box with a 130 mm AprilTag on its 355 × 145 mm face. FoundationPose and the fiducial reference use the same camera; the robot remained stationary in S006 and R002.”*

The `source_bag` fields in archived JSON point to the original pre-reorganization path. They are historical provenance, not live links; the ROS bags remain in `g1_paper_experiments/experiment_data_g1_2026-09-25/` and `experiment_data_g1_2026-10-20/` and were deliberately omitted here.
