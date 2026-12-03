# Pre-grasp retry 004 — framing improved, IK still rejected — 2026-10-23

## Outcome

At the operator's request, the live color frame and pose were checked after
reframing, then one guarded `box_grip_ik` action was attempted using the
unchanged 25 mm / 36° gates. The action was rejected before joint target
dispatch. The arms remained in their engaged starting posture; no new physical
clearance measurement applies to this retry.

## Rejection and live input

- Rejection: left palm position residual `24 mm` (passes 25 mm) and axis
  residual `37.7°` (fails 36°). The right arm was not listed as rejected.
- Immediately preceding pose API snapshot: sequence `11494`,
  `tracking_state=tracking`, position `[0.030625, 0.057547, 0.563882] m`,
  confidence `0.4302`, zero misses; detector box bottom at normalized `0.9854`.
- The 640×480 snapshot is
  [`current_rgb_check.jpg`](live_ik_preflight_after_reposition/current_rgb_check.jpg).
  The carton is more fully visible, but close to the lower image boundary.
- After the attempt, the tracker remained `tracking`, but reported confidence
  `0`, 22 detector misses, and no bbox. The precise pose sequence consumed
  inside the solver was not logged.
- Controller remained engaged, `busy=false`, FSM `500`; `last_op` stayed
  `engage`, confirming the rejection happened before a target command.

## Interpretation

Improving the framing did not clear the persistent orientation residual. Do
not increase the motor-path orientation gate to force this approach. Resolve
the camera/object frame or palm target orientation, then re-run a read-only
solve before another physical dispatch.
