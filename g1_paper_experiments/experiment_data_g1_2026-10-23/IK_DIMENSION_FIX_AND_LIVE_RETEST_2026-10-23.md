# IK dimension correction and live dry-run retest — 2026-10-23

## Finding and correction

The persistent dashboard setting was `[0.36, 0.24, 0.15] m`. The Arm IK
solver defines local **Y** as the distance between the two grip points. The
FoundationPose CAD box frame and Arm IK frame differ by the documented 90°
Z-axis correction (`meshLocalSize()` swaps X/Y). For the confirmed physical
box dimensions 355×235×145 mm, the Arm IK frame therefore needs
`[X,Y,Z]=[0.235,0.355,0.145] m`, not `[0.36,0.24,0.15]`.

Updated the single persisted `boxTargetSizeM` section through the dashboard
state API (revision 7 → 8), and corrected the Vietnamese/English help text so
the UI explains the frame conversion and Y grip separation. No actuator or
motion path was invoked.

## Live FoundationPose + IMU + IK recomputation

At this check the FoundationPose worker was running with
`--rgb-transport compressed`. It was in `warm_idle`; I issued its `start`
command, waited for acquisition, and then solved against a fresh pose
and fresh lowstate IMU. Source pose sequence was 580, tracking was valid,
YOLO confidence 0.965, and IMU sample age was <1 ms at collection.

| Input/output | Value |
|---|---:|
| Box pose in current provisional robot-attached frame | `(0.656, −0.087, 0.784) m` |
| Box RPY | `(−0.088, 0.074, −0.262) rad` |
| Box size supplied to solver (corrected) | `(0.235, 0.355, 0.145) m` |
| Left palm target | `(0.723, 0.171, 0.761) m` |
| Left IK position residual / orientation residual | `307.6 mm / 27.14°` — rejected |
| Right palm target | `(0.589, −0.345, 0.808) m` |
| Right IK position residual / orientation residual | `197.6 mm / 20.87°` — rejected |

The corrected dimensions **did not make this live pose reachable**. The box is
still too far/poorly placed for this model pose; both arms fail the 25 mm
position gate. The camera/body extrinsic and hand contact frames are also still
provisional, so these remain model residuals, not measured physical palm error.
No joint targets were sent to the robot.

## Retest after the operator moved the box closer

The operator reported moving the box closer. I sampled the running
FoundationPose cache five times about one second apart and reran the same
open-grip IK calculation with the corrected `[0.235, 0.355, 0.145] m` box
dimensions. This was a read-only calculation; no arm, hand, base, or navigation
command was sent.

The tracker stayed in `tracking`; the transformed box position varied by at
most about 1.2 mm per coordinate over these five samples. Detector confidence
varied from 0.368 to 0.586, and one sample reported a single detector miss. This
is a stable short-window estimate, but not an independently validated or
high-confidence pose.

| Sample | FP sequence | Box position in provisional robot-attached frame (m) | Box RPY (rad) | Left position / orientation residual | Right position / orientation residual | Both accepted? |
|---:|---:|---|---|---:|---:|---|
| 1 | 2112 | `(0.4011, −0.0175, 0.8152)` | `(−3.0863, −0.0044, 3.0551)` | `39.56 mm / 140.91°` | `13.18 mm / 130.78°` | No |
| 2 | 2126 | `(0.4009, −0.0178, 0.8154)` | `(−3.0845, −0.0059, 3.0552)` | `39.50 mm / 140.99°` | `13.11 mm / 130.78°` | No |
| 3 | 2140 | `(0.4008, −0.0182, 0.8153)` | `(−3.0842, −0.0005, 3.0554)` | `39.47 mm / 140.71°` | `13.15 mm / 130.46°` | No |
| 4 | 2153 | `(0.4013, −0.0187, 0.8152)` | `(−3.0818, 0.0010, 3.0542)` | `40.39 mm / 140.64°` | `13.13 mm / 130.45°` | No |
| 5 | 2167 | `(0.4009, −0.0185, 0.8152)` | `(−3.0842, −0.0016, 3.0548)` | `39.65 mm / 140.75°` | `13.18 mm / 130.57°` | No |

The right-arm position residual is within the solver's 25 mm position gate, but
its orientation residual is far outside the 36° gate. The left arm fails both
gates. The consistently near-180° roll/yaw in the resolved box pose is a frame,
object-axis, or pose-ambiguity warning that needs inspection against the live
camera view and box/model axis convention; it is not justified to loosen IK
thresholds or apply an arbitrary 180° correction. The camera-to-body
calibration and physical palm/contact transforms remain unvalidated.

This retest does **not** establish physical approach success, FoundationPose
accuracy, or a B0–B4 paper result. It establishes only that moving the box
closer improved the right-side position residual, while the current orientation
mapping still rejects the bimanual approach.

## Frontend/backend rotation-sign correction and fresh live retest

Comparing the source implementations found a concrete mismatch: frontend
`foundationPoseWorld.js` / `CameraPanel.jsx` use an object-Z correction of
`−90°`, while backend `box_grip_ik.py` used `+90°`. I corrected the backend
constant to `−90°` and added a regression test locking it to that convention.
The test suite initially reported **3 passed** after this correction; a further
upright-symmetry regression test is described below.

After the operator confirmed the box was straight, I sampled five fresh live
poses and reran the same read-only IK computation with the corrected backend.
FoundationPose reported tracking and detection in all five samples; confidence
was `0.422–0.898`. Transformed position stayed near `(0.398, 0.009–0.010,
0.814–0.815) m`. The correction moved the resolved yaw from about `π` to about
`0`, but roll remained about `π`, so IK still rejects both arms.

| Sample | FP sequence | Box RPY (rad) | Left position / orientation residual | Right position / orientation residual | Both accepted? |
|---:|---:|---|---:|---:|---|
| 1 | 2604 | `(3.0918, −0.0077, −0.0139)` | `28.88 mm / 139.55°` | `14.73 mm / 132.33°` | No |
| 2 | 2617 | `(3.0875, −0.0073, −0.0200)` | `31.08 mm / 139.46°` | `14.21 mm / 132.03°` | No |
| 3 | 2631 | `(3.0939, −0.0050, −0.0135)` | `27.73 mm / 139.87°` | `14.83 mm / 132.56°` | No |
| 4 | 2645 | `(3.0944, −0.0056, −0.0144)` | `28.20 mm / 139.82°` | `14.90 mm / 132.57°` | No |
| 5 | 2659 | `(3.0875, −0.0092, −0.0206)` | `31.31 mm / 139.37°` | `14.15 mm / 131.88°` | No |

The right arm passes the 25 mm position gate only; the left also misses the
position gate, and both arms miss the 36° orientation gate. The backend/frontend
sign mismatch is fixed, but the remaining near-180° roll indicates another
unresolved mesh-axis or pose convention issue. Do not apply an arbitrary 180°
roll or loosen the gate without validating it against the mesh axes and a live
camera view. This is still a dry-run diagnostic, not a physical approach or a
B0–B4 result.

### Upright-box symmetry diagnostic (hypothesis only)

Because the operator confirmed the box is upright while the raw FoundationPose
branch puts model-local `+Z` almost exactly downward
(`dot(world_up, box_Z) = −0.9985`), I evaluated cuboid 180°-symmetric
orientation alternatives offline. This did not change code or robot state.
An upright-consistent branch (`local_X_180`, or equivalent `local_Y_180`)
makes the right IK pass (`13.9 mm`, `27.1°`) but leaves the left IK rejected
(`31.2 mm`, `40.4°`; gates are 25 mm and 36°). The raw branch rejects both.
This is consistent with a cuboid pose-symmetry ambiguity, but is not enough to
select an orientation for physical execution: the tagged face/model frame and
both physical palm transforms still need validation. No joint targets were
sent.

### Upright prior in the solver and workspace check

I added `_upright_cuboid_rpy()` to the live IK path. It resolves the cuboid's
180° ambiguity only when its 145 mm local-Z axis points downward, choosing the
equivalent half-turn about local Y so the box is upright and the local-Y tagged
face normal is preserved. A regression test checks both properties. Backend
tests now report **4 passed**.

The full live solve at the current box position (`x≈0.40 m` in the provisional
robot-attached frame, default 90 mm pregrasp clearance) now correctly returns
`ok=false`: right passes (`13.6 mm`, `26.9°`), left fails (`32.3 mm`, `40.5°`).
No joints were dispatched. I also swept the estimated forward position in the
IK model while holding the current Y, Z, orientation and 90 mm clearance fixed.
At `x=0.35 m`, the model predicted both sides pass (left `14.1 mm / 31.3°`,
right `9.4 mm / 20.8°`); at `x=0.40 m`, the left fails. This is a model-only
placement sensitivity result, not a verified safe physical placement: camera
extrinsics, collision geometry, and arm trajectories are not validated. Do not
move the robot based on this sweep alone.

## Live retest after the operator moved the box closer

The new live pose moved to approximately `(0.338, −0.008, 0.809) m` in the
provisional robot-attached frame. With the upright cuboid prior and the default
90 mm pregrasp clearance, five consecutive read-only IK samples passed for both
arms:

| FP sequence | Left position / orientation residual | Right position / orientation residual | Both pass? |
|---:|---:|---:|---|
| 4475 | `13.10 mm / 29.24°` | `9.89 mm / 19.30°` | Yes |
| 4486 | `13.20 mm / 29.50°` | `9.78 mm / 19.08°` | Yes |
| 4498 | `13.08 mm / 29.34°` | `9.85 mm / 19.15°` | Yes |
| 4510 | `13.07 mm / 29.28°` | `9.86 mm / 19.22°` | Yes |
| 4523 | `12.96 mm / 29.11°` | `9.91 mm / 19.48°` | Yes |

The current backend `solve()` also returned `ok=true` with 12 joint targets.
Those targets were **not sent** to the robot. FoundationPose status at the end
still had `pose_valid=true`, `pose_age_ms=0`, `health_fail_count=0`, projected
visible fraction `0.842`, depth coverage `0.977`, and CAD IoU `0.803`; however,
the detector reported no current detection (`yolo_confidence=0`, miss count
260). Thus this is a conditional IK readiness result, not a physical arm
approach. Before dispatch, verify a current visual frame, arm path/collision
clearance, actual joint feedback, calibrated camera/body transform, and palm
contact frames. No B0–B4 physical result has been collected yet.

After the most recent reposition, the live pose remained consistent at
`(0.3385, −0.0078, 0.8091) m`; the direct solver returned both gates pass:
left `13.06 mm / 29.30°`, right `9.88 mm / 19.28°` (sequence 5020). The fresh
RGB frame was captured at source time `1792736759.733837366` (frame ID
`1792736759733837271`) and saved as
[`rgb_camera_frame.jpg`](live_ik_preflight_after_reposition/rgb_camera_frame.jpg).
Visual review shows the box fills the lower part of the image and its near/tag
side is clipped at the bottom edge. At the matching status snapshot the tracker
still passed CAD/depth health, but the detector had missed 575 frames with
confidence 0 (607 by the subsequent IK sample). The view therefore does not
support a fresh detector acquisition;
the successful IK remains conditional on the model tracker pose. No physical
arm command was sent.

## Tests

- Dashboard backend `tests/test_box_grip_ik.py`: **4 passed** after adding
  frontend/backend rotation-sign and upright-cuboid symmetry regression tests.
- Frontend `armIk.test.js`: **23 passed** after the correction. A production UI
  build completed successfully and the updated help text is present in the
  served static bundle. It reported three existing lint
  warnings in `Nav2ControllerPanel.jsx`, `Nav2Map2D.jsx`, and `XiaozhiPage.jsx`;
  none is in the edited IK/help-text files.

## Safe next step

Do not loosen IK acceptance tolerances to force a pass. The next check needs a
stable, supported box closer and centered in front of G1, with camera/head pose
unchanged; then record a new pose and repeat this read-only IK gate. Do not
attempt a physical arm approach from the current rejected result. Even a later
IK pass will still need calibrated transforms, collision/path checking, and
separate operator-confirmed supervised motion commissioning.
