# PI Depth-1 student evaluation

Round one has **100/100** fully paired frozen E11 test originals.

**mlp ranked first** by proofs, then charged elapsed time. It proved 100/100 runs in 249.956 charged seconds.

The approved expanded training union contains 19,105 historical, 59 targeted and 6,998 balanced training states. It applies stricter eligibility than the original student run. The historical validation and test cohorts are identical across the two studies. Native inference changes only which job defines insertion branches.

## Training and offline evaluation

| Partition | States | Originals |
| --- | --- | --- |
| train | 26162 | 755 |
| validation | 5209 | 102 |
| test | 6359 | 100 |

The models use 31 ordered inference-time features, the original PI training recipes and seed 42. Training ran on Windows-11-10.0.26300-SP0. [Data manifest](data_manifest.json) · [Environment](environment.json)

| Model | Fit s | Validation hit | Settings |
| --- | --- | --- | --- |
| xgboost | 2.473 | 79.44% | [xgboost](training_xgboost.json) |
| mlp | 13.522 | 81.11% | [mlp](training_mlp.json) |

| Method | Split | States | Exact-minimum hit | Baseline agreement | Mean regret | Mean gain vs baseline | Prediction s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pi | validation | 5209 | 80.99% | 100.00% | 38.68% | 0.00% | — |
| depth1_reference | validation | 5209 | 100.00% | 80.99% | 0.00% | 7.29% | — |
| xgboost | validation | 5209 | 79.44% | 87.60% | 42.97% | -6.12% | 0.015 |
| mlp | validation | 5209 | 81.11% | 81.84% | 31.43% | -5.98% | 0.046 |
| pi | test | 6359 | 73.28% | 100.00% | 265.47% | 0.00% | — |
| depth1_reference | test | 6359 | 100.00% | 73.28% | 0.00% | 12.20% | — |
| xgboost | test | 6359 | 73.79% | 77.47% | 263.25% | -7.67% | 0.016 |
| mlp | test | 6359 | 71.66% | 74.62% | 257.78% | -12.53% | 0.037 |

Candidate costs measure saved subtree continuations. [Offline metrics by depth and family](offline_metrics.csv)

## Native solver evaluation

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pi | 100 / 100 | 0 | 0 | 612.651 | 612.651 | 100 | 1.000 | 1.000 | 0 / 0 / 100 | 0.000 | 0.000 |
| xgboost | 100 / 100 | 0 | 0 | 317.249 | 317.249 | 100 | 1.044 | 0.963 | 42 / 58 / 0 | 7.319 | 0.028 |
| mlp | 100 / 100 | 0 | 0 | 249.956 | 249.956 | 100 | 1.252 | 0.865 | 57 / 43 / 0 | 5.183 | 0.013 |

Solves are sequential and use the original 900-second cap. Wall time includes process startup and model loading. Paired speedup and node ratios use joint proofs. Timed-out cases are charged their cap or observed elapsed time, whichever is greater. [Individual solves](solver_results.csv) · [Frozen benchmark settings](solver_benchmark_manifest.json) · [Native parity](native_parity.json) · [Small exact checks](small_solver_checks.json)

### Original job count

| Original job count | Policy | Proofs | Charged s | Paired speedup | Median nodes / baseline |
| --- | --- | --- | --- | --- | --- |
| 10 | pi | 20/20 | 1.510 | 1.000 | 1.000 |
| 10 | xgboost | 20/20 | 1.473 | 1.047 | 0.916 |
| 10 | mlp | 20/20 | 1.123 | 1.465 | 0.630 |
| 15 | pi | 12/12 | 599.975 | 1.000 | 1.000 |
| 15 | xgboost | 12/12 | 300.032 | 2.417 | 0.390 |
| 15 | mlp | 12/12 | 238.715 | 2.948 | 0.556 |
| 8 | pi | 33/33 | 3.153 | 1.000 | 1.000 |
| 8 | xgboost | 33/33 | 3.674 | 0.944 | 1.000 |
| 8 | mlp | 33/33 | 3.071 | 1.017 | 0.905 |
| 9 | pi | 35/35 | 8.013 | 1.000 | 1.000 |
| 9 | xgboost | 35/35 | 12.071 | 0.858 | 0.969 |
| 9 | mlp | 35/35 | 7.048 | 1.037 | 0.988 |

### Family

| Family | Policy | Proofs | Charged s | Paired speedup | Median nodes / baseline |
| --- | --- | --- | --- | --- | --- |
| Catanzaro | pi | 9/9 | 164.731 | 1.000 | 1.000 |
| Catanzaro | xgboost | 9/9 | 86.913 | 1.568 | 0.736 |
| Catanzaro | mlp | 9/9 | 108.745 | 1.746 | 0.613 |
| Crama | pi | 8/8 | 183.631 | 1.000 | 1.000 |
| Crama | xgboost | 8/8 | 55.376 | 1.351 | 0.817 |
| Crama | mlp | 8/8 | 43.779 | 2.783 | 0.662 |
| Yanasse | pi | 83/83 | 264.289 | 1.000 | 1.000 |
| Yanasse | xgboost | 83/83 | 174.960 | 0.974 | 0.986 |
| Yanasse | mlp | 83/83 | 97.432 | 1.118 | 0.884 |

## Historical PI comparison

The original and expanded studies use the same test originals. The prior timings came from another machine. Compare proof counts and within-run ratios to published PI. [Original PI report](../pi_depth1_students_v1/REPORT.md)

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pi | 100 / 100 | 0 | 0 | 965.603 | 965.603 | 100 | 1.000 | 1.000 | 0 / 0 / 100 | 0.000 | 0.000 |
| xgboost | 100 / 100 | 0 | 0 | 431.883 | 431.883 | 100 | 1.126 | 0.941 | 52 / 48 / 0 | 8.605 | 0.020 |
| mlp | 100 / 100 | 0 | 0 | 497.490 | 497.490 | 100 | 1.140 | 0.931 | 54 / 46 / 0 | 9.412 | 0.015 |

## Reproduction

Run `python -B scripts/run_ssp_students.py pi train` and `python -B scripts/run_ssp_students.py pi benchmark` from the repository root. Build the CMake Release targets `ssp_pe` and `ssp_paper` from `PE-B&B` under `_student_build/pe`. Training artifacts and model hashes are under `models/`.
