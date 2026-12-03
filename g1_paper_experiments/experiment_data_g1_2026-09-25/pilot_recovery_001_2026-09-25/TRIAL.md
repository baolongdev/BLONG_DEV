# pilot_recovery_001

- Date: 2026-09-25
- Protocol: unoccluded baseline -> strong manual occlusion -> occluder removal
- Robot motion commanded: no
- Box motion commanded: no
- Tag instruction: remain visible; transient tag loss occurred during hand motion
- Recording duration: 68.909 s
- Bag size: 877.8 MiB
- RGB / depth messages: 405 / 405
- FoundationPose status messages: 136
- FoundationPose pose messages: 158 total
- AprilTag status messages: 405; 381 OK and 24 tag-not-found
- Phase-event messages: 35
- Human timing: chat-directed and DDS-marked, not hardware-synchronized

## Phase result

| Phase | Paired poses | Pose-valid status | Mean / p95 centre error | Mean / p95 rotation error |
|---|---:|---:|---:|---:|
| Baseline | 105 | 62 true, 1 false | 9.36 / 9.77 mm | 0.98 / 1.15 deg |
| Strong occlusion | 1 | 1 true, 50 false | 106.19 / 106.19 mm | 2.76 / 2.76 deg |
| After removal | 28 | 15 true, 7 false | 81.16 / 83.71 mm | 88.28 / 88.78 deg |

- Integrated pose-valid / invalid time: 39.35 / 29.28 s.
- Reported stable `pose_valid=true` latency after the recovery marker: 4.25 s.
- The recovered pose was physically wrong despite `tracking`/`pose_valid=true`.

This trial exposes a false-recovery failure mode: lifecycle recovery cannot be
used as readiness evidence without task-space consistency checks. The result is
a same-camera AprilTag comparison, not independent-sensor ground truth. Human
occluder motion can lead or lag the first DDS phase marker by roughly a few
seconds, so transition timing is pilot-quality only.

## Post-trial lifecycle note

Two normal `stop` commands invalidated public pose output but the worker kept
processing and remained in `session_state=starting`. The perception worker was
restarted (PID changed from 2322 to 211980) and returned cleanly to
`model_state=warm`, `session_state=warm_idle`, `pose_valid=false`, with no
reported error. No robot command was issued.
