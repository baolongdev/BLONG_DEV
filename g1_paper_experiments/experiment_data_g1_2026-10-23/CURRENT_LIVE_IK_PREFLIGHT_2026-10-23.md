# Current live FoundationPose → IK preflight — 23/10/2026

Read-only calculation using the live FoundationPose cache and backend IK code.
No arm, hand, base, or navigation command was sent.

## Code checks

- Fixed a frontend/backend object-axis correction mismatch: frontend and backend
  now both use −90° about object Z.
- Added an upright-cuboid prior in the IK path. When the estimated local 145 mm
  height axis points down, it selects the 180°-symmetric branch about local Y,
  preserving the local-Y tagged-face normal.
- `pytest web_dashboard/backend/tests/test_box_grip_ik.py`: **4 passed**.

## Earlier live result before the latest box repositioning

At approximately `(x=0.40, y=0.01, z=0.815) m`, the left arm failed and the
right arm passed. The detailed report retains that sample.

## Latest live result after the box was moved closer

The transformed pose is now about `(x=0.338, y=−0.008, z=0.809) m` in the same
provisional robot-attached frame. With the upright cuboid prior and default
90 mm clearance, all five consecutive IK samples passed:

| Arm | Position residual | Orientation residual | Gate |
|---|---:|---:|---|
| Left | 12.96–13.20 mm | 29.11–29.50° | Pass (25 mm, 36° limits) |
| Right | 9.78–9.91 mm | 19.08–19.48° | Pass |

The read-only `solve()` call returned `ok=true` and 12 joint targets; none were
sent. Tracker health was `pose_valid=true`, age 0 ms, health fail count 0,
visible fraction 0.842, depth coverage 0.977, and CAD IoU 0.803. A fresh RGB
image was captured; visual review shows the box fills the lower part of the
frame and its near/tag side is clipped at the bottom. Detector confidence was
0, with miss count 575 at image capture (607 by the following IK sample).
Image:
[`rgb_camera_frame.jpg`](live_ik_preflight_after_reposition/rgb_camera_frame.jpg).

This is still not movement authorization: camera/body extrinsics, palm contact
frames, collision geometry, and arm trajectories have not been validated. Do
not dispatch an approach based only on this IK gate.

This preflight is not a B0–B4 result, physical palm-error measurement, or proof
of FoundationPose accuracy. See
[the detailed IK retest](IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md).

## Superseding live action update — 23/10/2026

After the operator confirmed the workspace/box/E-stop conditions, the arm
controller was engaged and one live two-arm `box_grip_ik` pre-grasp action was
run with 90 mm clearance and a configured 2.0 s target duration. The backend
reported `ok=true, aborted=false`; post-command joint feedback changed to the
IK targets. No hand-close or lift was issued. The detector side channel was
still at confidence 0 with 3374 misses, and no post-motion image-based palm
error was measured, so this is not yet a validated approach success or a
B0–B4 result. Detailed command/feedback record:
[`ARM_PREGRASP_APPROACH_001_2026-10-23.md`](ARM_PREGRASP_APPROACH_001_2026-10-23.md).
The operator subsequently confirmed both arms visually stopped in front of
the box and later measured surface gaps of 13 mm (left) and 10 mm
(right) with a ruler, which the operator confirmed were accurate. This is not
a 3-D palm error, and no post-motion image was saved. A later 10-snapshot pose-only hold sample
showed camera-frame peak-to-peak ranges of 1.018 mm (X), 0.492 mm (Y), and
1.158 mm (Z); the arm controller was already released, so no joint hold data
were available. Raw log:
[`post_approach_pose_hold_001.csv`](post_approach_pose_hold_001.csv).

## Repeat attempt 002

After the operator returned the arms to the starting posture, confirmed the
workspace/box/E-stop conditions, and the controller was re-engaged, a guarded
IK attempt was made. It was rejected before target dispatch: left `29 mm /`
`38.1°` (gates `25 mm / 36°`), right `24 mm / 37.2°` (same gates). No new arm
movement occurred. See
[`ARM_PREGRASP_APPROACH_002_2026-10-23.md`](ARM_PREGRASP_APPROACH_002_2026-10-23.md).

## Retry at the operator's request — attempt 003

With the same gates, the next solve again rejected before target dispatch:
left `26 mm / 38.6°`; right was not rejected. No robot movement occurred.
The pre-run pose was tracking with confidence `0.7076`, but the detector bbox
reached normalized image bottom `0.9938`. See
[`ARM_PREGRASP_APPROACH_003_2026-10-23.md`](ARM_PREGRASP_APPROACH_003_2026-10-23.md).

## Reframed retry — attempt 004

After the operator requested another run, a fresh RGB snapshot showed more of
the carton in-frame. A guarded IK attempt still rejected left orientation at
`37.7°` (36° gate), despite a `24 mm` position residual (25 mm gate). No joint
target was sent. Afterward the tracker reported 22 detector misses and no
bbox, so stop dispatch attempts until the object/frame orientation issue is
resolved. Details and snapshot:
[`ARM_PREGRASP_APPROACH_004_2026-10-23.md`](ARM_PREGRASP_APPROACH_004_2026-10-23.md).
