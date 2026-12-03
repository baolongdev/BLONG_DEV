# G1 paper test handoff — 2026-10-20

Two read-only pilot trials were completed today after a failed-visibility
camera preflight. No robot/body/arm/hand movement was commanded. The active
FoundationPose session was stopped; final service state was `warm_idle` with
`pose_valid=false`. The read-only AprilTag reference node started for these
tests was also stopped after recording.

## Light export and raw evidence

- Lightweight package: `exports/g1_paper_pilot_addendum_2026-10-20.tar.gz` (derived
  CSV/JSON, trial reports, snapshots, scripts, configs, no raw bags).
- One-row-per-trial table:
  `experiment_data_g1_2026-10-20/TRIAL_SUMMARY_2026-10-20.csv`.
- Static raw bag:
  `experiment_data_g1_2026-10-20/pilot_static_006_2026-10-20/rosbag/`.
- Recovery raw bag:
  `experiment_data_g1_2026-10-20/pilot_recovery_002_2026-10-20/rosbag/`.
- Both trial directories contain `TRIAL.md`, source-time pair CSV, status
  timelines, JSON summaries, motion-safety audit and SHA-256 manifest.

## What these new tests show

| Trial | Result | Claim boundary |
|---|---|---|
| Static 006 | 121 exact source-frame pairs; mean 8.01 mm / 1.34° same-camera disagreement; FoundationPose source-to-bag-record mean 608.58 ms, p95 710.50 ms | One layout, correlated frames, no independent ground truth; age exceeds 200 ms command-age contract |
| Recovery 002 | 490 exact source-frame pairs; after delayed removal marker, 175 pairs at 8.99 mm / 1.61° mean disagreement; longest FP invalid interval 131.34 s | One correct-recovery case, but late chat markers and approximately 16.37 mm reference shift prevent a defensible physical-recovery latency estimate |

The original 2026-09-25 recovery trial remains a distinct false-reacquisition
case. One false and one correct recovery are useful qualitative contrasts, not
an estimate of failure rate or evidence that a new guard works. No guard was
deployed in today's trials. Both use the same onboard D435i for FoundationPose
and the AprilTag reference.

## Important live-system observation

During recovery 002, the FoundationPose supervisor reported
`reset timed out waiting for the worker to re-register; publishing tracked
pose again`. It later tracked and gave low same-camera disagreement, but the
error string persisted into `warm_idle`. Investigate lifecycle/error semantics
before basing a readiness decision on this status. The camera-only source-to-
subscriber callback latency was approximately 103 ms; the extra delay to
FoundationPose pose receipt is substantial and must be profiled/enforced at
the controller boundary before any physical approach.

## Next experiment gate

1. Fix/instrument the pose-age path and lifecycle warning; implement the
   reacquisition guard in shadow mode, not arm-control mode.
2. Repeat manual occlusion with a local hardware/button/timer event marker
   tied to the physical occluder, keep tag visible if possible, immobilize
   the target, and record operator intervention. Use multiple independent
   trials and hold out evaluation trials after freezing the guard.
3. Calibrate camera-to-body and the physical palm measurement system before
   stance/active-view actions or any bimanual approach. Preserve all failures
   and rejections as trial rows.
