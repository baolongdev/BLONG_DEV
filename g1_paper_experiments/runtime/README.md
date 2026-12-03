# B0–B4 policy core

`bimanual_policy.py` is a ROS-independent, replayable decision layer. It selects
a stance candidate or an observation action and returns a `Decision` record.
It does **not** publish velocity, joint, hand, or navigation commands.

## Policy mapping

- **B0** — nearest reachable, collision-free candidate inside the configured
  geometric standing region.
- **B1** — feasible nominal two-arm candidate with the highest supplied score.
- **B2** — candidate with the highest simultaneous-bimanual feasibility lower
  bound over a fixed, equal-size pose-sample set; `delta` and readiness
  threshold must be supplied from a frozen protocol.
- **B3** — B2, then an uncertainty-driven observation action when robust
  readiness fails. The caller must supply the frozen scorer and objective ID.
- **B4** — B2, then a task-aware expected-terminal-cost observation action when
  robust readiness fails. The caller must supply the frozen scorer and
  objective ID.

Example call shapes (the candidate generator and IK/collision evaluator are
intentionally external):

```python
geo_decision = decide("B0", candidates)  # no IK output is consumed by B0

decision = decide(
    "B2", candidates, evaluations,
    robust_threshold=0.90,
    delta=0.05,
)
record = decision.to_dict()  # persist alongside trial_id and timestamps
```

For B3/B4, pass a method-specific `acquisition_score_fn`, non-empty
`objective_id`, and the remaining view/time/travel budgets. The code considers
all supplied actions that fit the remaining time and distance budget, and
selects one deterministically. `remaining_views` is an exhaustion gate; the
caller decrements it after each actual observation and invokes the policy again
with fresh measurements.

## Not yet connected / required before physical trials

The local method contract does not freeze the exact B3/B4 score equations and
weights. The caller still needs to provide and version those scorers; no default
or invented objective is embedded here. The policy also depends on external
implementations for fixed-lattice stance generation, calibrated pose sampling,
simultaneous arm IK, joint-limit and self/environment collision checks, safety
state freshness, and logging. It is not yet an adapter to the robot's arm SDK,
Nav2, or velocity guard. Do not interpret `decision == "execute"` as permission
to command hardware: a separate readiness/safety gate and validated trajectory
executor are required.

The corresponding method contract is
`../exports/paper_requested_data_2026-10-21/04_method_contract/METHOD_SPEC.md`;
the currently locked pilot thresholds and budgets are in `OUTCOME_LOCK.yaml`.
