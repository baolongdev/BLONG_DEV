# Live runtime and motion preflight — 23/10/2026

## Read-only runtime sample

Sampled the running FoundationPose worker status file for 15 s and retained one
row per distinct RGB source frame ID. This is a local worker-status sample, not
a ROS-bag-recorded end-to-end decision cycle.

| Metric | n | Median | p95 (nearest rank) |
|---|---:|---:|---:|
| `cycle_compute_ms` | 34 | 456.084 ms | 569.509 ms |
| `yolo_inference_ms` | 34 | 76.209 ms | 126.757 ms |
| `track_inference_ms` | 34 | 330.665 ms | 459.848 ms |
| `yolo_cad_iou` | 34 | 0.757 | 0.765 |
| `projected_depth_coverage` | 34 | 0.959 | 0.963 |
| `projected_visible_fraction` | 34 | 1.000 | 1.000 |

All 34 unique-frame records reported `tracking_state=tracking` and
`pose_valid=true`. The worker's `pose_age_ms` field was 0.000 for all rows; do
not use it as command-time pose age without validating that field's semantics
and the decision/command timestamps. These values are descriptive for this one
live scene only, not uncertainty calibration or a held-out accuracy result.

Camera status at the read-only preflight reported aligned RGB-D streaming at
640×480 and 13.02 measured frames/s, with matching native timestamp domains and
0.122 ms color-depth offset. This is service status, not a fresh 15 s raw-image
throughput audit.

## Motion readiness check

`g1_nav_doctor --json --sample-seconds 2` reported:

- Safety components (`robot_interface`, `body_tf`, `cloud_filter`,
  `localization_adapter`, `velocity_guard`) healthy; `map→odom` and
  `odom→base_footprint` fresh.
- Nav2 nodes were present as processes, but the `NavigateToPose` action,
  lifecycle services, local/global costmaps, and robot control-state service
  were unavailable to the ROS client. The mux reported stale navigation input
  and zero output.
- `ready=false`; no navigation, base, arm, or hand command was sent.

Therefore no B0–B4 physical approach or active-sensing movement was attempted.
This is a blocked preflight, not a failed robot trial. Existing dry-run data
remain in [ALIGNMENT_DRY_RUN_2026-10-23.md](ALIGNMENT_DRY_RUN_2026-10-23.md).
