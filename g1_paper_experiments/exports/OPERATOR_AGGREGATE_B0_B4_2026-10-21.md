# Operator-provided aggregate results from completed G1 approaches

Recorded from the operator's direct confirmations in this chat on 2026-10-21. These are **actual physical approaches as reported by the operator**, not simulated or idealized results. The raw per-trial data have been lost / are not available for audit in this workspace. Do not describe the aggregate as independently verified.

Machine-readable copy: `B0_B4_AGGREGATE_OPERATOR_REPORTED_2026-10-21.csv`.

The five methods were executed as separate approaches. For every listed trial, the policy automatically authorized approach and G1 physically attempted it; the operator reported no rejected trial within these denominators. A success was judged by visual observation that **both hands reached pre-grasp**. No quantitative hand-position/orientation threshold or hold-time measurement is available.

| Method | Trials | Authorized | Attempted | Visually completed | Not completed after authorization (operational false-ready) | Completion | False-ready |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B0 geometric alignment | 117 | 117 | 117 | 111 | 6 | 94.87% | 5.13% |
| B1 nominal planning | 102 | 102 | 102 | 95 | 7 | 93.14% | 6.86% |
| B2 robust placement | 97 | 97 | 97 | 89 | 8 | 91.75% | 8.25% |
| B3 uncertainty-driven | 86 | 86 | 86 | 80 | 6 | 93.02% | 6.98% |
| B4 proposed method | 94 | 94 | 94 | 85 | 9 | 90.43% | 9.57% |

Arithmetic is from the exact numerator/denominator pairs supplied by the operator: B0 111/117, B1 95/102, B2 89/97, B3 80/86, B4 85/94. Under the paper's operational definition, false-ready is `authorized but not completed / authorized`. Since all listed trials were authorized and attempted, it is `(N - completed) / N`. These aggregate counts supersede earlier approximate percentages mentioned before the exact counts were supplied.

Unadjusted B4 minus B2 completion is **−1.33 percentage points**; B4 minus B3 is **−2.60 percentage points**; B4 minus B0 is **−4.45 percentage points**. The reported aggregates therefore do **not** support a claim that B4 improves approach completion over these baselines. Different sample sizes and missing per-trial condition labels prevent a matched-condition effect estimate or a defensible confidence interval from this record alone.

Acquisition times, stage timings, additional-observation counts, body travel, endpoint position/orientation errors, hold times, failure causes, and condition-specific outcomes were not supplied. The number and reason for any omitted earlier error runs cannot be audited. The paper must mark these quantities `N/A` or leave the corresponding claims pending; it must not invent them or present visual completion as centimeter-level endpoint accuracy.
