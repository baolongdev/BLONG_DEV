# Pilot review handoff — 2026-10-20

This is the lightweight package requested for paper review. The archive
`exports/pilot_review_g1_2026-10-20.tar.gz` contains a snapshot of this directory, the frozen pilot
contract, and selected CSV/JSON/Markdown exports from the six completed trials.
It intentionally excludes raw `.db3` bags, images, weights and environments.

## Which numbers are authoritative?

Use `source_time_reanalysis/*/source_time_pairs.csv` and
`source_time_reanalysis/*/source_time_summary.json` for pilot pose disagreements.
They pair FoundationPose `diagnostic.rgb_source_frame_id` with the AprilTag
`source_timestamp_ns` under the frozen 33 ms rule. All 418 retained pairs
(285 static, 133 recovery) have **zero source-frame skew**. Eight static and
five recovery pose messages were not paired. The originally requested
`paired_pose_samples.csv`, `analysis_summary.json`, `phase_pose_samples.csv`
and `phase_summary.json` are included for audit but used receive-time pairing
up to 150 ms and are superseded for pose-error numbers.

`OUTCOME_LOCK.yaml` sets `task_symmetry_group: identity_only` because box-face
orientation matters to the grasp task. Accordingly, report raw/task-aware
rotation error as the main value. The D2 geometric-symmetry error is retained
as a separate diagnostic, not substituted for the task metric.

In the only occlusion-recovery trial, the 27 source-time-matched pose messages
from images captured after the removal phase marker all have
`diagnostic.pose_valid=true`; their mean disagreement is 81.22 mm and 179.44°
task-aware rotation (88.40° if geometric D2 symmetry is allowed). The
published status timeline reports return to stable valid state after 4.25 s.
At 26 of these pose bag-record times, the latest preceding status also reported
`pose_valid=true` (81.18 mm and 179.44° mean error); that status could be up
to 0.515 s old. Status messages and pose messages have different publication
rates; this is one observed failure case, **not** 27 independent false-ready
trials or proof that readiness authorized an arm command.

The source-to-pose bag-record lag in ordinary matched static frames was about
0.5–0.8 s, above the pilot contract's 200 ms maximum pose age at command.
The extreme recovery lag reached 9.0 s. These are receive-side observations,
not a measured controller authorization latency; they require a separate
end-to-end latency/pose-age check before any approach experiment.

## File map inside the archive

- `experiment_data_g1_2026-09-25/pilot_static_00{1..5}_2026-09-25/`:
  each contains `paired_pose_samples.csv` and `analysis_summary.json`.
- `experiment_data_g1_2026-09-25/pilot_recovery_001_2026-09-25/`:
  `phase_pose_samples.csv`, `phase_summary.json`, `POST_RESTART_RECHECK.md`.
- `paper_evidence_g1_2026-10-20/source_time_reanalysis/`:
  corrected pair CSV, per-trial JSON and status timeline for every trial.
- `experiment_contract_g1_2026-09-25/analysis/`:
  original static/recovery analysis scripts. The corrected analysis script is
  `paper_evidence_g1_2026-10-20/analyze_source_time.py`.
- `experiment_contract_g1_2026-09-25/OUTCOME_LOCK.yaml` and
  `reference_setup/`: frozen thresholds, tag transform and placement record.
- `PALM_ENDPOINT_MEASUREMENT_PLAN.md`: proposed physical two-hand endpoint
  measurement; this has **not** been performed.
- `robot_handoff/handoff_g1_alignment_2026-09-14/B_calibration_object/`: the sampled
  `camera_info_live.yaml`, calibration notes and exact cuboid `box.obj`.

## Scope and remaining evidence

The 130 mm tag is mounted on the 355 × 145 mm face of a 355 × 235 × 145 mm
box, centered and edge-aligned by operator confirmation. The tag and
FoundationPose share the onboard D435i: they are different algorithms, not
independent-sensor ground truth. The camera-to-body calibration is provisional.
No robot/body/arm movement, active sensing, approach, grasp or lift happened in
these pilots. These files can support system setup, descriptive pilot behavior
and a false-reacquisition case study, but not calibrated uncertainty, stance
benefit, active-sensing benefit or physical bimanual success.

Before a main experiment: validate reference accuracy, calibrate camera/body
and hand-marker/palm transforms, implement/test the reacquisition guard,
freeze main-v1 and collect disjoint calibration/evaluation sessions. Preserve
failure, rejection, timeout and operator-intervention trials.
