# Deployment-aware PI V1 — Report at stop

**Stopped at the user’s request on 2026-12-01 17:15 Beirut time.** The live benchmark command exited. Completed measurements and partial raw traces remain saved.

All six model fits, validation threshold selection, measurements for all 170 primary test originals, and all 35 native parity comparisons were complete. The stop occurred during Phase 6 timing repeats. The results below use the first recorded measurement for each original, with paired intervals computed for this report. The official Phase 7 report and the remaining robustness work are pending.

## Scope and phase record

| Phase | State at stop | Work completed |
| --- | --- | --- |
| 0 | Complete | Audited the canonical router and PI solver, verified both historical exports, and froze protected original rosters. |
| 1 | Complete | Built and tested the collector, model wrappers, native evaluator, reconstruction, checkpointing, and analysis code. |
| 2 | Passed | Verified initialization, teacher and feature parity, error handling, recovery, and resource limits. |
| 3 | Complete with recorded shortfall | Collected 41,000 training vectors and 3,635 validation vectors. The validation target was 4,200. |
| 4 | Complete | Trained and verified all six deployment-aware models. |
| 5 | Complete | Evaluated all 102 validation originals and froze routing, repeat rules, and seed robustness settings. |
| 6 | Stopped during repeats | Completed the primary test matrix and native parity. Some timing repeats and the seed 43/44 benchmark runs remain. |
| 7 | Partial analysis in this report | Computed paired primary results here. The official combined analysis, tables, and figures remain pending. |

The Updated attachment is the approved protocol. Historical standalone models are the matched replay controls, and the six new fits are deployment-aware. The original Phase 0 audit missed older protected roles. Three provisional pilot originals were later found ineligible and two reached preprocessing. The complete provisional pilot was superseded and excluded from training and benchmark inputs. Historical matched-pair journals were unavailable, so the primary comparisons use fresh isolated solver measurements with authenticated historical model exports.

See [experiment protocol](EXPERIMENT_PROTOCOL.md), [decision record](DECISIONS.md), [rosters](manifests/rosters-v1.json), and [readiness evidence](PRE_EXPERIMENT_READINESS.md).

## Collection and model training

The corrected roster enrolled 800 training and 102 validation originals. The optimized teacher used up to eight workers with 2 GiB per teacher process. The replay matched 24 reference vectors across all twelve remaining-job buckets. The earlier replay records and raw artifacts remain in the original collection namespace. The revised campaign reused verified discovery snapshots and generated all its labels under the same optimized evaluator.

The 41,000 training vectors came from 432 originals. The 3,635 validation vectors came from 68 originals. All training quotas were met. The 565 missing validation vectors are recorded by bucket below. The fixed validation roster contains only five originals with 15 jobs, limiting high-r supply even before pruning.

| Remaining jobs | Train actual / target | Validation actual / target | Validation shortfall |
| --- | --- | --- | --- |
| 2 | 3,000 / 3,000 | 300 / 300 | 0 |
| 3 | 5,000 / 5,000 | 500 / 500 | 0 |
| 4 | 6,000 / 6,000 | 600 / 600 | 0 |
| 5 | 6,000 / 6,000 | 600 / 600 | 0 |
| 6 | 6,000 / 6,000 | 408 / 600 | 192 |
| 7 | 5,000 / 5,000 | 310 / 500 | 190 |
| 8 | 5,000 / 5,000 | 499 / 500 | 1 |
| 9 | 4,000 / 4,000 | 312 / 400 | 88 |
| 10 | 300 / 300 | 60 / 60 | 0 |
| 11 | 400 / 400 | 33 / 80 | 47 |
| 12 | 200 / 200 | 9 / 40 | 31 |
| 13 | 100 / 100 | 4 / 20 | 16 |

| Model | Seed | Fit seconds | Validation minimum-cost hit rate | Extrapolation parity cases |
| --- | --- | --- | --- | --- |
| mlp | 42 | 8.79 | 67.65% | 12 |
| mlp | 43 | 7.38 | 71.28% | 12 |
| mlp | 44 | 28.87 | 68.61% | 12 |
| xgboost | 42 | 8.17 | 59.42% | 12 |
| xgboost | 43 | 7.11 | 60.30% | 12 |
| xgboost | 44 | 2.01 | 61.65% | 12 |

Each export passed native scoring and branching-decision checks on 240 saved states and 12 extrapolation cases. Seed 42 was fixed for primary evaluation. Fit hit rates are teacher-label diagnostics.

[Final dataset manifest](dataset/deployment_aware_optimized/manifest.json) · [Collection efficiency evidence](verification/COLLECTION_EFFICIENCY.md) · [Model artifacts](models/deployment_aware/)

## Validation and test protocol

C0 through C4 use five PI variants, with the published PE solver available as a sixth matched arm. The evaluator uses one saved verified preprocessing snapshot per original. It records each solver arm that can run from that snapshot and reconstructs all routing configurations from those measurements. Preprocessing proofs and unroutable outcomes are recorded for all configurations. One timed solver runs at a time. Final solver caps for job counts up to 15, 20 and 25, and above 25, are 60, 180, 300 and 600 seconds respectively.

| Configuration | PI policy | Frozen threshold | Validation proofs / 102 | Validation charged seconds |
| --- | --- | --- | --- | --- |
| C0 | Published PI | 1 | 101 | 192.91 |
| C1 | Historical standalone MLP | always_pi | 102 | 114.52 |
| C2 | Historical standalone XGBoost | 1 | 102 | 180.70 |
| C3 | Deployment-aware MLP | 1 | 102 | 154.80 |
| C4 | Deployment-aware XGBoost | 1 | 102 | 155.29 |

All 100 E11, 14 cross-size, 16 historical holdout and 40 fresh holdout originals are recorded. Native end-to-end verification completed 35 comparisons, all 35 with matching preprocessing witness and bounds.

[Validation choices](evaluation/validation/thresholds.json) · [Frozen timing and robustness rules](evaluation/validation/frozen-test-gate.json) · [Native comparisons](evaluation/native_parity/complete.json)

## Results from completed primary runs

The [timing audit below](#timing-anomalies-found-while-preparing-this-report) identified nine stage measurements above their watchdog caps by more than one second. Treat charged-time comparisons for the affected cohorts as provisional, especially cross-size.

Charged time is the sum over the cohort, including preprocessing and the configured censoring charges. Positive reduction means the proposed run took less charged time. Proof gains and losses count originals solved by just one configuration in each pair. Each interval uses 10,000 paired bootstrap resamples of the canonical originals with seed 42. Repeat medians and alternate training seeds are outside these calculations. Read runtime intervals and proof changes together, especially for smaller cohorts.

### Frozen E11 (100 originals)

| Proposed | Reference | Proposed s | Reference s | Reduction | 95% interval | Proofs proposed / ref | Gain / loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C3 @ 4 | C0 @ 4 | 222.18 | 271.36 | +18.12% | +3.24% to +39.31% | 99 / 99 | 0 / 0 |
| C3 @ 1 | C0 @ 4 | 206.27 | 271.36 | +23.98% | +9.13% to +40.49% | 100 / 99 | 1 / 0 |
| C3 @ 1 | C0 @ 1 | 206.27 | 239.39 | +13.83% | -12.11% to +39.27% | 100 / 100 | 0 / 0 |
| C3 @ 4 | C1 @ 4 | 222.18 | 232.26 | +4.34% | -0.10% to +9.07% | 99 / 99 | 0 / 0 |
| C3 @ 1 | C1 @ always_pi | 206.27 | 199.71 | -3.28% | -24.91% to +12.38% | 100 / 100 | 0 / 0 |
| C4 @ 4 | C0 @ 4 | 284.08 | 271.36 | -4.69% | -54.33% to +29.55% | 98 / 99 | 0 / 1 |
| C4 @ 1 | C0 @ 4 | 263.34 | 271.36 | +2.95% | -51.57% to +34.05% | 99 / 99 | 1 / 1 |
| C4 @ 1 | C0 @ 1 | 263.34 | 239.39 | -10.01% | -60.27% to +29.72% | 99 / 100 | 0 / 1 |
| C4 @ 4 | C2 @ 4 | 284.08 | 347.89 | +18.34% | +2.15% to +45.38% | 98 / 97 | 1 / 0 |
| C4 @ 1 | C2 @ 1 | 263.34 | 300.38 | +12.33% | -27.75% to +45.81% | 99 / 98 | 1 / 0 |

| Matched final solver | Routable originals | Proofs | Timeouts | Charged final seconds |
| --- | --- | --- | --- | --- |
| Published PI | 75 | 75 | 0 | 179.07 |
| Historical standalone MLP | 75 | 75 | 0 | 138.73 |
| Historical standalone XGBoost | 75 | 73 | 2 | 239.06 |
| Deployment-aware MLP | 75 | 75 | 0 | 161.38 |
| Deployment-aware XGBoost | 75 | 74 | 1 | 205.27 |
| Published PE | 75 | 71 | 4 | 340.87 |

### Cross-size (14 originals)

| Proposed | Reference | Proposed s | Reference s | Reduction | 95% interval | Proofs proposed / ref | Gain / loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C3 @ 4 | C0 @ 4 | 37,237.70 | 34,738.24 | -7.20% | -132.16% to -0.00% | 6 / 6 | 0 / 0 |
| C3 @ 1 | C0 @ 4 | 37,073.39 | 34,738.24 | -6.72% | -121.76% to +2.41% | 7 / 6 | 1 / 0 |
| C3 @ 1 | C0 @ 1 | 37,073.39 | 34,575.66 | -7.22% | -140.37% to +0.00% | 7 / 7 | 0 / 0 |
| C3 @ 4 | C1 @ 4 | 37,237.70 | 34,729.11 | -7.22% | -134.20% to +2.49% | 6 / 6 | 0 / 0 |
| C3 @ 1 | C1 @ always_pi | 37,073.39 | 34,730.86 | -6.74% | -119.94% to +4.80% | 7 / 6 | 1 / 0 |
| C4 @ 4 | C0 @ 4 | 34,592.63 | 34,738.24 | +0.42% | -0.35% to +7.72% | 6 / 6 | 0 / 0 |
| C4 @ 1 | C0 @ 4 | 34,561.64 | 34,738.24 | +0.51% | -0.18% to +8.85% | 6 / 6 | 0 / 0 |
| C4 @ 1 | C0 @ 1 | 34,561.64 | 34,575.66 | +0.04% | -3.66% to +3.78% | 6 / 7 | 0 / 1 |
| C4 @ 4 | C2 @ 4 | 34,592.63 | 34,691.05 | +0.28% | -0.00% to +5.73% | 6 / 6 | 0 / 0 |
| C4 @ 1 | C2 @ 1 | 34,561.64 | 34,795.59 | +0.67% | -0.00% to +11.65% | 6 / 6 | 0 / 0 |

| Matched final solver | Routable originals | Proofs | Timeouts | Charged final seconds |
| --- | --- | --- | --- | --- |
| Published PI | 6 | 3 | 3 | 771.74 |
| Historical standalone MLP | 6 | 2 | 4 | 926.94 |
| Historical standalone XGBoost | 6 | 2 | 4 | 991.67 |
| Deployment-aware MLP | 6 | 3 | 3 | 3,269.47 |
| Deployment-aware XGBoost | 6 | 2 | 4 | 757.72 |
| Published PE | 6 | 1 | 5 | 932.63 |

**L12-5 primary diagnostic.** The six solver arms used the same verified preprocessing snapshot.

| Arm | Status | Initial UB | Initial LB | Final UB | Nodes reported | Charged final seconds |
| --- | --- | --- | --- | --- | --- | --- |
| Published PI | PROVEN | 15 | 10 | 15 | 3141 | 15.36 |
| Historical standalone MLP | PROVEN | 15 | 10 | 15 | 38114 | 172.55 |
| Historical standalone XGBoost | PROVEN | 15 | 10 | 15 | 25892 | 134.49 |
| Deployment-aware MLP | PROVEN | 15 | 10 | 15 | 3700 | 18.85 |
| Deployment-aware XGBoost | PROVEN | 15 | 10 | 15 | 7630 | 36.07 |
| Published PE | TIME_LIMIT | 15 | 10 | — | — | 180.00 |

### Historical holdout (16 originals)

| Proposed | Reference | Proposed s | Reference s | Reduction | 95% interval | Proofs proposed / ref | Gain / loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C3 @ 4 | C0 @ 4 | 664.48 | 659.41 | -0.77% | -8.82% to +0.00% | 13 / 13 | 0 / 0 |
| C3 @ 1 | C0 @ 4 | 664.48 | 659.41 | -0.77% | -8.82% to +0.00% | 13 / 13 | 0 / 0 |
| C3 @ 1 | C0 @ 1 | 664.48 | 659.41 | -0.77% | -8.82% to +0.00% | 13 / 13 | 0 / 0 |
| C3 @ 4 | C1 @ 4 | 664.48 | 663.94 | -0.08% | -0.87% to +0.00% | 13 / 13 | 0 / 0 |
| C3 @ 1 | C1 @ always_pi | 664.48 | 663.94 | -0.08% | -0.87% to +0.00% | 13 / 13 | 0 / 0 |
| C4 @ 4 | C0 @ 4 | 663.49 | 659.41 | -0.62% | -7.09% to +0.00% | 13 / 13 | 0 / 0 |
| C4 @ 1 | C0 @ 4 | 1,923.36 | 659.41 | -191.68% | -342.66% to +0.00% | 13 / 13 | 0 / 0 |
| C4 @ 1 | C0 @ 1 | 1,923.36 | 659.41 | -191.68% | -342.66% to +0.00% | 13 / 13 | 0 / 0 |
| C4 @ 4 | C2 @ 4 | 663.49 | 663.41 | -0.01% | -0.13% to +0.00% | 13 / 13 | 0 / 0 |
| C4 @ 1 | C2 @ 1 | 1,923.36 | 663.40 | -189.92% | -340.74% to +0.00% | 13 / 13 | 0 / 0 |

| Matched final solver | Routable originals | Proofs | Timeouts | Charged final seconds |
| --- | --- | --- | --- | --- |
| Published PI | 3 | 1 | 2 | 493.36 |
| Historical standalone MLP | 3 | 1 | 2 | 497.90 |
| Historical standalone XGBoost | 3 | 1 | 2 | 497.36 |
| Deployment-aware MLP | 3 | 1 | 2 | 498.44 |
| Deployment-aware XGBoost | 3 | 1 | 2 | 1,757.32 |
| Published PE | 3 | 0 | 3 | 540.01 |

### Fresh holdout (40 originals)

| Proposed | Reference | Proposed s | Reference s | Reduction | 95% interval | Proofs proposed / ref | Gain / loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C3 @ 4 | C0 @ 4 | 2,452.82 | 3,764.77 | +34.85% | -1.23% to +60.42% | 11 / 11 | 1 / 1 |
| C3 @ 1 | C0 @ 4 | 2,452.82 | 3,764.77 | +34.85% | -1.23% to +60.42% | 11 / 11 | 1 / 1 |
| C3 @ 1 | C0 @ 1 | 2,452.82 | 3,764.77 | +34.85% | -1.23% to +60.42% | 11 / 11 | 1 / 1 |
| C3 @ 4 | C1 @ 4 | 2,452.82 | 2,489.45 | +1.47% | -0.13% to +4.98% | 11 / 10 | 1 / 0 |
| C3 @ 1 | C1 @ always_pi | 2,452.82 | 3,477.91 | +29.47% | -0.05% to +54.61% | 11 / 10 | 1 / 0 |
| C4 @ 4 | C0 @ 4 | 2,483.21 | 3,764.77 | +34.04% | -2.71% to +59.95% | 10 / 11 | 0 / 1 |
| C4 @ 1 | C0 @ 4 | 2,483.21 | 3,764.77 | +34.04% | -2.71% to +59.95% | 10 / 11 | 0 / 1 |
| C4 @ 1 | C0 @ 1 | 2,483.21 | 3,764.77 | +34.04% | -2.71% to +59.95% | 10 / 11 | 0 / 1 |
| C4 @ 4 | C2 @ 4 | 2,483.21 | 2,548.25 | +2.55% | -0.00% to +7.27% | 10 / 9 | 1 / 0 |
| C4 @ 1 | C2 @ 1 | 2,483.21 | 2,548.25 | +2.55% | -0.00% to +7.27% | 10 / 9 | 1 / 0 |

| Matched final solver | Routable originals | Proofs | Timeouts | Charged final seconds |
| --- | --- | --- | --- | --- |
| Published PI | 9 | 4 | 5 | 2,066.37 |
| Historical standalone MLP | 9 | 3 | 6 | 1,763.80 |
| Historical standalone XGBoost | 9 | 1 | 8 | 890.90 |
| Deployment-aware MLP | 9 | 3 | 6 | 795.47 |
| Deployment-aware XGBoost | 9 | 4 | 5 | 712.97 |
| Published PE | 9 | 1 | 8 | 843.29 |

## Robustness work at the stop

The frozen rules flag short proved runs under 0.20 seconds, a charged gap of at least one second and at least 2×, or proof disagreement. Flagged cases receive two more runs for each arm using the same preprocessing snapshot. The three-run median remains a separate robustness check.

| Cohort | Flagged originals | Complete repeat sets | Committed extra solver runs | Extra solver runs remaining |
| --- | --- | --- | --- | --- |
| Frozen E11 | 63 | 63 | 756 | 0 |
| Cross-size | 4 | 4 | 48 | 0 |
| Historical holdout | 2 | 1 | 14 | 10 |
| Fresh holdout | 7 | 0 | 0 | 84 |

| Cohort | Original | Extra runs recorded | Extra runs remaining | Flag |
| --- | --- | --- | --- | --- |
| Historical holdout | Yanasse__Tabela4__L22-9 | 2 | 10 | major regression |
| Fresh holdout | Yanasse__Tabela3__L4-10 | 0 | 12 | proof disagreement |
| Fresh holdout | Yanasse__Tabela3__L28-5 | 0 | 12 | major regression, proof disagreement |
| Fresh holdout | Yanasse__Tabela3__L7-7 | 0 | 12 | major regression, proof disagreement |
| Fresh holdout | Yanasse__Tabela4__L5-6 | 0 | 12 | major regression, proof disagreement |
| Fresh holdout | Yanasse__Tabela3__L31-7 | 0 | 12 | major regression, proof disagreement |
| Fresh holdout | Yanasse__Tabela4__L1-4 | 0 | 12 | major regression |
| Fresh holdout | Yanasse__Tabela3__L17-5 | 0 | 12 | proof disagreement |

The unsaved in-flight result at interruption stays outside the repeat counts. The preserved raw attempt and existing completed results can be inspected under the evaluation directories. The seven fresh repeat flags were derived for this report from the frozen rule and completed primary records. That cohort’s repeat runner had yet to start.

The seed 43 and 44 models have been trained and verified. Their separate benchmark replays on all 100 E11 originals and the 12 largest fresh originals are pending. Benchmark execution used only the frozen thresholds.

## Timing anomalies found while preparing this report

The stop audit found primary-stage measured elapsed times more than one second above their recorded watchdog cap. The largest discrepancies are in cross-size preprocessing. The measured elapsed figures are retained in the source artifacts. They do not show that the solver used that much CPU time. Host suspension or scheduler interruption is plausible, and the cause has not been established. These records are particularly important for interpreting cross-size charged totals and percentage changes. The raw primary tables above preserve them as recorded. Timing conclusions for affected cohorts require an explicit audit and a documented treatment before final publication.

| Cohort | Original | Stage | Cap (s) | Recorded elapsed (s) | Recorded status |
| --- | --- | --- | ---: | ---: | --- |
| cross_size | Yanasse__Tabela4__L10-5 | preprocess | 60.00 | 16,505.53 | TIME_LIMIT |
| cross_size | Yanasse__Tabela4__L18-3 | C0 | 180.00 | 346.33 | TIME_LIMIT |
| cross_size | Yanasse__Tabela4__L18-3 | C3 | 180.00 | 2,831.94 | TIME_LIMIT |
| cross_size | Yanasse__Tabela4__L3-4 | C3 | 180.00 | 190.37 | TIME_LIMIT |
| cross_size | Yanasse__Tabela4__L6-7 | preprocess | 60.00 | 3,454.94 | TIME_LIMIT |
| cross_size | Yanasse__Tabela4__L7-1 | preprocess | 60.00 | 13,519.43 | TIME_LIMIT |
| fresh_holdout | Yanasse__Tabela4__L1-4 | C0 | 180.00 | 1,484.21 | TIME_LIMIT |
| fresh_holdout | Yanasse__Tabela4__L5-6 | C1 | 180.00 | 1,156.39 | TIME_LIMIT |
| independent_holdout | Yanasse__Tabela4__L22-9 | C4 | 300.00 | 1,559.88 | TIME_LIMIT |

No timed measurements were restarted or changed during report preparation.

## Evidence and handoff

- [Run ledger](run_ledger.json) records the user-requested stop. The [repeat log](logs/repeats-1796125884169470500.log) and [evaluation directories](evaluation/) preserve the raw and reconstructed data.
- The final workflow still requires the remaining repeat medians, seed robustness measurements, and official Phase 7 tables, figures, and final report. Code inspection also found that the standalone analysis command checks `test_readiness` while the frozen gate writes its pass value under `status`. This report verified the actual gate and used the existing paired statistic directly. The pipeline analysis entry point needs that check aligned before Phase 7.
- [Implementation decisions](DECISIONS.md) and [protocol commands](EXPERIMENT_PROTOCOL.md) record the experiment settings and the checkpointed workflow.
