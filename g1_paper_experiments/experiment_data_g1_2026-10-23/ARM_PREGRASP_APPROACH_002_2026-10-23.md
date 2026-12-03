# Pre-grasp repeat attempt 002 — IK safely rejected — 2026-10-23

## Outcome

The operator reported returning both arms to the starting posture and
confirmed the area was clear, the box stable, and E-stop supervision present.
Joint control was engaged and fresh feedback was available. One current
FoundationPose-to-bimanual-IK attempt was run through the guarded script path.
The IK gate rejected the targets **before any joint target was sent**; the
robot did not perform this repeat approach. Therefore there is no new palm-gap
measurement for this attempt.

## Rejection data

The script returned:

`IK palm solution rejected: left: palm position error 0.029 m (limit 0.025), axis error 38.1 deg (limit 36.0); right: palm position error 0.024 m (limit 0.025), axis error 37.2 deg (limit 36.0)`

The left solution exceeded both gates. The right position residual was within
the position gate, but its orientation residual exceeded the orientation
gate. The controller's `last_op` remained `engage` (not `goto_targets`) and
the measured arm joints stayed near their pre-run posture, confirming the
guard rejected before motion.

## Inputs/status snapshot before attempt

- Joint control: engaged, `busy=false`; FSM `500`, ready.
- FoundationPose: `running=true`, `tracking_state=tracking`, source snapshot
  sequence `10207`; camera-frame position `[0.037516, 0.045762, 0.565441] m`;
  detector confidence `0.3515`, one miss at the snapshot.
- The exact pose sequence consumed inside the solver was not logged; `10207`
  is the immediately preceding API snapshot, not a guaranteed exact input.
- No hand closure, grasp, lift, base command, or target joint command was sent.

## Interpretation and next action

Do not count this as a failed physical approach: the controller correctly
refused a model solution outside its configured gates. Do not relax the 25 mm
or 36° thresholds based on this one attempt. The next useful step is a fresh
read-only IK sample after checking the box's position/orientation and camera
view; only dispatch if both arms pass. If it repeatedly rejects, adjust the
box placement or resolve the pose/frame mismatch before another physical run.
