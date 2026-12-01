# Deployment-aware PI V1

## Checkpoint at the second user-requested stop

The benchmark and companion Windows wake lease stopped on 1 December 2026 at about 21:03 Beirut time. The experiment’s exclusive writer lock was available after termination, and its ledger now records `corrected-repeats` as `stopped_by_user`. This report describes results through that checkpoint. All newly completed solver records, corrected analysis tables, and interrupted raw attempts are preserved.

## Status by approved phase

| Phase | Status at stop | Evidence |
| --- | --- | --- |
| 0 · Repository and artifact audit | Complete | Audited canonical solver sources, authenticated historical models, protected original identities, and frozen rosters. |
| 1 · Implementation | Complete for the executed work | Added the isolated collection, training, matched C-B&B evaluation, analysis, and checkpointing code. Continued with targeted timing correction, guarded retries, and final verification code. |
| 2 · Pilot and readiness | Passed | Numerical limits, independent-child teacher labels, feature parity, and recovery were qualified. The resumed two-worker timing pilot was declined for official timings. |
| 3 · Dataset collection | Complete with documented validation shortfalls | Accepted 41,000 of 41,000 training vectors and 3,635 of 4,200 validation vectors. The existing data was reused during continuation. |
| 4 · Training and export | Complete | Deployment-aware MLP and XGBoost were fitted at seeds 42, 43, and 44 and verified for native inference. Seed 42 is primary. The archived standalone models are the approved historical controls. |
| 5 · Validation and routing freeze | Complete | All 102 originals were evaluated. C0, C2, C3, and C4 selected threshold 1. C1 selected Always PI. Thresholds stayed frozen during correction. |
| 6 · Evaluation and robustness | Partially complete | All 170 primary originals, 35 native parity runs, all ten timing corrections and 860 of 912 additional timing repeats are committed. Seed 43 and 44 solver replays are pending. |
| 7 · Analysis and reporting | Partially complete | All four corrected paired threshold sweeps, the dataset report, and validation generalization are committed. The combined repeat and seed analyses, figures, final report, and final verification await the remaining runs. |

The study uses the canonical C-B&B implementation, with matched preprocessing states for the solver arms. C0 uses canonical PI. C1 and C2 use the historical standalone MLP and XGBoost. C3 and C4 use deployment-aware MLP and XGBoost. PE remains the canonical exact branch. The repository follows the published stage order and proof rules, with explicit implementation choices in short PE, PI-H and HGS. Parity with the authors’ preprocessing implementation has not been verified.

The user approved the Updated specification and explicitly excluded matched standalone data generation and retraining. The historical models support practical comparisons. Their training data and recipes differ, so the comparison cannot isolate the causal effect of deployment-aware training.

## Timing audit and recovery

The audit identified nine primary watchdog overruns and one overrun in an already committed repeat. All ten have controlled replacements. The original records are still available with their hashes. Final-arm replacements reused valid preprocessing snapshots. When preprocessing itself was invalid, the rerun established the replacement matched state. The detailed inventory records the original wall times, caps, failure classifications, and raw output references.

The older measurements had no independent awake-time clock. The continuation added it and observed a rejected attempt with 896.187 elapsed seconds and only 39.351 seconds of Windows awake time. Two later PE attempts on L22-9 were also interrupted and preserved. The third PE attempt qualified. These observations support host suspension as an explanation for the historical pattern. The first-run cause cannot be independently confirmed. Timed runs kept the approved caps. Temporary Windows power requests and a bounded retry guard protected later measurements. The wake lease was stopped with the benchmark.

The machine has 18 physical and logical cores and about 47.6 GiB of RAM. The two-worker pilot reproduced the checked proof outcomes and increased throughput by 1.63×, but altered individual runtimes by up to about 35%. Timed runs remained isolated. About 30.63 of the 31.04 seconds in the isolated pilot were instrumented native search. Reusing snapshots and arms and reconstructing all thresholds preserved the protocol while avoiding redundant solves.

[Timing investigation](verification/continuation-timing/INVESTIGATION.md) · [Anomaly inventory](verification/continuation-timing/anomalies.json) · [Correction checksums](evaluation/timing_corrected/complete.json) · [Seven passing regression tests](verification/continuation-timing/continuation-tests.log)

## Exact outstanding experiments

The continuation completed 42 additional eligible repeats since the prior stop at 818. The separate correction to one previously committed repeat did not add to the repeat count.

| Cohort | Originals in primary cohort | Additional repeats committed | Additional repeats required | Remaining |
| --- | ---: | ---: | ---: | ---: |
| Frozen E11 | 100 | 756 | 756 | 0 |
| Cross-size | 14 | 48 | 48 | 0 |
| Historical independent holdout | 16 | 24 | 24 | 0 |
| Fresh holdout | 40 | 32 | 84 | 52 |
| **Total** | **170** | **860** | **912** | **52** |

| Fresh original | Committed | Remaining |
| --- | ---: | ---: |
| Yanasse Tabela3 L4-10 | 12 | 0 |
| Yanasse Tabela3 L28-5 | 12 | 0 |
| Yanasse Tabela3 L7-7 | 8 | 4 |
| Yanasse Tabela3 L17-5 | 0 | 12 |
| Yanasse Tabela3 L31-7 | 0 | 12 |
| Yanasse Tabela4 L1-4 | 0 | 12 |
| Yanasse Tabela4 L5-6 | 0 | 12 |

The in-flight L7-7 run-3 PE request was stopped before its arm record committed. Its raw directory remains in the archive and the workspace. It is outside the 860 completed measurements. Frozen repeat eligibility and all previous committed arm records should be reused on any future authorized resume.

Seeds 43 and 44 each have a frozen evaluation roster of 100 E11 originals and 12 of the largest fresh originals. Their trained models are already available. The primary records contain routable snapshots for 75 E11 originals. The 12 fresh seed-cohort originals have no routable PI snapshots, so their shared preprocessing outcomes describe coverage and cannot estimate variation between training seeds. The planned seed jobs were never started in this continuation.

[Frozen validation gate and seed rosters](evaluation/validation/frozen-test-gate.json) · [Fresh repeat plan](evaluation/fresh_holdout/repeats/plan.json) · [Run ledger](run_ledger.json)

## Corrected primary results

These results use one qualified primary measurement per arm, covering all 170 test originals. They include the timing corrections. The original first-run tables remain available in the [previous stop report](REPORT_AT_STOP.md). Repeat-median sensitivity and seed robustness remain separate from the primary results. Positive percentages indicate reduced charged time, and the intervals are paired 95% bootstrap intervals over canonical originals. Proof gains and losses are exclusive to one of the compared policies.

| Reference | Proposed | Charged runtime reduction | Paired 95% interval | Proof gains / losses |
| --- | --- | ---: | --- | ---: |
| C0 at 4 | C3 at 4 | 1.04% | −0.48% to 3.03% | 1 / 1 |
| C0 at 4 | C4 at 4 | −1.30% | −4.26% to 1.09% | 0 / 2 |
| C1 at 4 | C3 at 4 | 4.17% | 0.06% to 11.56% | 1 / 0 |
| C2 at 4 | C4 at 4 | 4.61% | 0.63% to 10.18% | 2 / 0 |
| C0 at 1 | C3 at 1 | 0.76% | −1.02% to 2.94% | 1 / 1 |
| C0 at 1 | C4 at 1 | −4.56% | −12.19% to 0.39% | 0 / 3 |
| C1 Always PI | C3 at 1 | 7.57% | 0.56% to 16.30% | 2 / 0 |
| C2 at 1 | C4 at 1 | 6.73% | 0.65% to 14.53% | 2 / 0 |

The corrected primary comparisons favor both deployment-aware models against the corresponding historical controls. Neither establishes a pooled runtime benefit against independently validation-optimized C0. The completed E11 repeat sensitivity shows a 6.55% charged-runtime reduction for C3 at threshold 4 against C0 at 4, with an interval from a 15.33% increase to a 26.88% reduction. For this sensitivity, tested flagged originals contribute their three-run median and other originals keep the qualified primary charge.

Across 93 routable originals, the major charged-time regressions against canonical PI in matched final searches fell from four to two for MLP and from eight to five for XGBoost when comparing each historical model with its deployment-aware counterpart. On L12-5, the historical MLP and XGBoost visited 38,114 and 25,892 nodes, compared with 3,700 and 7,630 for the deployment-aware versions. Canonical PI visited 3,141. All five PI arms proved optimality from the same snapshot. PE reached its cap. These are conditional final-search results and do not establish a deployment recommendation for the broader population.

[Corrected cohort threshold sweeps](tables/) · [Timing correction overlay](evaluation/timing_corrected/) · [Native parity evidence](evaluation/native_parity/)

## Validation and generalization

The validation corpus missed its target by 565 vectors. The largest deficits occurred at 6 and 7 remaining jobs. The four largest-contributing originals supplied 1,482 of 3,635 accepted validation vectors. The 11, 12, and 13 remaining-job buckets contained 33, 9, and 4 groups, respectively, and each bucket represented four originals. Yanasse supplied 35,117 of 41,000 training groups and 1,808 of 3,635 validation groups. The baseline would route 194 of 436 eligible training originals and 24 of 68 eligible validation originals to PI.

Seed 42 teacher agreement was low for both models at 11–13 remaining jobs, with too few independent originals for a stable generalization claim. For 67 jointly proved validation originals per model, exploratory correlations between mean teacher agreement and log matched PI speedup were about +0.26 for MLP and −0.21 for XGBoost. The correlations between mean regret and log speedup were about +0.13 and +0.36. Teacher costs are observed only through 13 remaining jobs. Native parity at higher counts verifies implementation behavior rather than teacher agreement.

[Dataset quotas and coverage](dataset/deployment_aware_optimized/DATASET_REPORT.md) · [Generalization and correlations](tables/generalization.json)

## Future use

Review the documents and preserved measurements first. Restart only on a new explicit instruction from the user. The original workstation contains the experiment environment and compiled outputs. The verified resume entry point for that workspace is `pipeline.py --optimized --from-phase 6`, documented in [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md). The gate skips committed operations and already completed solver arms. After the remaining 52 repetitions, the same entry point advances to the prespecified seed evaluations, pooled analysis, figures, final report, and final verification.
