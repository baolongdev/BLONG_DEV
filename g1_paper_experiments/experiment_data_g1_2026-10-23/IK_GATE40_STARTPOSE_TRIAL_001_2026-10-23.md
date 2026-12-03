# IK pilot — 40° orientation gate, start posture — 2026-10-23

## Outcome

One live FoundationPose-to-bimanual-IK attempt was run from the arm start
posture after restarting the dashboard backend so the 40° gate was active.
The solver **rejected before sending joint targets**. The arms did not perform
an approach; the arm controller was subsequently released successfully.

## Measured solver result

- Active solver-dispatch limits: translation `25 mm`; orientation `40°`.
- Left palm: position residual `32 mm` (**fails** 25 mm); axis residual
  `38.8°` (**passes** 40°).
- The script stopped at the IK block. No successful bimanual approach or
  physical palm-to-box distance was measured in this trial.
- This is a solver rejection, not an approach failure and not a grasp trial.

## Live perception and robot state

- FoundationPose was live and tracking around the attempt; the post-attempt
  API snapshot reported `tracking_state=tracking`, pose sequence `293`,
  position `[0.032815, 0.058552, 0.565924] m`, confidence `0.525746`,
  `yolo_detected=true`, and `yolo_miss_count=0`.
- The same snapshot's detector bbox was `[0.1703, 0.3438, 0.9297, 0.9833]`
  in normalized image coordinates; the box remained close to the lower image
  boundary.
- Important limitation: the API snapshot above was captured immediately
  after the solver result, not atomically from inside `solve()`. The solver's
  own exact source pose sequence was not exposed in its error response.
- Joint controller was engaged for the attempt, FSM `500`, `busy=false` after
  rejection. It was then released; final status was `engaged=false`,
  `busy=false`, `last_result={"ok":true,"op":"release"}`.

## Interpretation / next step

The requested 40° change did what it was intended to do: the measured
orientation residual is now inside the gate. Translation is the remaining
reject reason (`32 mm` versus `25 mm`). No position-gate change was made and no
physical motion was forced. To get a successful approach, first improve the
pose/target alignment or explicitly choose a wider translation dispatch gate
for a separately labeled pilot; any such motion result must be measured and
reported as the new configuration, not retroactively substituted into the
paper's previous outcome definition.

