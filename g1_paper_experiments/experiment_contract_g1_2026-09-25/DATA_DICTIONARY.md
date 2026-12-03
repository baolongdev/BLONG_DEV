# Data dictionary and result metrics

## Primary keys

- `trial_id`: immutable identifier shared by every table, bag and video.
- `sample_id`: unique within `pose_health_samples.csv`.
- `decision_index`: active-view decision number within a trial.
- `event_index`: ordered phase event number within a trial.

## Four result groups

### Reliability Calibration

Per matched pose sample:

- translation error: Euclidean distance between estimated and reference object origins in the evaluation frame;
- symmetry-aware rotation error: minimum geodesic SO(3) error over the predeclared symmetry group;
- left/right palm-target translation and rotation deviations, produced by the same frozen target generator;
- uncertainty coverage: whether each actual error lies within its pre-command predicted bound;
- calibration error: absolute difference between target and empirical coverage across risk bins;
- sharpness: median predicted bound at the fixed target coverage;
- risk-coverage curve: actual error after retaining samples from lowest to highest predicted risk.

`mask_iou`, `depth_coverage`, `visible_fraction` and temporal consistency are predictors. They are not accuracy labels.

### Stance Selection

- approach success rate: successful physical two-arm approaches / all trials;
- false-ready rate: `ready=true` and physical approach unsuccessful, divided by all `ready=true` trials;
- rejection rate: `ready=false` without timeout, divided by all trials;
- timeout rate: any frozen phase timeout, divided by all trials;
- path cost: body adjustment distance and absolute accumulated yaw;
- completion time: trial start through terminal outcome.

Report paired differences within identical `paired_block_id`. Use confidence intervals clustered by layout/session, not individual video frames.

### Active-Sensing Ablation

- number of added views;
- predicted versus realized uncertainty reduction;
- predicted versus realized robust-feasibility change;
- task success;
- total and observation-only time;
- success under matched view, time and motion budgets.

### Real-Robot Validation

- full task success and conditional success among ready trials;
- tracking-loss count and reacquisition time;
- per-phase durations;
- sensor-to-decision latency: readiness decision timestamp minus source pose timestamp;
- pose age at approach command;
- approach, grasp and lift outcomes under clear, occluded, degraded-tracking and workspace-boundary cases.

## Categorical values

`method`:

- `GEO_REGION`
- `NOMINAL_BIMANUAL`
- `ROBUST_BIMANUAL`
- `FULL_ACTIVE_TASK`
- `GEOMETRIC_ACTIVE`

`terminal_status`:

- `SUCCESS`
- `REJECTED`
- `TIMEOUT`
- `APPROACH_FAILED`
- `GRASP_FAILED`
- `LIFT_FAILED`
- `SAFETY_ABORT`
- `HARDWARE_ABORT`
- `LOG_INVALID`

`failure_reason` must be a stable machine-readable code plus optional free-text detail. Do not collapse all failures into `other`.

## Missing data

Use empty CSV fields for not-applicable values. Do not encode missing values as zero. Boolean values are lowercase `true`/`false`. Timestamps are integer nanoseconds in the common experiment clock plus an ISO-8601 session timestamp in metadata.

