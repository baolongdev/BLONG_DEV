# IK pilot — 40 mm / 40° gates, start posture — 2026-10-23

## Outcome

The live backend was confirmed running with the updated solver gates: position
`40 mm`, orientation `40°`. One guarded bimanual `box_grip_ik` run was started
from the arm start posture. FoundationPose supplied a live pose and IK sent the
joint targets; the controller reported `goto_targets: ok=true, aborted=false`
and reached the wait/hold step. The script then released the arm controller
successfully. This is a completed commanded approach; physical palm-to-box
clearance is pending the operator's ruler measurement, so do not yet label it
a verified physical pre-grasp success.

## Configuration and inputs

- Backend: `IK_POSITION_TOLERANCE_M=0.040`,
  `IK_ORIENTATION_TOLERANCE_RAD=40°`.
- Box target size from deployed backend state: `[0.235, 0.355, 0.145] m`
  (width, length, height ordering used by this code).
- Before the run, the latest FoundationPose status was `tracking`,
  `pose_valid=true`, `pose_age_ms=0`, projected visible fraction `0.988`,
  depth coverage `0.945`, translation speed `0.00057 m/s`, rotation speed
  `1.90°/s`. The detector had no current bbox (`yolo_confidence=0`, miss count
  `667`), so the motion used the continuing FoundationPose pose despite a
  detector miss streak. This health caveat must remain attached to the trial.
- The exact pose sequence consumed inside `solve()` was not atomically exposed.
  A subsequent live API snapshot reported seq `265`, position
  `[0.045885, -0.022527, 0.558913] m`, but is post-dispatch and must not be
  presented as the exact solver input.

## Robot feedback and physical verification

- FSM `500`; arm controller engaged for the run.
- At the hold step, measured joint angles (rad), IDs 15–21 left and 22–28
  right: `[-0.603, 0.325, -0.123, 1.345, -0.513, 0.081, -0.000]` and
  `[-0.516, -0.436, 0.150, 1.118, 0.577, 0.092, -0.001]`.
- `goto_targets` completed without abort; then arm release completed with
  `engaged=false`, `busy=false`.
- Operator-reported ruler readings for palm/gripper-to-box clearance: **left
  12 mm, right 8 mm** (interpreting the two values in left/right order as
  requested). The exact ruler contact surfaces were not specified, so these
  are physical gap measurements, not 3-D palm pose errors.
- No grasp or lift was attempted.

## Interpretation

Increasing the position gate from 25 to 40 mm allowed dispatch where the
previous trial had been rejected at 32 mm; the 40° orientation gate was kept.
The operator-measured gaps indicate both hands reached a close pre-grasp
position in this run. Keep the result as an exploratory pilot under the relaxed
40 mm / 40° dispatch gates, separate from old-gate trials; it does not by itself
establish a 3-D task-space error or grasp/lift success.

