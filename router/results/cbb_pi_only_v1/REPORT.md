# C-B&B with learned PI and published PE

Completed **86** paired originals. Both arms use the same published preprocessing and routing threshold. Only the final PI branch rule changes. The learned arm uses the expanded PI **MLP**. PE routes and preprocessing proofs share one observed execution across the two arms.

The main cohort contains all frozen E11 originals on which learned standalone PI proved optimality and beat published PI in proof status or measured first-round wall time. This deliberately favors standalone wins. The C-B&B measurements reuse the saved paired arms on PI routes, where the earlier learned arm already used this exact PI model. On PE routes this analysis uses the published arm for both policies. The historical final cap was 60 seconds.

The fresh holdout was selected without using solver outcomes, with seed 42 and family rotation at 10, 15, 20 and 25 jobs. It excludes all originals used for either set of models, the frozen E11 originals and the earlier cross-size cohort by original ID or content identity. Each fresh original was preprocessed once under a 30-second cap. PI arms were replayed with matched 30-second final caps and alternating order.

The other frozen PI routes are all remaining E11 originals that reached final PI in the saved C-B&B benchmark. This comparison reuses their 60-second paired runs. [PI-route comparison cohort](pi_route_control_manifest.json)

## Standalone PI winners

57 originals, with 19 PI routes, 22 PE routes and 16 preprocessing-only outcomes.

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 57 / 57 | 0 | 0 | 148.174 | 148.174 | 57 | 1.000 | 1.000 | 0 / 0 / 57 | 0.000 | 0.000 |
| learned_cbb | 57 / 57 | 0 | 0 | 118.592 | 118.592 | 57 | 1.076 | 1.000 | 13 / 6 / 38 | 0.895 | 0.007 |

### PI final search

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 19 / 19 | 0 | 0 | 72.081 | 72.081 | 19 | 1.000 | 1.000 | 0 / 0 / 19 | 0.000 | 0.000 |
| learned_cbb | 19 / 19 | 0 | 0 | 42.499 | 42.499 | 19 | 1.339 | 0.752 | 13 / 6 / 0 | 0.895 | 0.007 |

Among 19 PI routes, exclusive proof counts were 0 for published PI and 0 for learned PI. Learned PI used 1.557 fewer charged seconds per PI route on average.

## Fresh holdout

16 originals, with 1 PI routes, 0 PE routes and 15 preprocessing-only outcomes.

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 13 / 16 | 3 | 0 | 144.859 | 144.859 | 13 | 1.000 | 1.000 | 0 / 0 / 16 | 0.000 | 0.000 |
| learned_cbb | 13 / 16 | 3 | 0 | 149.269 | 149.269 | 13 | 0.984 | 1.381 | 0 / 1 / 15 | 0.387 | 0.000 |

### PI final search

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 1 / 1 | 0 | 0 | 16.686 | 16.686 | 1 | 1.000 | 1.000 | 0 / 0 / 1 | 0.000 | 0.000 |
| learned_cbb | 1 / 1 | 0 | 0 | 21.096 | 21.096 | 1 | 0.791 | 1.381 | 0 / 1 / 0 | 0.387 | 0.000 |

Among 1 PI routes, exclusive proof counts were 0 for published PI and 0 for learned PI. Learned PI used 4.410 more charged seconds per PI route on average.

## Other frozen E11 PI routes

13 originals, with 13 PI routes, 0 PE routes and 0 preprocessing-only outcomes.

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 13 / 13 | 0 | 0 | 14.081 | 14.081 | 13 | 1.000 | 1.000 | 0 / 0 / 13 | 0.000 | 0.000 |
| learned_cbb | 13 / 13 | 0 | 0 | 16.040 | 16.040 | 13 | 0.957 | 0.968 | 5 / 8 / 0 | 0.296 | 0.005 |

### PI final search

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 13 / 13 | 0 | 0 | 11.089 | 11.089 | 13 | 1.000 | 1.000 | 0 / 0 / 13 | 0.000 | 0.000 |
| learned_cbb | 13 / 13 | 0 | 0 | 13.047 | 13.047 | 13 | 0.937 | 0.968 | 5 / 8 / 0 | 0.296 | 0.005 |

Among 13 PI routes, exclusive proof counts were 0 for published PI and 0 for learned PI. Learned PI used 0.151 more charged seconds per PI route on average.

## Material standalone PI winners

27 originals, with 14 PI routes, 8 PE routes and 5 preprocessing-only outcomes.

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 27 / 27 | 0 | 0 | 140.708 | 140.708 | 27 | 1.000 | 1.000 | 0 / 0 / 27 | 0.000 | 0.000 |
| learned_cbb | 27 / 27 | 0 | 0 | 111.092 | 111.092 | 27 | 1.175 | 0.765 | 12 / 2 / 13 | 0.859 | 0.005 |

### PI final search

| Policy | Proven / runs | Timeouts | Errors | Elapsed s | Charged s | Joint proofs | Paired speedup | Median nodes / baseline | Wins / losses / ties | Feature + score s | Model load s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| published_cbb | 14 / 14 | 0 | 0 | 71.210 | 71.210 | 14 | 1.000 | 1.000 | 0 / 0 / 14 | 0.000 | 0.000 |
| learned_cbb | 14 / 14 | 0 | 0 | 41.594 | 41.594 | 14 | 1.516 | 0.635 | 12 / 2 / 0 | 0.859 | 0.005 |

Among 14 PI routes, exclusive proof counts were 0 for published PI and 0 for learned PI. Learned PI used 2.115 fewer charged seconds per PI route on average.

The material-win subset requires at least 50 ms and 10% standalone savings, or a standalone proof advantage. Cohorts use different selection rules and caps. Read their results separately. [Per-original results](solver_results.csv) · [Frozen cohort and model](benchmark_manifest.json)

Reproduce or resume from the repository root with `python -B scripts/run_cbb_pi_only.py benchmark` using the existing Release C-B&B worker and prior paired archive.
