# Depth-1 branching students

**xgboost ranked first** by proof count and full elapsed solver runtime on this cohort. It proved 100/100 cases in 431.883 s, versus 100/100 in 965.603 s for published PI.

## Dataset and execution environment

The training input was the 39,373-state E11 canonical union of the three complete evolving-incumbent archives. The loader checks candidate IDs, finite features, canonical keys, duplicate equivalence and original-instance isolation. It opens only the three audited complete-label archives and the E11 assignment. The 31 model inputs are the repository's ordered inference-time SSP features. The training recipes use seed 42.

| Partition | States | Original instances |
| --- | --- | --- |
| train | 27,805 | 472 |
| validation | 5,209 | 102 |
| test | 6,359 | 100 |

Loading, hashing and validating the data took **2.382 s**, and building shared training arrays and the train-only scaler took **0.033 s**. Per-model training wall time includes any recipe-specific staging and validation during fitting.

Training ran on Windows-11-10.0.28000-SP0 with ARMv8 (64-bit) Family 8 Model 2 Revision 201, Qualcomm Technologies Inc and 18 logical CPUs. PyTorch used the CPU with one intra-op and one inter-op thread. CUDA availability was False. Extra Trees fitted on all cores and inferred in estimator order on one thread. XGBoost used 18 threads. Native solver runs were sequential and single-threaded.

| Library | Version |
| --- | --- |
| joblib | 1.6.0 |
| numpy | 2.5.0 |
| scikit-learn | 1.9.1 |
| scipy | 1.18.1 |
| torch | 2.12.0+cpu |
| xgboost | 3.4.1 |

Exact hashes and feature order are recorded in the manifest. [Data manifest](data_manifest.json) · [Environment](environment.json) · [E11 audit](../pi_depth1_dataset_v1/e11_audit/REPORT.md)

## Training and offline results

| Policy | Recipe | Training s | Validation hit rate | Selection |
| --- | --- | --- | --- | --- |
| svmrank | Standardized LinearSVC, C=1, symmetric 10% near-best pairs with equal state mass | 0.424 | 79.88% | Fixed recipe |
| xgboost | log1p(Q1), depth 5, rate .05, 500-tree ceiling, patience 30 | 1.080 | 80.25% | 69 trees |
| extratrees | log1p(Q1), 200 trees, minimum leaf 5 | 6.611 | 73.55% | Fixed recipe |
| mlp | 31–64–32–1 ReLU, AdamW, exact-minimum probability mass, patience 10 | 15.048 | 80.36% | Epoch 6 |

Model settings, fit histories, and per-partition metrics are recorded in [svmrank](training_svmrank.json) · [xgboost](training_xgboost.json) · [extratrees](training_extratrees.json) · [mlp](training_mlp.json).

| Method | Split | States | Exact-minimum hit | PI agreement | Mean regret | p90 regret | Mean gain vs PI | Better / worse than PI | Batch prediction s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pi | validation | 5209 | 80.99% | 100.00% | 38.68% | 49.20% | 0.00% | 0.00% / 0.00% | — |
| depth1_reference | validation | 5209 | 100.00% | 80.99% | 0.00% | 0.00% | 7.29% | 19.01% / 0.00% | — |
| svmrank | validation | 5209 | 79.88% | 83.72% | 37.25% | 51.85% | -5.84% | 4.30% / 5.64% | 0.003 |
| xgboost | validation | 5209 | 80.25% | 86.25% | 38.12% | 50.00% | -5.25% | 3.86% / 4.74% | 0.009 |
| extratrees | validation | 5209 | 73.55% | 70.38% | 53.31% | 100.00% | -23.31% | 5.24% / 14.07% | 0.226 |
| mlp | validation | 5209 | 80.36% | 79.73% | 31.55% | 55.86% | -8.91% | 6.32% / 7.05% | 0.008 |
| pi | test | 6359 | 73.28% | 100.00% | 265.47% | 100.00% | 0.00% | 0.00% / 0.00% | — |
| depth1_reference | test | 6359 | 100.00% | 73.28% | 0.00% | 0.00% | 12.20% | 26.72% / 0.00% | — |
| svmrank | test | 6359 | 74.48% | 74.01% | 260.95% | 100.00% | -6.56% | 8.93% / 8.59% | 0.004 |
| xgboost | test | 6359 | 73.68% | 79.29% | 267.75% | 100.00% | -10.17% | 6.31% / 7.22% | 0.013 |
| extratrees | test | 6359 | 66.63% | 63.22% | 295.06% | 200.00% | -33.26% | 8.02% / 18.43% | 0.478 |
| mlp | test | 6359 | 73.23% | 72.15% | 254.82% | 112.27% | -11.99% | 8.55% / 10.54% | 0.046 |

Each offline state has equal weight. Reported regret and gain compare saved continuation costs. Offline batch prediction timing includes forming the input array and calling the framework predictor. [Full validation/test metrics by remaining-job bin and family](offline_metrics.csv) · [Batch timing](offline_prediction_seconds.json)

| Test method | 2–4 jobs | 5–6 jobs | 7–10 jobs | 11–13 jobs |
| --- | --- | --- | --- | --- |
| pi | 85.21% (3218) | 61.11% (1777) | 61.63% (1329) | 37.14% (35) |
| svmrank | 80.98% (3218) | 72.54% (1777) | 62.30% (1329) | 37.14% (35) |
| xgboost | 82.01% (3218) | 68.20% (1777) | 61.78% (1329) | 37.14% (35) |
| extratrees | 77.19% (3218) | 56.61% (1777) | 55.00% (1329) | 45.71% (35) |
| mlp | 80.42% (3218) | 68.54% (1777) | 62.75% (1329) | 48.57% (35) |
| depth1_reference | 100.00% (3218) | 100.00% (1777) | 100.00% (1329) | 100.00% (35) |

The depth table gives exact-minimum hit rate and its state count. High remaining-job counts are sparse. These observations were sampled on archived online trajectories, while each deployed policy changes which states its own search visits.

## Native verification and solver benchmark

| Policy | Saved states | Max feature error | Max score error | Exact score ties |
| --- | --- | --- | --- | --- |
| extratrees | 222 | 0 | 0 | 2 |
| mlp | 222 | 0 | 2.66e-15 | 2 |
| pi | 222 | 0 | — | — |
| svmrank | 222 | 0 | 4.44e-16 | 2 |
| xgboost | 222 | 0 | 0 | 27 |

Candidate IDs and chosen jobs matched on every checked saved state. Synthetic tests exercised exact PI tie preference, smallest-ID fallback, and a strict one-ULP score difference. [Parity results](native_parity.json) · [Small-instance objective checks](small_solver_checks.json)

Each run used the ordinary `paper_pi` solver with its existing 900 s engine time limit and 5,000,000-entry memo setting, original numeric order as the feasible incumbent, and the same published PI seed, bounds and ascending insertion positions. Learned policies changed only the choice of the next job. With one remaining job, the solver takes the forced choice without scoring. End-to-end wall time includes one process launch per solve, instance loading and all model overhead. The repeat reverses both instance and method order. The runner repeats only when every first-round solve proves optimality and the combined first-round wall time is below one existing per-instance limit.

| Method | Proven / runs | Timeouts / failures | All wall s | Charged s | Median s | Joint proofs | Paired speedup | Median nodes / PI (n) | Wins / losses / ties | Feature + score s | Model setup s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pi | 100 / 100 | 0 / 0 | 965.603 | 965.603 | 0.103 | 100 | 1.000 | 1.000 (100) | 0 / 0 / 100 | 0.000 | 0.000 |
| svmrank | 100 / 100 | 0 / 0 | 786.238 | 786.238 | 0.102 | 100 | 1.081 | 0.964 (100) | 54 / 46 / 0 | 12.999 | 0.010 |
| xgboost | 100 / 100 | 0 / 0 | 431.883 | 431.883 | 0.107 | 100 | 1.126 | 0.941 (100) | 52 / 48 / 0 | 8.605 | 0.020 |
| extratrees | 100 / 100 | 0 / 0 | 638.025 | 638.025 | 0.166 | 100 | 0.597 | 0.920 (100) | 17 / 83 / 0 | 27.667 | 6.772 |
| mlp | 100 / 100 | 0 / 0 | 497.490 | 497.490 | 0.111 | 100 | 1.140 | 0.931 (100) | 54 / 46 / 0 | 9.412 | 0.015 |

Charged time uses actual elapsed time for proven runs and at least the shared 900 s limit for unproven runs. Paired speedup is the geometric mean of PI wall time divided by policy wall time on joint proofs. Node ratios use joint proofs with nonzero PI nodes. Wins prioritize proof success and then lower elapsed time when both methods prove optimality. Two unproven outcomes count as a tie for that comparison. [Per-solve data](solver_results.csv) · [Frozen benchmark configuration](solver_benchmark_manifest.json)

| Round | Method | Proven / runs | Wall s | Native solver s |
| --- | --- | --- | --- | --- |
| 1 | pi | 100 / 100 | 965.603 | 963.191 |
| 1 | svmrank | 100 / 100 | 786.238 | 783.765 |
| 1 | xgboost | 100 / 100 | 431.883 | 429.850 |
| 1 | extratrees | 100 / 100 | 638.025 | 635.150 |
| 1 | mlp | 100 / 100 | 497.490 | 495.292 |

| Cohort | Method | Proven / runs | Elapsed s | Paired speedup | Median nodes / PI |
| --- | --- | --- | --- | --- | --- |
| family Catanzaro | pi | 9 / 9 | 404.823 | 1.000 | 1.000 |
| family Catanzaro | svmrank | 9 / 9 | 177.311 | 1.646 | 0.609 |
| family Catanzaro | xgboost | 9 / 9 | 203.662 | 1.796 | 0.644 |
| family Catanzaro | extratrees | 9 / 9 | 261.090 | 0.778 | 0.802 |
| family Catanzaro | mlp | 9 / 9 | 226.825 | 1.532 | 0.877 |
| family Crama | pi | 8 / 8 | 286.860 | 1.000 | 1.000 |
| family Crama | svmrank | 8 / 8 | 133.038 | 1.493 | 0.859 |
| family Crama | xgboost | 8 / 8 | 63.281 | 1.747 | 0.810 |
| family Crama | extratrees | 8 / 8 | 91.496 | 0.691 | 0.706 |
| family Crama | mlp | 8 / 8 | 46.950 | 1.812 | 1.003 |
| family Yanasse | pi | 83 / 83 | 273.920 | 1.000 | 1.000 |
| family Yanasse | svmrank | 83 / 83 | 475.889 | 1.001 | 0.988 |
| family Yanasse | xgboost | 83 / 83 | 164.941 | 1.026 | 0.968 |
| family Yanasse | extratrees | 83 / 83 | 285.439 | 0.572 | 0.939 |
| family Yanasse | mlp | 83 / 83 | 223.715 | 1.056 | 0.960 |
| original_n 10 | pi | 20 / 20 | 2.505 | 1.000 | 1.000 |
| original_n 10 | svmrank | 20 / 20 | 2.031 | 1.204 | 0.769 |
| original_n 10 | xgboost | 20 / 20 | 1.950 | 1.287 | 0.817 |
| original_n 10 | extratrees | 20 / 20 | 4.903 | 0.469 | 0.832 |
| original_n 10 | mlp | 20 / 20 | 2.164 | 1.144 | 0.851 |
| original_n 15 | pi | 12 / 12 | 951.561 | 1.000 | 1.000 |
| original_n 15 | svmrank | 12 / 12 | 773.625 | 1.235 | 0.638 |
| original_n 15 | xgboost | 12 / 12 | 415.879 | 2.655 | 0.382 |
| original_n 15 | extratrees | 12 / 12 | 616.543 | 1.637 | 0.447 |
| original_n 15 | mlp | 12 / 12 | 484.861 | 2.068 | 0.603 |
| original_n 8 | pi | 33 / 33 | 3.188 | 1.000 | 1.000 |
| original_n 8 | svmrank | 33 / 33 | 2.968 | 1.049 | 1.000 |
| original_n 8 | xgboost | 33 / 33 | 3.293 | 0.970 | 1.000 |
| original_n 8 | extratrees | 33 / 33 | 5.608 | 0.469 | 0.941 |
| original_n 8 | mlp | 33 / 33 | 3.204 | 0.971 | 1.000 |
| original_n 9 | pi | 35 / 35 | 8.349 | 1.000 | 1.000 |
| original_n 9 | svmrank | 35 / 35 | 7.614 | 1.000 | 0.988 |
| original_n 9 | xgboost | 35 / 35 | 10.761 | 0.894 | 1.000 |
| original_n 9 | extratrees | 35 / 35 | 10.970 | 0.608 | 1.000 |
| original_n 9 | mlp | 35 / 35 | 7.261 | 1.079 | 0.965 |

Node reductions and timing overhead are reported together because a cheaper search tree can still take longer when model setup, feature extraction or scoring are expensive. On very short solves, process launch latency contributes to the measured end-to-end time. The benchmark covers the original instance sizes in the E11 test cohort, so it yields no timing evidence outside those sizes.

The ranking by proof count and then full wall time is xgboost → mlp → extratrees → svmrank → pi.
Among learned policies, svmrank had the highest pooled test exact-minimum hit rate at 74.48%. That statistic does not enter the solver-runtime ranking.

- svmrank took 0.81× PI's full elapsed time, with median paired node ratio 0.964, a summed node ratio of 1.884 on joint proofs, and 13.008 s of measured model overhead.
- xgboost took 0.45× PI's full elapsed time, with median paired node ratio 0.941, a summed node ratio of 0.445 on joint proofs, and 8.625 s of measured model overhead.
- extratrees took 0.66× PI's full elapsed time, with median paired node ratio 0.920, a summed node ratio of 0.579 on joint proofs, and 34.439 s of measured model overhead.
- mlp took 0.52× PI's full elapsed time, with median paired node ratio 0.931, a summed node ratio of 0.992 on joint proofs, and 9.427 s of measured model overhead.

## Reproduction

From the repository root in the environment above, run the following commands.

```powershell
$studentPython = 'C:\Users\jawad\Desktop\Projects\tool_switching\.tools\students-venv\Scripts\python.exe'
& $studentPython -B -u scripts/run_pi_depth1_students_v1.py train
& $studentPython -B -u scripts/run_pi_depth1_students_v1.py benchmark
& $studentPython -B scripts/run_pi_depth1_students_v1.py report
& $studentPython -B -m unittest discover -s tests -p test_pi_depth1_students_v1.py -v
```

[Dependency setup and portable format](README.md) · [Training console](train_console.log) · [Benchmark console](benchmark_console.log)
