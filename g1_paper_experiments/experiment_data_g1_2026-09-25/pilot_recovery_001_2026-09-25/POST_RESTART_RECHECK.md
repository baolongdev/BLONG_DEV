# Post-restart live recheck

- Date: 2026-09-25
- Operation: read-only live comparison; no rosbag and no robot command
- Scene: unoccluded box, tag visible
- FoundationPose worker PID: 211980
- FoundationPose state at sample time: tracking, registration accepted
- FoundationPose samples: 35
- AprilTag reference samples: 54
- Paired samples: 35
- Mean pairing gap: 44.40 ms
- Mean / maximum centre error: 7.80 / 8.61 mm
- Mean / maximum symmetry-aware rotation error: 0.96 / 1.18 deg
- Last tag reprojection error: 0.078 px
- Last minimum tag edge: 91.78 px
- `/cmd_vel_selected`: all zero in sampled message
- `/cmd_vel_safe`: all zero in sampled message

The current pose after a clean worker restart agrees with the fiducial again.
This does not repair the false-recovery behavior observed in the original bag;
it shows that restarting and registering from the clear view cleared the wrong
hypothesis. After this check, a normal stop returned the service to
`model_state=warm`, `session_state=warm_idle`, `pose_valid=false`.
