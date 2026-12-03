# G1 occlusion/recovery pilot 002 — 2026-10-20

Status: completed read-only tracking experiment with manual occluder. No
body, arm or hand command was sent, and no post-reacquisition guard was
implemented or evaluated in this trial.

## Recording and event quality

- Bag: `rosbag/`, 302.04 s, 103,330 messages, approximately 2.6 GiB.
  It contains 1,774 RGB/depth frames, 601 FoundationPose statuses, 568 pose
  messages, 1,774 AprilTag statuses, 15 phase-marker messages, TF/odometry,
  velocity/mux/safety streams and CameraInfo.
- Chat-confirmed markers, by bag record time: baseline clear at
  `1792488637.686 s`; strong occlusion at `1792488766.484 s`; occluder
  removed at `1792488862.163 s`. These markers were sent **after** the
  operator's physical actions and are not hardware synchronized.
- The objective streams show the lag is material: the longest FoundationPose
  invalid interval began at `1792488726.515 s` and ended at the next valid
  status at `1792488857.858 s` (131.34 s). That valid transition is about
  4.30 s **before** the chat-confirmed removal marker. Consequently, the
  apparent 0.285 s "recovery after marker" in the JSON is not a physical
  recovery-latency measurement and must not be used as such.
- AprilTag was `TAG_NOT_FOUND` for one contiguous 21.83 s interval, from
  `1792488732.261 s` until next valid at `1792488754.092 s`. Overall, 1,644
  reference statuses were `OK` and 130 were `TAG_NOT_FOUND`.

## Source-time pose comparison

`source_time_analysis/source_time_pairs.csv` matched 490 FoundationPose valid
poses to the **exact same RGB source timestamp** in the AprilTag reference;
none exceeded the frozen 33 ms source-skew threshold. The corrected analysis
files also include `status_timeline.csv` and `reference_status_timeline.csv`.

| Chat-marker phase | Matched frames | Mean / p95 translation | Mean / p95 task-aware rotation |
|---|---:|---:|---:|
| Before strong-occlusion marker | 294 | 8.35 / 9.36 mm | 1.20 / 1.32° |
| Between strong/removal markers | 21 | 7.72 / 8.65 mm | 1.82 / 2.00° |
| After removal marker | 175 | 8.99 / 9.96 mm | 1.61 / 1.93° |

These phase labels are based on source time relative to chat markers, not
precise physical-cover timestamps. The session shows an **observed correct
recovery** relative to the same-camera fiducial; it contrasts with the earlier
false-recovery case but does not establish recovery frequency or guard benefit.
The target's reference centre shifted by approximately 16.37 mm between
the selected valid-reference windows `[1792488690, 1792488720]` and
`[1792488870, 1792488900]` seconds while odometry changed less than
0.82 mm. The cause is not established (target/marker movement or measurement
change), so a fixed-object temporal-consistency test cannot be scored cleanly
from this trial.

## Timing and safety observations

- RGB source timestamp → FoundationPose pose bag-record time: mean 606.85 ms,
  median 577.60 ms, p95 690.20 ms, maximum 8,447.39 ms. This again exceeds
  the pilot contract's 200 ms maximum pose age at a command; no command was
  issued, so controller decision age was not measured.
- During the occlusion, supervisor `last_error` became
  `reset timed out waiting for the worker to re-register; publishing tracked
  pose again`. The system later tracked with low same-camera disagreement,
  but the error string persisted after stop in `warm_idle`. Investigate the
  reset lifecycle and stale-error semantics before any readiness test.
- `motion_safety_summary.json`: all 6,041 recorded `/cmd_vel_safe` samples
  were exactly zero; maximum `/odom` displacement from its first reading was
  0.82 mm (odometry is not an independent motion instrument).
- End state: `model_state=warm`, `session_state=warm_idle`, `pose_valid=false`.

## Paper claim boundary

This is one development/pilot trial only. AprilTag and FoundationPose share
the D435i. There was no independent pose ground truth, no robot motion, no
readiness authorization, no two-arm approach, and no test of a new guard.
Do not use frame counts as independent trial counts or claim accurate
recovery latency from the delayed chat event markers.
