# Method mechanism — implementation specification

This specification is independent of the eventual result values and can be used to write and implement Method now.

## 1. State and frame contract

Use one explicit planning frame, `base_footprint`, at the readiness-decision timestamp. For every pose sample, retain:

- source sensor timestamp and reception timestamp;
- `camera_T_object` from FoundationPose;
- independently measured `reference_T_object`;
- the timestamped transform chain required to express both in `base_footprint`;
- body state, camera/head posture and transform age.

Samples without an independently measured reference pose do not enter accuracy or calibration metrics. A stable estimate is not a substitute for reference accuracy.

The preferred independent reference is an external calibrated tracker or fixed external camera observing a fiducial rigidly attached to the box. It must not reuse the same RGB-D measurements or FoundationPose output. Record its calibration revision and time-alignment residual.

## 2. Pose health and calibrated uncertainty

For each frame construct a health vector

```text
h_t = [mask IoU, depth coverage, projected visible fraction,
       translation innovation, rotation innovation, pose age,
       tracking state, reacquisition state, RGB-depth skew].
```

The current health fields are diagnostic features, not calibrated uncertainty by themselves. Convert them into predicted error bounds using a split-conformal calibration stage:

1. Compute raw risk scores for translation, symmetry-aware rotation and left/right palm-target displacement from a fixed temporal window.
2. Fit monotone score mappings only on the calibration/tuning split.
3. Apply conformal quantiles to produce held-out bounds `u_trans_m`, `u_rot_rad`, `u_left_palm_m` and `u_right_palm_m` at target coverage `1-alpha`.
4. Freeze the mapping before final evaluation.

Report empirical coverage, coverage error, sharpness and risk-coverage curves on held-out data. The paper may claim *calibrated pose uncertainty* only if held-out coverage is reported against independent reference pose.

## 3. Object symmetry and palm targets

Evaluate rotation as

```text
e_R = min over S in G of angle(R_gt^T R_est S)
```

where `G` is a predeclared object symmetry group. For the unlabelled cuboid geometry, the candidate group is the identity plus 180-degree rotations about its three principal axes. If printed-face semantics determine the grasp, use identity-only or a smaller task-valid subgroup. Store `symmetry_group_id` per trial; never choose the symmetry after seeing an error.

Generate left and right palm targets with one frozen deterministic function from object pose and grasp profile. Compute target deviation twice, once from the estimate and once from the independent reference. This prevents the IK evaluator from serving as its own ground truth.

## 4. Stance candidates and four core methods

All methods receive the same perception stream, candidate set, arm controller, collision model, stopping budget and success definition.

Candidate base stances are sampled around the box from a fixed lattice in distance, azimuth and yaw, then clipped by navigation and collision constraints.

### GEO_REGION

Select the nearest stance inside the current configured geometric standing region. No arm IK feasibility or uncertainty is used.

### NOMINAL_BIMANUAL

For each candidate, solve both arm approaches at the nominal object pose, enforce joint limits and self/environment collision checks, and score simultaneous clearance and manipulability. Select the highest-scoring feasible stance.

### ROBUST_BIMANUAL

Evaluate each candidate over fixed samples from the calibrated pose uncertainty set. Score the lower confidence bound of simultaneous two-arm feasibility and select the best candidate. A stance is robust-ready only when its estimated feasibility probability exceeds the frozen threshold.

### FULL_ACTIVE_TASK

Start with robust stance evaluation. If readiness is insufficient and the sensing budget remains, select the reachable viewpoint with maximum predicted improvement in robust bimanual feasibility per unit motion/time cost. Observe again, update uncertainty and repeat until ready, budget exhaustion or timeout.

## 5. Active-sensing baseline

`GEOMETRIC_ACTIVE` uses the same candidate viewpoints and observation budget as `FULL_ACTIVE_TASK`, but selects the viewpoint that maximizes predicted visible surface/depth coverage without using arm feasibility. This isolates task-aware view selection from simply moving or collecting more frames.

Every view action logs:

- candidate set and selection reason;
- predicted visibility, uncertainty and feasibility change;
- realized post-observation change in the same quantities;
- motion distance and elapsed time.

## 6. Readiness gate

Readiness is a decision that precedes physical approach. It requires all of:

- pose, transform and robot state are fresh;
- tracking state is permitted and health thresholds pass;
- predicted uncertainty bounds are below frozen limits;
- both palm targets pass reachability, joint-limit and collision checks;
- robust feasibility probability is above threshold for robust methods;
- no safety/mux/control fault is active.

The decision record must include the exact blocker or `READY`. Physical arm approach is then executed for every ready trial unless a documented safety abort occurs. IK feasibility alone is never counted as approach success.

## 7. Budget matching

Active methods share identical maximum view count, extra sensing time and body-motion budgets. Report success against all three costs. In addition to raw success, plot success versus elapsed-time and view-count budget so an advantage cannot be attributed only to longer operation.

