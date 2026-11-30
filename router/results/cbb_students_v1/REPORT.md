# C-B&B with learned PI and PE branching

**114/114** frozen pairs have completed.
Published C-B&B proved **108** originals in **825.576** charged seconds. Learned C-B&B proved **107** in **864.005** charged seconds.

Both arms use the published preprocessing stages, independent enriched HGS, and the published solver-selection threshold. Each original is preprocessed once. Both arms receive the same certified lower bound and feasible incumbent, and the measured preprocessing time is charged once to each arm. Learned C-B&B replaces only branching in the selected final solver. Search bounds, dominance, and route choice are shared. Both students were trained on standalone trajectories with input-order initialization. This experiment evaluates their transfer to post-preprocessing incumbents.

The selected PI model is **mlp** and the selected PE model is **xgboost**, using the highest mean gain on their respective offline validation splits. Models were frozen before any C-B&B benchmark outcome was opened.

The experiment uses the original 100 frozen E11 test instances and the separate 14-instance cross-size cohort. Preprocessing and final search each have a 60-second cap. Pairs run sequentially, alternating arm order. This C-B&B implementation has documented conventions where the published algorithm leaves details open.

## Full pipeline

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 108 / 114 | 6 | 0 | 825.576 | 825.576 | 108 | 1.000 | 1.000 | 0 / 0 / 114 | 0.000 | 0.000 |
| learned_cbb | 107 / 114 | 7 | 0 | 864.005 | 864.005 | 107 | 1.015 | 1.000 | 27 / 50 / 37 | 18.260 | 0.052 |

Preprocessing proofs are shared by construction and add no evidence about learned branching.

| Route | Published outcome | Originals |
| --- | --- | --- |
| PE | PROVEN | 44 |
| PE | TIME_LIMIT | 2 |
| PI | PROVEN | 33 |
| PI | TIME_LIMIT | 3 |
| PREPROCESS | PREPROCESS_PROVEN | 31 |
| PREPROCESS | TIME_LIMIT | 1 |

## Full pipeline by cohort

### frozen_e11

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 100 / 100 | 0 | 0 | 173.875 | 173.875 | 100 | 1.000 | 1.000 | 0 / 0 / 100 | 0.000 | 0.000 |
| learned_cbb | 100 / 100 | 0 | 0 | 161.336 | 161.336 | 100 | 1.018 | 1.000 | 27 / 48 / 25 | 14.007 | 0.051 |

Learned branching saved a mean of 0.125 charged seconds per original across this cohort. The paired 95% bootstrap interval was [-0.285, 0.538] seconds.

### cross_size

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 8 / 14 | 6 | 0 | 651.701 | 651.701 | 8 | 1.000 | 1.000 | 0 / 0 / 14 | 0.000 | 0.000 |
| learned_cbb | 7 / 14 | 7 | 0 | 702.669 | 702.669 | 7 | 0.981 | 1.000 | 0 / 2 / 12 | 4.254 | 0.001 |

## Final search by route

### All routed originals

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 77 / 82 | 5 | 0 | 469.664 | 469.664 | 77 | 1.000 | 1.000 | 0 / 0 / 82 | 0.000 | 0.000 |
| learned_cbb | 76 / 82 | 6 | 0 | 508.093 | 508.093 | 76 | 0.995 | 1.000 | 27 / 50 / 5 | 18.260 | 0.052 |

Across 82 originals, published-only and learned-only proof counts were 1 and 0. Mean charged seconds saved by learned branching per original were -0.469. The paired 95% bootstrap interval was [-1.895, 0.508] seconds.

### Routed to PI

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 33 / 36 | 3 | 0 | 277.688 | 277.688 | 33 | 1.000 | 1.000 | 0 / 0 / 36 | 0.000 | 0.000 |
| learned_cbb | 32 / 36 | 4 | 0 | 295.562 | 295.562 | 32 | 1.158 | 0.801 | 18 / 15 / 3 | 1.191 | 0.012 |

Across 36 originals, published-only and learned-only proof counts were 1 and 0. Mean charged seconds saved by learned branching per original were -0.497. The paired 95% bootstrap interval was [-3.602, 1.435] seconds.

### Routed to PE

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 44 / 46 | 2 | 0 | 191.976 | 191.976 | 44 | 1.000 | 1.000 | 0 / 0 / 46 | 0.000 | 0.000 |
| learned_cbb | 44 / 46 | 2 | 0 | 212.531 | 212.531 | 44 | 0.891 | 1.000 | 9 / 35 / 2 | 17.069 | 0.041 |

Across 46 originals, published-only and learned-only proof counts were 0 and 0. Mean charged seconds saved by learned branching per original were -0.447. The paired 95% bootstrap interval was [-1.185, -0.025] seconds.

### frozen_e11

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 75 / 75 | 0 | 0 | 132.763 | 132.763 | 75 | 1.000 | 1.000 | 0 / 0 / 75 | 0.000 | 0.000 |
| learned_cbb | 75 / 75 | 0 | 0 | 120.224 | 120.224 | 75 | 0.998 | 1.000 | 27 / 48 / 0 | 14.007 | 0.051 |

Across 75 originals, published-only and learned-only proof counts were 0 and 0. Mean charged seconds saved by learned branching per original were 0.167. The paired 95% bootstrap interval was [-0.409, 0.719] seconds.

### cross_size

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 2 / 7 | 5 | 0 | 336.900 | 336.900 | 2 | 1.000 | 1.000 | 0 / 0 / 7 | 0.000 | 0.000 |
| learned_cbb | 1 / 7 | 6 | 0 | 387.869 | 387.869 | 1 | 0.804 | 1.000 | 0 / 2 / 5 | 4.254 | 0.001 |

Across 7 originals, published-only and learned-only proof counts were 1 and 0. Mean charged seconds saved by learned branching per original were -7.281.

## Cross-size instance outcomes

| Original | Jobs | Route | Published outcome / wall s | Learned outcome / wall s |
| --- | --- | --- | --- | --- |
| Yanasse__Tabela4__L15-8 | 20 | PREPROCESS | PREPROCESS_PROVEN / 11.235 | PREPROCESS_PROVEN / 11.235 |
| Yanasse__Tabela4__L18-7 | 20 | PE | TIME_LIMIT / 83.647 | TIME_LIMIT / 83.648 |
| Yanasse__Tabela4__L3-4 | 20 | PI | TIME_LIMIT / 71.928 | TIME_LIMIT / 71.926 |
| Yanasse__Tabela4__L13-8 | 20 | PI | TIME_LIMIT / 93.758 | TIME_LIMIT / 93.759 |
| Yanasse__Tabela4__L7-8 | 20 | PE | PROVEN / 38.746 | PROVEN / 44.215 |
| Yanasse__Tabela4__L23-6 | 25 | PREPROCESS | PREPROCESS_PROVEN / 31.812 | PREPROCESS_PROVEN / 31.812 |
| Yanasse__Tabela4__L23-8 | 25 | PREPROCESS | PREPROCESS_PROVEN / 27.141 | PREPROCESS_PROVEN / 27.141 |
| Catanzaro__Tabela1__datC4 | 30 | PREPROCESS | TIME_LIMIT / 60.019 | TIME_LIMIT / 60.019 |
| Yanasse__Tabela4__L18-3 | 20 | PI | TIME_LIMIT / 84.444 | TIME_LIMIT / 84.444 |
| Yanasse__Tabela4__L6-7 | 20 | PREPROCESS | PREPROCESS_PROVEN / 9.343 | PREPROCESS_PROVEN / 9.343 |
| Yanasse__Tabela4__L10-5 | 20 | PREPROCESS | PREPROCESS_PROVEN / 10.869 | PREPROCESS_PROVEN / 10.869 |
| Yanasse__Tabela4__L7-1 | 20 | PE | TIME_LIMIT / 77.094 | TIME_LIMIT / 77.094 |
| Yanasse__Tabela4__L16-4 | 20 | PREPROCESS | PREPROCESS_PROVEN / 15.186 | PREPROCESS_PROVEN / 15.186 |
| Yanasse__Tabela4__L12-5 | 20 | PI | PROVEN / 36.479 | TIME_LIMIT / 81.978 |

Timeouts are charged the applicable cap or observed elapsed time, whichever is greater. Paired speedup is the geometric mean over joint proofs. Node ratios use joint proofs with nonzero published node counts. The 1 ms short stages and operating system timing can affect the absolute preprocessing outcomes. Both arms for each original start from one shared snapshot.

[Solver results](solver_results.csv) · [Frozen experiment manifest](benchmark_manifest.json)

Rerun or resume from the repository root with `python -B scripts/run_cbb_students.py benchmark` after building the Release `ssp_router` target under `_student_build/router`.
