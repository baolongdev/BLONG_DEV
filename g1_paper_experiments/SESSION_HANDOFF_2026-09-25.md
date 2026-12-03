# G1 box-pose experiment handoff — 2026-09-25

> 2026-10-20 reanalysis note: the values below are historical receive-time
> pilot summaries. FoundationPose actually carries the RGB source timestamp
> in `diagnostic.rgb_source_frame_id`. Use
> `paper_evidence_g1_2026-10-20/PILOT_REVIEW_HANDOFF.md` and its source-time
> CSV/JSON for corrected pilot pose disagreements. The 2026-09-25 end-state
> record remains unchanged.

## End-of-session state

- Robot motion was never commanded during this session.
- `/cmd_vel_safe` was zero at the final check.
- FoundationPose worker PID: `211980`.
- FoundationPose: `model_state=warm`, `session_state=warm_idle`,
  `pose_valid=false`, `last_error=""`.
- `tracking_state`, confidence and IoU fields in the idle heartbeat can retain
  values from the last session; do not treat those stale fields as live pose.
- The box was unoccluded at the final visual check. Revalidate its pose at the
  next session if the box, robot, camera or table has moved.

## Locked physical reference

- Camera: onboard RealSense D435i.
- AprilTag: `tag36h11`, ID 0.
- Tag size: 130 mm outer black-square edge.
- Box: 355 x 235 x 145 mm.
- Tag placement: user-confirmed centred and edge-aligned on the 355 x 145 mm face.
- Reference scope: same-camera algorithmically independent reference; not
  independent-sensor ground truth.

## Data collected

Raw experiment data are under `experiment_data_g1_2026-09-25/` and occupy
approximately 2.1 GiB. Every completed trial directory contains a ROS bag,
metadata, derived CSV/JSON, a human-readable manifest and SHA-256 hashes.

| Trial | Condition | Main result |
|---|---|---|
| `pilot_static_001` | clear static view | 69 pairs; mean 8.84 mm, 0.63 deg |
| `pilot_static_002` | image-boundary failure | 11 pairs; mean 88.43 mm, 87.51 deg; retained as degraded case |
| `pilot_static_003` | restored front/top view | 70 pairs; mean 8.98 mm, 1.66 deg; stable |
| `pilot_static_004` | 26.49 deg oblique view | 71 pairs; mean 8.22 mm, 0.94 deg; stable despite IoU 0.523 |
| `pilot_static_005` | right-side partial occlusion | 71 pairs; mean 11.03 mm, 1.03 deg; YOLO missed 27/38 while tracker stayed valid |
| `pilot_recovery_001` | baseline -> strong occlusion -> removal | 29.28 s invalid; reported stable recovery after 4.25 s, but recovered pose remained wrong by 81.16 mm and 88.28 deg |
| post-restart recheck | clear live comparison | 35 pairs; mean 7.80 mm, 0.96 deg; pose correct after clean restart/register |

The initial PTY recorder attempt is stored separately as
`pilot_recovery_001_failed_start_2026-09-25/`, explicitly marked excluded, and
must not be included in analysis.

## What the current evidence supports

- The RealSense, AprilTag reference, FoundationPose and rosbag pipeline work.
- Clear and oblique views can give approximately 8--11 mm centre disagreement
  and approximately 0.6--1.7 deg rotation disagreement in these pilots.
- Detector confidence or IoU alone is not a calibrated error predictor.
- Mild static occlusion can produce detector misses while temporal tracking
  remains accurate.
- Strong occlusion can lead to a false reacquisition: lifecycle status returns
  to `tracking/pose_valid` while physical pose remains grossly wrong.

These observations are pilot evidence only. They do not establish calibrated
uncertainty, statistical superiority, independent ground truth, bimanual
approach success, or grasp/lift reliability.

## Known issues to fix before physical approach

1. Quarantine every reacquired pose; keep readiness false until world/body-frame
   consistency and task-space palm-target consistency pass for several frames.
2. Reject large jumps relative to the last trusted object pose, accounting for
   measured robot/camera motion and declared box symmetries.
3. Clear or label stale health fields when the session is `warm_idle`.
4. Repair the stop lifecycle path that once required a worker restart after the
   recovery trial.
5. Publish the RGB source timestamp in FoundationPose pose output; current
   offline pairing uses rosbag receive time.

## Next-session order

1. Confirm `/cmd_vel_safe` is zero and FoundationPose is `warm_idle`.
2. Capture one RGB frame and 20--30 AprilTag samples to verify the scene.
3. Implement and unit-test the reacquisition/readiness guard.
4. Repeat the same baseline -> strong occlusion -> removal protocol at least
   five times; verify wrong reacquisitions stay not-ready.
5. Repeat distance, positive/negative view-angle and occlusion conditions.
6. Only after the guard passes, test a controlled body adjustment.
7. Do not run arm approach/grasp until readiness, joint limits, collision
   checking and an emergency-stop procedure are verified.

## Key paths

- Experiment contract: `experiment_contract_g1_2026-09-25/`
- Contract archive: `exports/experiment_contract_g1_2026-09-25.tar.gz`
- Contract archive SHA-256:
  `6a6279832cda8b3ec3d39c9e3aa3df5b49d4b5b6c75848c22032394d025dbd43`
- Raw and derived data: `experiment_data_g1_2026-09-25/`
- Static comparison: `experiment_data_g1_2026-09-25/PILOT_STATIC_COMPARISON.md`
- Recovery summary:
  `experiment_data_g1_2026-09-25/pilot_recovery_001_2026-09-25/phase_summary.json`
- Post-restart check:
  `experiment_data_g1_2026-09-25/pilot_recovery_001_2026-09-25/POST_RESTART_RECHECK.md`
