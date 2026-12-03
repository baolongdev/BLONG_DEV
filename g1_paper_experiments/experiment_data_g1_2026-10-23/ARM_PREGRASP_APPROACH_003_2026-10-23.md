# Pre-grasp repeat attempt 003 — IK safely rejected — 2026-10-23

## Outcome

Following the operator's request to retry with the existing IK thresholds, the
guarded `box_grip_ik` action was run once. It rejected before sending joint
targets; the arms stayed in the engaged starting posture. No physical
approach occurred and there is no new ruler measurement for this attempt.

## Rejection

`IK palm solution rejected: left: palm position error 0.026 m (limit 0.025), axis error 38.6 deg (limit 36.0)`

The right arm was not listed as rejected. The left arm exceeds the position
gate by 1 mm and the orientation gate by 2.6°. No target dispatch occurred;
joint status still showed `last_op=engage`, `busy=false` after the script
ended.

## Inputs/status

- FSM `500`, arm controller engaged and ready.
- Immediately preceding FoundationPose snapshot: sequence `10953`, tracking,
  confidence `0.7076`, zero detector misses; camera-frame position
  `[0.029867, 0.057971, 0.561892] m`.
- Detector bbox bottom was at normalized image coordinate `0.9938`, essentially
  touching the lower image edge; treat this framing as a limitation.
- A raw 640×480 RGB snapshot from this retry is saved at
  [`retry_003_color.jpg`](live_ik_preflight_after_reposition/retry_003_color.jpg).
  Visual review confirms the near face/tag region is cut by the bottom edge;
  software cropping cannot recover the missing image area.
- Exact source pose sequence consumed by the solver was not logged.
- No hand close, grasp, lift, base command, or joint target command was sent.

See also the preceding rejection in
[`ARM_PREGRASP_APPROACH_002_2026-10-23.md`](ARM_PREGRASP_APPROACH_002_2026-10-23.md).
