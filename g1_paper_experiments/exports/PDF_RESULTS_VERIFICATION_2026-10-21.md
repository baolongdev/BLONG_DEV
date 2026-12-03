# Verification note for the working paper PDF

Source: `IEEE-conference-template-062824 (2).pdf` (8 pages). Edited copy: `IEEE-conference-template-062824_verified_pilot_draft.pdf`. The original PDF was not changed.

The draft inserts **measured** FoundationPose worker timing from `report_evidence_2026-10-21/source/live_runtime_check_2026-10-21/foundationpose_runtime_summary.json`: 31 correlated samples from one stationary arrangement; cycle compute 431.04 ms median / 590.51 ms nearest-rank p95; YOLO inference 73.00 / 122.83 ms; tracking inference 300.37 / 455.67 ms. These are not complete decision-cycle or command-age measurements.

The operator subsequently supplied exact aggregate completed/trial counts for B0–B4 and confirmed that every listed trial was automatically authorized and physically attempted. The abstract, Table III and Section V-B now carry those operator-provided aggregates, with visual two-hand pre-grasp completion as the success criterion. The arithmetic and provenance are in `OPERATOR_AGGREGATE_B0_B4_2026-10-21.md`. The raw per-trial records have not been audited here, and acquisition time remains `N/A`. No endpoint-error number, confidence interval, held-out uncertainty coverage, ablation result, or physical Fig. 3 sequence was inferred or fabricated.

The original PDF's other bracketed evaluation prompts remain visible. They require trial-level evidence and are not reportable results in this draft. To complete Table III, bring the B0–B4 trial ledger and matching logs/video into the workspace, including rejected and failed trials, method labels, authorization, attempted approach, completion, and acquisition time for each trial. Then compute percentages and intervals from those records and revise the paper consistently.
