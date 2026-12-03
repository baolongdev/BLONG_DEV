# Live two-arm pre-grasp approach — 2026-10-23

## Outcome

One live `box_grip_ik` action was run after the operator confirmed the arm
workspace was clear, the box was stable, and they were at the E-stop. The
joint controller engaged successfully, then the backend solved the current
FoundationPose and sent one two-arm target with a configured 2.0 s motion
duration. The controller reported `goto_targets: ok=true, aborted=false`, and
the script finished. This was an open-hand pre-grasp target with the configured
90 mm clearance; no hand-close, grasp, lift, or base-motion command was sent.

This is evidence that one live command was accepted/executed by the joint
controller, **not** a measured physical hand-to-target error or a validated
grasp success. No independent image measurement of both palms relative to the
box was taken after motion. Do not count it as a B0–B4 trial without those
measurements and the trial's full condition metadata.

## Operator visual check

After the motion, the operator confirmed in chat that both arms had stopped in
front of the box. Record this as **operator-observed pre-grasp completion**.
No post-motion image/video was saved, and 3-D palm-to-target position and
orientation errors remain unknown. This does not establish grasp success.

The operator measured the visible palm/gripper-to-box gaps with a ruler and
confirmed the readings were accurate: left `13 mm`, right `10 mm`. Record
these as the operator's one-dimensional surface-gap measurements, not as 3-D
palm-to-target errors. They are not directly comparable to the solver's 90 mm
offset, defined from its modeled palm reference point to the box face rather
than from the physical palm surface. A post-motion image and validated
palm/contact geometry are still needed to interpret the difference. Local
report-entry time: 2026-10-23 14:43 China Standard Time.

## Post-approach pose-only hold sample

I collected 10 FoundationPose API snapshots over about 12 seconds without
sending robot commands. The hand controller was already released
(`engaged=false`, `last_op=release`), so joint feedback was unavailable during
this sample. Camera-frame coordinate ranges across the 10 snapshots were:
`X=1.018 mm`, `Y=0.492 mm`, `Z=1.158 mm` peak-to-peak. All reported
`tracking_state=tracking`; detector miss count peaked at 2 and returned to 0.
These are short-window tracker repeatability numbers in camera coordinates,
not pose accuracy against independent ground truth. Host sample timestamps
are logged; source camera timestamps were not exposed by this API.

Raw samples: [`post_approach_pose_hold_001.csv`](post_approach_pose_hold_001.csv).

## State and perception at execution

- Local time: approximately 2026-10-23 14:38 China Standard Time.
- FSM: `500` (`walk/ready`), `fsm_ok=true`.
- Joint control: engaged; feedback available for all 14 arm joints and waist.
- FoundationPose API immediately before run: `running=true`,
  `tracking_state=tracking`, `pose_seq=7809`, position
  `[0.025037, 0.094480, 0.525308] m` in the camera-process pose frame.
- Detector side channel at that snapshot: `yolo_detected=false`, confidence
  `0.0`, miss count `3374`. The tracker still reported `tracking`; this weakens
  the acquisition evidence and must be disclosed.
- Locomotion/Nav2 was not commanded. Its status indicated Nav2 mode enabled;
  base velocity remained zero.

The exact FoundationPose sequence consumed inside the script solve was not
logged, and no source-to-command timestamp was captured. Treat pose sequence
7809 as the pre-run snapshot, not a guaranteed exact command input.

## Joint target and post-command feedback

Values are radians. `Target` is the IK target retained by the joint controller;
`Measured` is the latest read-only feedback sampled after the script finished
and one additional second of settling. These are joint-space values, not
Cartesian palm errors.

| Joint ID | Joint | Target | Measured after command |
|---:|---|---:|---:|
| 15 | LeftShoulderPitch | -0.44338 | -0.38662 |
| 16 | LeftShoulderRoll | 0.42311 | 0.38652 |
| 17 | LeftShoulderYaw | -0.15082 | -0.15859 |
| 18 | LeftElbow | 0.98689 | 1.01892 |
| 19 | LeftWristRoll | -0.54968 | -0.54718 |
| 20 | LeftWristPitch | 0.07135 | 0.09885 |
| 21 | LeftWristYaw | 0.00000 | 0.00160 |
| 22 | RightShoulderPitch | -0.23005 | -0.19337 |
| 23 | RightShoulderRoll | -0.47020 | -0.43823 |
| 24 | RightShoulderYaw | 0.03523 | 0.05245 |
| 25 | RightElbow | 0.63364 | 0.66062 |
| 26 | RightWristRoll | 0.50795 | 0.50057 |
| 27 | RightWristPitch | 0.06338 | 0.08706 |
| 28 | RightWristYaw | 0.00000 | 0.00170 |

## Still needed for a paper-quality result

1. Capture the post-approach camera image and independently estimate both
   palm-to-pre-grasp errors (including measurement uncertainty).
2. Log the exact FoundationPose source timestamp/sequence used by the IK solve,
   command timestamp, and per-stage runtime on a repeat.
3. Record trial condition, authorize decision, both-arm completion criterion,
   intervention/failure fields, and whether both hands visibly reached the
   defined pre-grasp region.
4. Keep this run separate from the held-out evaluation if its outcome is used
   to adjust the controller or thresholds.
