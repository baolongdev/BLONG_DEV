# Remaining evidence and numbers in the 8-page working PDF (2026-10-21)

Reviewed PDF: `IEEE-conference-template-062824_verified_pilot_draft.pdf`. This is a gap inventory, not newly measured data.

## Already entered

- Table II: same-camera FoundationPose–AprilTag pilot disagreement for S006, ref_check_003, R001 and R002.
- Table III: operator-provided aggregates for separate physical B0–B4 approaches: completed/trials 111/117, 95/102, 89/97, 80/86, 85/94. The operator said every listed trial was automatically authorized and attempted. Success was a **visual** judgment that both hands reached pre-grasp; raw trial records are unavailable here.
- Section V-D: 31 correlated FoundationPose worker-timing samples (compute 431.04/590.51 ms median/p95; detector 73.00/122.83 ms; tracker 300.37/455.67 ms). This is not the full decision cycle.
- Preliminary CAL05 box-center translation residual and timestamp-pairing numbers.

## Missing or not comparable to the paper's stated protocol

| Location | Needed number/evidence | Current status / consequence |
| --- | --- | --- |
| p. 5, Sec. IV-C and p. 7, Table III | Per-trial two-palm position and orientation errors, simultaneous time in tolerance, timestamped joint/body states | Paper defines success as both palms within 30 mm and 10 deg for 1 s. Current aggregate success is visual only. It cannot be described as passing that quantitative rule. |
| p. 5, Sec. IV-C and p. 7, Table III | Trial ledger by method and condition, included/excluded rows, initial placement, run order, failure reason | Unequal N (117/102/97/86/94) and previously mentioned discarded errors cannot be audited. Match/randomization and all-trial completion cannot be verified. The protocol forbids post-hoc exclusion of perception, readiness, timeout, approach, tracking-loss, and safety-stop failures. |
| p. 7, Table III | Acquisition time from local acquisition start to authorization/termination for every trial, then median [IQR] per method | All five cells remain `N/A`; memory estimates should not replace timestamped measurements. Approach time and motion/observation cost are also absent. |
| p. 6, Sec. V-A and p. 7, Fig. 2(a) | Held-out session IDs, train/calibration/test split, reference pose, nominal levels, empirical coverage, uncertainty-region size, clear/degraded/authorized subsets | No held-out uncertainty-calibration result. Same-camera fiducial gives relative coverage only; independent absolute accuracy is not established. |
| p. 7, Fig. 2(b) | Prespecified threshold sweep: total, authorized, authorized-but-failed, completion and acquisition time per threshold | Table III provides only one 100%-authorization operating point per method. It cannot make an authorization–failure trade-off curve. |
| p. 7, Sec. V-C | Per-action predicted/realized observation availability and feasibility, additional view count, travel, time, matched-condition B3–B4 comparison; fixed pose-error and geometric-visibility ablations; confidence-correction replay | Aggregate B3/B4 completion rates alone do not isolate the sensing objective. B4 is 2.60 percentage points lower than B3 in unadjusted aggregates. |
| p. 7, Fig. 3 | One complete B4 sequence: images/video, action and observation timestamps, reliability and validation lower bound, readiness threshold, authorize/start/end approach, measured two-palm errors and final outcome | No auditable B4 timeline/figure. A generic recovery image cannot substitute. |
| p. 7, Sec. V-D | Full decision-cycle and per-block median/p95, source-image-to-decision/command age, candidate count, planning/validation samples, predicted outcomes per action, CPU/GPU | Only perception-worker timing and source-to-bag-record delay are available. Neither equals command-time age. The 200-ms pose-age-at-command requirement has not been checked. |
| p. 5, Setup and p. 7, Sec. V-D | Validated camera-to-body transform, palm frames/object-to-pregrasp transforms, measurement error and clock synchronization | CAL05 gives a provisional center-translation check; full 6-DoF extrinsic, palm-target error, and command-time synchronization remain unvalidated. |
| p. 8, end of Sec. V-D | Counts of perception-, planning-, execution-, tracking-loss-, safety-stop- and operator-intervention failures | No per-trial failure categories are available from the supplied aggregate counts. |
| p. 1, author block | Second author's email | Literal `[Email address]` placeholder remains. |

## Method/provenance consistency to resolve before submission

1. The PDF specifies an observation-conditioned **mixture** pose-error model; current `04_method_contract/OUTCOME_LOCK.yaml` is still `pilot-v1` and specifies `split_conformal_monotone_health_score`. Freeze and report the actually executed method, predictor, thresholds, sample counts, cost weights, code/config commit, and `main-v1` before claiming B0–B4 contributions.
2. `04_method_contract/CURRENT_GAPS.md` says robust stance scoring, active-sensing action scoring, and a physical approach executor are not integrated in the current workspace snapshot. If the reported B0–B4 runs used another machine/build, identify its code/config version and method definitions; do not attribute those runs to the current incomplete implementation without reconciliation.
3. The PDF says matched initial conditions, randomized method order, and a quantitative 30 mm / 10 deg / 1 s success rule. The available aggregate record does not establish these. If they cannot be recovered, present Table III as **operator-provided descriptive visual completion**, not as the prespecified primary evaluation or evidence that B4 is superior.
4. The remaining literal prompts in the PDF are in p. 6 Sec. V-A; p. 7 Fig. 2, Sec. V-C, Fig. 3 and Sec. V-D; and p. 8 failure taxonomy. Figure 2 and Fig. 3 captions currently describe intended figures, not measured panels.

## Fastest truthful path

First recover any trial ledger/video or executed code version for B0–B4, especially excluded failures and condition labels. If that is impossible, retain the operator-provided Table III only as a transparently labeled descriptive aggregate, remove unsupported quantitative-success, active-sensing-benefit, uncertainty-calibration, matched-trial and end-to-end-latency claims, and leave missing figures/timings out of the submission rather than inventing values.
