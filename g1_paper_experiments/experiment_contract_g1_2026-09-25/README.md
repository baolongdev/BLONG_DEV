# Experiment contract for G1 bimanual readiness

Version: `pilot-v1`, dated 2026-09-25.

This folder converts the four requested result groups into a concrete, analysis-ready data contract. It does **not** contain experimental results yet.

## Files

- `METHOD_SPEC.md`: mechanism to implement and describe in Method.
- `OUTCOME_LOCK.yaml`: pilot definitions, budgets, thresholds and exclusion rules. Freeze a copy before data collection; any later change requires a new version.
- `DATA_DICTIONARY.md`: exact metrics and field semantics.
- `trial_summary_template.csv`: one row per trial; this is the primary Results table input.
- `pose_health_samples_template.csv`: high-rate pose, reference pose, health and uncertainty samples keyed by `trial_id`.
- `active_sensing_decisions_template.csv`: every optional view-selection decision, including predicted and realized benefit.
- `phase_events_template.csv`: timestamps for navigation, observation, readiness, approach, grasp and lift.
- `pilot_core_60_trials.csv`: balanced core pilot: 5 paired blocks × 3 conditions × 4 methods.
- `active_sensing_addon_15_trials.csv`: geometric-view baseline missing from the core matrix.
- `CAPTURE_CHECKLIST.md`: per-trial operator checklist and required ROS topics.
- `CURRENT_GAPS.md`: what the deployed stack already supplies and what must be added before each claim is defensible.
- `reference_setup/`: AprilTag fiducial-reference node, box/tag transform config and physical setup guide for the onboard D435i-only case.

## Trial counts

The requested core pilot is 60 trials:

```text
5 repeats × 3 conditions × 4 stance methods = 60
```

The direct Active-Sensing ablation has three arms: no active sensing, geometry-driven active sensing and task-impact-driven active sensing. The first and third already occur in the 60-trial matrix. Adding the missing geometry-driven arm requires 15 additional matched trials:

```text
5 repeats × 3 conditions × 1 added method = 15
```

Therefore:

- workflow/variance pilot only: 60 trials;
- pilot that also directly tests the Active-Sensing claim: 75 trials.

Pilot data used to tune parameters, fit uncertainty calibration or refine failure labels must be tagged `study_phase=pilot_tuning` and excluded from the final held-out evaluation.

## Required folder layout for collected data

```text
dataset_root/
├── frozen_protocol/
│   ├── OUTCOME_LOCK.yaml
│   ├── code_commit.txt
│   └── config_bundle.sha256
├── trial_summary.csv
├── pose_health_samples.csv
├── active_sensing_decisions.csv
├── phase_events.csv
└── trials/
    └── <trial_id>/
        ├── metadata.yaml
        ├── <trial_id>.mcap             # or rosbag2 directory
        ├── overview.mp4
        ├── before.jpg
        └── after.jpg
```

Never delete refusals, timeouts or physical failures. Record operator intervention explicitly and preserve the original logs.
