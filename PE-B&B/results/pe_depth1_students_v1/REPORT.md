# PE Depth-1 student evaluation

Round one has **100/100** fully paired frozen E11 test originals.

**pe ranked first** by proofs, then charged elapsed time. It proved 100/100 runs in 7.994 charged seconds.

The verified PE E11 union was divided by original fingerprint, stratified by family and original job count, with seed 42. Validation and test in the offline tables are internal holdouts from the eligible PE pool. The native benchmark uses the separate frozen PI E11 test originals. That cohort has no saved PE teacher labels.

Each learned policy promotes one first child and visits the other siblings in reference order. All methods use the same PE solver, input-order incumbent, bounds and dominance rules.

## Training and offline evaluation

| Partition | States | Originals |
| --- | --- | --- |
| train | 42248 | 611 |
| validation | 9260 | 130 |
| test | 9086 | 130 |

The models use 16 ordered inference-time features, the original PI training recipes and seed 42. Training ran on Windows-11-10.0.26300-SP0. [Data manifest](data_manifest.json) · [Environment](environment.json)

| Model | Fit s | Validation hit | Settings |
| --- | --- | --- | --- |
| svmrank | 0.552 | 92.43% | [svmrank](training_svmrank.json) |
| xgboost | 5.780 | 90.73% | [xgboost](training_xgboost.json) |
| extratrees | 77.356 | 90.44% | [extratrees](training_extratrees.json) |
| mlp | 21.611 | 92.74% | [mlp](training_mlp.json) |

| Method | Split | States | Exact-minimum hit | Baseline agreement | Mean regret | Mean gain vs baseline | Prediction s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pe | validation | 9260 | 89.68% | 100.00% | 16.94% | 0.00% | — |
| depth1_reference | validation | 9260 | 100.00% | 89.68% | 0.00% | 3.64% | — |
| svmrank | validation | 9260 | 92.43% | 8.39% | 18.69% | -5.47% | 0.025 |
| xgboost | validation | 9260 | 90.73% | 11.27% | 30.24% | -2.05% | 0.116 |
| extratrees | validation | 9260 | 90.44% | 8.35% | 21.88% | -2.20% | 2.089 |
| mlp | validation | 9260 | 92.74% | 5.67% | 17.46% | -5.86% | 0.086 |
| pe | test | 9086 | 89.56% | 100.00% | 15.34% | 0.00% | — |
| depth1_reference | test | 9086 | 100.00% | 89.56% | 0.00% | 3.60% | — |
| svmrank | test | 9086 | 92.15% | 7.52% | 25.10% | -8.10% | 0.030 |
| xgboost | test | 9086 | 90.48% | 11.88% | 25.40% | -6.20% | 0.084 |
| extratrees | test | 9086 | 90.53% | 9.24% | 26.96% | -7.94% | 2.384 |
| mlp | test | 9086 | 92.41% | 4.89% | 18.18% | -3.42% | 0.089 |

Candidate costs measure saved subtree continuations. [Offline metrics by depth and family](offline_metrics.csv)

## Native solver evaluation

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pe | 100 / 100 | 0 | 0 | 7.994 | 7.994 | 100 | 1.000 | 1.000 | 0 / 0 / 100 | 0.000 | 0.000 |
| svmrank | 100 / 100 | 0 | 0 | 15.332 | 15.332 | 100 | 0.889 | 0.973 | 35 / 65 / 0 | 5.281 | 0.009 |
| xgboost | 100 / 100 | 0 | 0 | 77.516 | 77.516 | 100 | 0.494 | 1.000 | 8 / 92 / 0 | 66.739 | 0.050 |
| extratrees | 100 / 100 | 0 | 0 | 816.934 | 816.934 | 100 | 0.014 | 0.997 | 0 / 100 / 0 | 740.505 | 62.270 |
| mlp | 100 / 100 | 0 | 0 | 40.017 | 40.017 | 100 | 0.652 | 0.936 | 22 / 78 / 0 | 29.863 | 0.013 |

Solves are sequential and use the original 900-second cap. Wall time includes process startup and model loading. Paired speedup and node ratios use joint proofs. Timed-out cases are charged their cap or observed elapsed time, whichever is greater. [Individual solves](solver_results.csv) · [Frozen benchmark settings](solver_benchmark_manifest.json) · [Native parity](native_parity.json) · [Small exact checks](small_solver_checks.json)

### Original job count

| Original job count | Policy | Proofs | Charged s | Paired speedup | Median nodes / baseline |
| --- | --- | --- | --- | --- | --- |
| 10 | pe | 20/20 | 0.224 | 1.000 | 1.000 |
| 10 | svmrank | 20/20 | 0.207 | 1.076 | 0.914 |
| 10 | xgboost | 20/20 | 0.297 | 0.789 | 1.008 |
| 10 | extratrees | 20/20 | 13.968 | 0.016 | 0.978 |
| 10 | mlp | 20/20 | 0.268 | 0.857 | 0.877 |
| 15 | pe | 12/12 | 6.980 | 1.000 | 1.000 |
| 15 | svmrank | 12/12 | 14.215 | 0.601 | 1.009 |
| 15 | xgboost | 12/12 | 75.460 | 0.123 | 1.119 |
| 15 | extratrees | 12/12 | 748.918 | 0.009 | 1.006 |
| 15 | mlp | 12/12 | 38.604 | 0.187 | 1.015 |
| 8 | pe | 33/33 | 0.346 | 1.000 | 1.000 |
| 8 | svmrank | 33/33 | 0.367 | 0.939 | 0.976 |
| 8 | xgboost | 33/33 | 0.562 | 0.637 | 1.008 |
| 8 | extratrees | 33/33 | 23.474 | 0.014 | 0.990 |
| 8 | mlp | 33/33 | 0.424 | 0.824 | 0.946 |
| 9 | pe | 35/35 | 0.444 | 1.000 | 1.000 |
| 9 | svmrank | 35/35 | 0.542 | 0.865 | 0.956 |
| 9 | xgboost | 35/35 | 1.197 | 0.478 | 0.966 |
| 9 | extratrees | 35/35 | 30.574 | 0.014 | 1.009 |
| 9 | mlp | 35/35 | 0.721 | 0.687 | 0.931 |

### Family

| Family | Policy | Proofs | Charged s | Paired speedup | Median nodes / baseline |
| --- | --- | --- | --- | --- | --- |
| Catanzaro | pe | 9/9 | 1.570 | 1.000 | 1.000 |
| Catanzaro | svmrank | 9/9 | 3.243 | 0.888 | 1.077 |
| Catanzaro | xgboost | 9/9 | 15.400 | 0.448 | 1.067 |
| Catanzaro | extratrees | 9/9 | 203.500 | 0.013 | 1.083 |
| Catanzaro | mlp | 9/9 | 8.359 | 0.558 | 0.904 |
| Crama | pe | 8/8 | 1.630 | 1.000 | 1.000 |
| Crama | svmrank | 8/8 | 2.745 | 0.960 | 0.910 |
| Crama | xgboost | 8/8 | 14.169 | 0.510 | 1.052 |
| Crama | extratrees | 8/8 | 182.138 | 0.014 | 0.980 |
| Crama | mlp | 8/8 | 7.355 | 0.658 | 0.795 |
| Yanasse | pe | 83/83 | 4.794 | 1.000 | 1.000 |
| Yanasse | svmrank | 83/83 | 9.343 | 0.882 | 0.975 |
| Yanasse | xgboost | 83/83 | 47.947 | 0.497 | 0.996 |
| Yanasse | extratrees | 83/83 | 431.296 | 0.014 | 1.000 |
| Yanasse | mlp | 83/83 | 24.302 | 0.662 | 0.946 |

## Reproduction

Run `python -B scripts/run_ssp_students.py pe train` and `python -B scripts/run_ssp_students.py pe benchmark` from the repository root. Build the CMake Release targets `ssp_pe` and `ssp_paper` from `PE-B&B` under `_student_build/pe`. Training artifacts and model hashes are under `models/`.
