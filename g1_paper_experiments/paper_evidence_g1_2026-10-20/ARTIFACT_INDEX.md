# Source artifact index

All paths are relative to `/home/unitree/ACLAB_DEV/BLONG_DEV/g1_paper_experiments`.

## Experimental contract

- `experiment_contract_g1_2026-09-25/OUTCOME_LOCK.yaml`
- `experiment_contract_g1_2026-09-25/METHOD_SPEC.md`
- `experiment_contract_g1_2026-09-25/DATA_DICTIONARY.md`
- `experiment_contract_g1_2026-09-25/RESULTS_TRACKER.md`
- `experiment_contract_g1_2026-09-25/reference_setup/reference_tag_box_front.yaml`
- `experiment_contract_g1_2026-09-25/reference_setup/MEASUREMENTS_2026-09-25.yaml`
- `experiment_contract_g1_2026-09-25/reference_setup/VALIDATION_2026-09-25.md`
- Archive: `exports/experiment_contract_g1_2026-09-25.tar.gz`
- Archive SHA-256: `6a6279832cda8b3ec3d39c9e3aa3df5b49d4b5b6c75848c22032394d025dbd43`

## Static trials

Each directory below contains the `.db3` bag, `metadata.yaml`, `TRIAL.md`,
`analysis_summary.json`, `paired_pose_samples.csv` and `SHA256SUMS`.

- `experiment_data_g1_2026-09-25/pilot_static_001_2026-09-25/`
- `experiment_data_g1_2026-09-25/pilot_static_002_2026-09-25/`
- `experiment_data_g1_2026-09-25/pilot_static_003_2026-09-25/`
- `experiment_data_g1_2026-09-25/pilot_static_004_2026-09-25/`
- `experiment_data_g1_2026-09-25/pilot_static_005_2026-09-25/`
- Cross-trial comparison:
  `experiment_data_g1_2026-09-25/PILOT_STATIC_COMPARISON.md`

## Recovery trial

- Directory: `experiment_data_g1_2026-09-25/pilot_recovery_001_2026-09-25/`
- Raw bag: `pilot_recovery_001_2026-09-25_0.db3`
- Phase summary: `phase_summary.json`
- Paired phase samples: `phase_pose_samples.csv`
- Trial manifest: `TRIAL.md`
- Post-restart check: `POST_RESTART_RECHECK.md`
- Integrity manifest: `SHA256SUMS`
- Excluded failed recorder start:
  `experiment_data_g1_2026-09-25/pilot_recovery_001_failed_start_2026-09-25/`

## Analysis code

- `experiment_contract_g1_2026-09-25/analysis/analyze_static_pair.py`
- `experiment_contract_g1_2026-09-25/analysis/analyze_recovery_trial.py`
- `paper_evidence_g1_2026-10-20/analyze_source_time.py`: corrected
  source-frame pairing; its `source_time_reanalysis/` CSV/JSON supersede the
  receive-time pose-error values in the original trial exports.
- `paper_evidence_g1_2026-10-20/PILOT_REVIEW_HANDOFF.md`: paper-review summary.
- `paper_evidence_g1_2026-10-20/PALM_ENDPOINT_MEASUREMENT_PLAN.md`: proposal
  for future physical two-hand measurement, not collected data.
- `exports/pilot_review_g1_2026-10-20.tar.gz`: lightweight review bundle without bags.

## Session-level handoff

- `SESSION_HANDOFF_2026-09-25.md`
- `TEST_SESSION_HANDOFF_2026-10-20.md`

## Integrity status

On 2026-10-20, `sha256sum -c` passed for every file listed in the five static
trial manifests and the completed recovery-trial manifest.

