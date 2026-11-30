# Standalone PI improvements, C-B&B transfer, and solver routing

## Executive summary

1. **Where standalone savings go.** Expanded MLP PI saved **362.7 s net** across the frozen 100 E11 originals. PE routing and preprocessing proofs accounted for **38/57 wins** and **197.4 of 372.7 s gross savings (53.0%)**. At the material margin 13/27 wins bypassed final PI. The 12 fifteen-job originals contributed 99.6% of the net savings.
2. **Transfer after preprocessing.** On 32 archived E11 PI routes, **13/19** standalone winners stayed winners and **5/13** standalone losers became winners. Geometric mean speedup went from **1.198×** to **1.158×** with joint proofs. The final PI arms still saved **27.6 s** while published PI visited **91.6% fewer nodes** after preprocessing. The historical L12-5 proof loss is a separate tail regression.
3. **Routing.** Learned PI beat PE on 44/75 matched E11 routes at 12 s. The pairwise oracle would switch 26/43 PE routes to learned PI and 10/32 PI routes to PE, saving 7.58 s and adding 1 to the proof count over learned PI at threshold 4. The development-selected threshold of 1 gave 71 proofs and 74.12 final seconds on held-out E11. Threshold 4 gave 70 proofs and 79.80 seconds.

## Experimental methodology and data provenance

The initial cohort is the 100 frozen E11 originals and 14 separate cross-size originals in the C-B&B manifest. The historical PI-only archive adds 16 outcome-blind fresh holdout originals selected by original identity and size/family with seed 42. The 57 standalone winners and 27 material winners are overlapping, outcome-selected subsets of frozen E11. The 19 standalone-winner PI routes and the other 13 frozen PI routes complete the historical four-way set.

I joined on original ID and verified SHA-256 against canonical instance bytes, the catalog, cohort manifests and per-instance CSVs. Dimensions and family agree. Paired C-B&B rows agree on preprocessing time, route, starting bounds and snapshot hash where exported. Proven objectives agree for each original across joined arms. On historical preprocessing proofs the exported objective is the terminal certificate. The historical CSV omits a snapshot hash and starting bounds on these rows.

The expanded standalone PI and separate published standalone PE runs use 900 s. Their recorded platform is Windows on Intel Family 6 Model 154. The archived 14 cross-size runs use 180/300/600 s external caps for 20/25/30 jobs and the earlier MLP. These provide published standalone PI but no expanded standalone MLP or published standalone PE archive. Historical C-B&B uses 60 s for preprocessing and 60 s for final search, with no host CPU metadata in its manifest. The separate PI-only fresh holdout uses 30 s per stage. Absolute time differences across protocols are descriptive. New same-worker comparisons use a 12 s cap for each arm, separate from the 60 s preprocessing cap. The archived standalone PI memo allowance was 5 million entries and the router allowance was 10 million. All new arms use the router allowance and an 8 GiB process memory limit. They ran on Windows 11 with a Qualcomm ARMv8 host and a MinGW x86-64 worker.

A proof beats a timeout. Among jointly proven solves a lower wall time wins. A material win requires at least 50 ms and 10% saved, or an exclusive proof. Timeouts are charged the larger of cap and observed time. Double timeouts contribute to charged sums and are censored as preferences or savings evidence. Joint-proof geometric means omit all timeouts. Time correlations use log speedups, and node reduction equals 1 minus the learned/published node ratio. Uncertainty uses original-level Wilson intervals or 3,000 paired bootstrap draws with seed 42. These intervals reflect variation across originals. Timing repeatability, censoring at other caps and oracle optimism are outside their scope.

[Project summary](PROJECT_SUMMARY.md) · [Experiment index](EXPERIMENTS.md) · [Expanded PI](PI-B%26B/results/pi_depth1_students_expanded_v1/REPORT.md) · [Standalone PE](PE-B%26B/results/pe_depth1_students_v1/REPORT.md) · [C-B&B](router/results/cbb_students_v1/REPORT.md) · [PI-only C-B&B](router/results/cbb_pi_only_v1/REPORT.md) · [Cross-size manifest](PI-B%26B/results/pi_depth1_cross_size_2h_v1/benchmark_manifest.json) · [Joined instance data](investigation/tables/joined_originals.csv) · [Source hashes](investigation/tables/source_hashes.csv)

## Question 1: Where do standalone PI improvements go?


| Historical destination | n | Wins | Material wins | Regressions | Material regressions | Gross savings s | Regression costs s | Net savings s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PE | 43 | 22 | 8 | 21 | 8 | 159.87 | 3.84 | 156.03 |
| PI | 32 | 19 | 14 | 13 | 5 | 175.30 | 6.13 | 169.16 |
| PREPROCESS | 25 | 16 | 5 | 9 | 0 | 37.55 | 0.04 | 37.50 |
| All | 100 | 57 | 27 | 43 | 13 | 372.71 | 10.02 | 362.69 |

PE and preprocessing destinations accounted for 38/57 wins (Wilson 95% interval 53.7%–77.5%), 13/27 material wins, 30/43 regressions, and 53.0% of the gross positive seconds (paired bootstrap interval 5.6%–88.3%). The gross share measures standalone savings that the published control flow cannot directly realize.

Published standalone PE was faster than learned standalone PI on 43/43 PE routes, materially faster on 26, and materially faster on 10/22 of the PE-routed standalone PI winners. The geometric mean PE speedup over learned standalone PI on PE routes was 9.85×. These are descriptive cross-run wall ratios. The matched three-way results provide the relevant routing counterfactual.

### All frozen E11 originals with 15 jobs

All three standalone arms and both historical C-B&B arms proved all 12. The final-time column compares published and learned-both C-B&B. On PE routes the PI-only variant shares the published PE execution.

| Original | Tools / slots | Standalone PI / MLP / PE s | Saving s (%) | Route | Prep s | UB / LB | Final published / learned s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Crama__Tabela2__s2n009 | 20 / 8 | 118.043 / 0.569 / 0.025 | 117.47 (99.5%) | PE | 2.833 | 10 / 9 | 0.543 / 0.714 |
| Yanasse__Tabela3__L1-4 | 15 / 5 | 94.943 / 24.890 / 0.244 | 70.05 (73.8%) | PI | 1.847 | 15 / 10 | 6.399 / 3.395 |
| Yanasse__Tabela3__L2-2 | 15 / 10 | 45.117 / 8.052 / 0.009 | 37.07 (82.2%) | PREPROCESS | 2.621 | 5 / 5* | 0.000 / 0.000 |
| Yanasse__Tabela3__L1-1 | 15 / 5 | 54.271 / 18.354 / 0.297 | 35.92 (66.2%) | PI | 0.965 | 15 / 10 | 2.374 / 1.164 |
| Catanzaro__Tabela1__datB4 | 20 / 6 | 73.865 / 43.895 / 1.182 | 29.97 (40.6%) | PE | 2.598 | 18 / 12 | 41.265 / 54.565 |
| Catanzaro__Tabela1__datB5 | 20 / 6 | 73.479 / 44.805 / 0.285 | 28.67 (39.0%) | PI | 2.773 | 20 / 14 | 24.506 / 16.947 |
| Crama__Tabela1__s2n003 | 20 / 6 | 65.152 / 42.860 / 1.544 | 22.29 (34.2%) | PI | 1.489 | 22 / 15 | 15.779 / 11.955 |
| Yanasse__Tabela3__L1-8 | 15 / 5 | 27.838 / 11.303 / 1.628 | 16.54 (59.4%) | PI | 1.198 | 18 / 13 | 18.951 / 6.048 |
| Yanasse__Tabela3__L3-1 | 15 / 10 | 19.164 / 7.521 / 0.022 | 11.64 (60.8%) | PE | 3.786 | 7 / 5 | 1.170 / 1.952 |
| Yanasse__Tabela3__L2-1 | 15 / 10 | 0.159 / 0.073 / 0.008 | 0.09 (54.3%) | PREPROCESS | 2.897 | 5 / 5* | 0.000 / 0.000 |
| Catanzaro__Tabela1__datB7 | 20 / 6 | 16.877 / 19.852 / 0.036 | -2.97 (-17.6%) | PE | 0.779 | 15 / 12 | 3.032 / 3.472 |
| Yanasse__Tabela3__L1-5 | 15 / 5 | 11.067 / 16.542 / 1.701 | -5.48 (-49.5%) | PI | 1.177 | 18 / 12 | 8.964 / 10.785 |

\* Terminal preprocessing certificate.

The 12 contributed 361.26 s net. Six reached PI, four went to PE, and two proved during preprocessing. The next table shows the largest standalone gains and the new counterfactuals at 12 s. A preprocessing proof has no final arm.

| Original | Standalone saving s | Historical route | Matched route | New PI / learned PI / PE |
| --- | --- | --- | --- | --- |
| Crama__Tabela2__s2n009 | 117.47 | PE | PE | proof 1.129 · proof 0.379 · proof 0.601 |
| Yanasse__Tabela3__L1-4 | 70.05 | PI | PI | proof 6.568 · proof 3.797 · timeout 12.003 |
| Yanasse__Tabela3__L2-2 | 37.07 | PREPROCESS | PREPROCESS | — · — · — |
| Yanasse__Tabela3__L1-1 | 35.92 | PI | PI | proof 2.654 · proof 1.401 · timeout 12.003 |
| Catanzaro__Tabela1__datB4 | 29.97 | PE | PE | proof 8.540 · proof 6.655 · timeout 12.004 |
| Catanzaro__Tabela1__datB5 | 28.67 | PI | PI | timeout 12.007 · timeout 12.006 · timeout 12.004 |
| Crama__Tabela1__s2n003 | 22.29 | PI | PI | timeout 12.004 · timeout 12.005 · timeout 12.005 |
| Yanasse__Tabela3__L1-8 | 16.54 | PI | PI | timeout 12.009 · timeout 12.007 · timeout 12.013 |

Crama `s2n009` illustrates the scale difference. Its 117.47 s standalone saving bypassed final PI, while the same-snapshot saving over PE was 0.22 s. For Catanzaro `datB4`, the archived PE proof took over 40 s. Its matched 12 s run above shows what the competing arms deliver at a much shorter cap.

[Destination CSV](investigation/tables/standalone_destinations.csv) · [Family and size breakdowns](investigation/tables/standalone_subgroups.csv) · [All 12 fifteen-job rows](investigation/tables/frozen_15_jobs.csv) · [Largest standalone improvements](investigation/tables/top_standalone_improvements.csv)

## Question 2: Do improvements survive preprocessing?

### Archived and matched four-way comparisons

On the 32 archived E11 PI routes, **13/19 (68.4%)** standalone winners stayed winners (95% interval 46.0%–84.6%). **5/13 (38.5%)** standalone losers became winners (95% interval 17.7%–64.5%). Of the 14 standalone material winners, ten remained material winners and four fell inside the practical tie band. The 19 standalone-winner routes saved 29.58 final seconds, while the other 13 cost 1.96 seconds. Their sum is the result for the full archived E11 PI route cohort. The matched experiment reran both PI arms from input order and from verified preprocessing with a common cap and worker. Within the tables, win and loss refer to learned PI.
**historical frozen e11 · 32 originals · raw**

| Standalone → post | Win | Loss |
| --- | --- | --- |
| Win | 13 | 6 |
| Loss | 5 | 8 |

**historical frozen e11 · 32 originals · material**

| Standalone → post | Win | Loss | Tie |
| --- | --- | --- | --- |
| Win | 10 | 0 | 4 |
| Loss | 0 | 3 | 2 |
| Tie | 0 | 0 | 13 |

**matched cross size · 3 originals · raw**

| Standalone → post | Double timeout |
| --- | --- |
| Double timeout | 3 |

**matched cross size · 3 originals · material**

| Standalone → post | Double timeout |
| --- | --- |
| Double timeout | 3 |

**matched frozen e11 · 32 originals · raw**

| Standalone → post | Win | Loss | Double timeout |
| --- | --- | --- | --- |
| Win | 11 | 6 | 0 |
| Loss | 5 | 4 | 0 |
| Double timeout | 2 | 1 | 3 |

**matched frozen e11 · 32 originals · material**

| Standalone → post | Win | Loss | Tie | Double timeout |
| --- | --- | --- | --- | --- |
| Win | 5 | 0 | 3 | 0 |
| Loss | 1 | 3 | 1 | 0 |
| Tie | 4 | 0 | 9 | 0 |
| Double timeout | 2 | 1 | 0 | 3 |


| Comparison | n / four proofs | Standalone / post geometric speedup | Time r [95% CI] | Node r [95% CI] | Post net savings s |
| --- | --- | --- | --- | --- | --- |
| historical frozen e11 | 32 / 32 | 1.198× / 1.158× | 0.72 [0.51, 0.86] | 0.72 [0.59, 0.83] | 27.62 |
| matched cross size | 3 / 0 | —× / —× | — [—, —] | — [—, —] | 0.00 |
| matched frozen e11 | 32 / 26 | 1.023× / 1.106× | 0.25 [-0.37, 0.75] | 0.68 [0.45, 0.87] | 3.18 |

![Standalone and post-preprocessing PI speedups](investigation/figures/transfer_speedups.svg)

![Standalone and post-preprocessing PI node reductions](investigation/figures/transfer_nodes.svg)

Archived published PI visited **1,620,454 standalone nodes** and **136,275 post-preprocessing nodes** across the 32 joint proofs. The mean post-preprocessing saving was 0.863 s (paired 95% interval 0.091 to 1.861 s). A tighter feasible incumbent can eliminate work and suppress learned decisions on pruned branches. Persistent runtime and node wins show that useful branch rankings survive. Among 13 wins that survived, the relative speedup increased on 5 and was lower or equal on 8. The correlations are descriptive for paired proofs.


| Comparison | MLP profiles | Feature s | Inference s | Load s | Non-model wall s | Median model share |
| --- | --- | --- | --- | --- | --- | --- |
| historical frozen e11 | 32 | 1.108 | 0.083 | 0.012 | 54.344 | 3.7% |
| matched cross size | 0 | 0.000 | 0.000 | 0.000 | 0.000 | — |
| matched frozen e11 | 28 | 0.338 | 0.022 | 0.006 | 11.121 | 3.4% |

The non-model wall residual includes search, validation, process startup and orchestration. Native stage wall time is exported for the matched runs. Feature extraction dominates measured model costs. Total model overhead is too small to explain most of the drop in absolute standalone savings. The shorter workloads expose raw comparisons to Windows process timing noise.

The MLP scores a job from the instance and current PI prefix. Its input omits the incumbent and certified bound. For a fixed prefix, a tighter incumbent cannot modify the MLP's choice. It can prune the prefix before scoring, which changes which branch decisions are reached and when a new incumbent is found. This explains how the trajectory can change while the scoring function stays fixed. A distribution-specific objective would need to be tested on post-preprocessing trajectories. [PI feature extraction](PI-B%26B/src/paper_ssp/mlp.hpp) · [PI DFS](PI-B%26B/src/paper_ssp/core.hpp)

Of 14 jointly proven runtime losses in historical frozen e11, 5 visited more nodes and 4 would reverse if measured model costs were removed arithmetically with the same search path. This subtraction isolates recorded costs and leaves actual selective-inference behavior open.

Of 10 jointly proven runtime losses in matched frozen e11, 4 visited more nodes and 3 would reverse if measured model costs were removed arithmetically with the same search path. This subtraction isolates recorded costs and leaves actual selective-inference behavior open.


| Archived stratum | n | Post wins | Standalone / post geometric speedup | Median model share |
| --- | --- | --- | --- | --- |
| family Catanzaro | 1 | 1 | 1.640× / 1.446× | 1.9% |
| family Crama | 1 | 1 | 1.520× / 1.320× | 1.9% |
| family Yanasse | 30 | 16 | 1.176× / 1.145× | 3.7% |
| size 8 | 14 | 4 | 1.047× / 0.984× | 3.7% |
| size 9 | 12 | 9 | 1.114× / 1.179× | 3.9% |
| size 15 | 6 | 5 | 1.895× / 1.635× | 2.0% |
| final_difficulty 0.1_to_1s | 22 | 12 | 1.081× / 1.054× | 3.9% |
| final_difficulty 1s_or_more | 7 | 6 | 1.977× / 1.743× | 2.0% |
| final_difficulty under_0.1s | 3 | 0 | 0.791× / 0.894× | 2.9% |

The six 15-job PI routes contributed 98.0% of all archived standalone PI visits in this comparison. They fell from 1,587,745 to 115,495 visits, accounting for 99.2% of the aggregate node reduction under published PI.

The subgroup CSV also stratifies by incumbent gain (input-order UB minus snapshot UB) and certified gap (snapshot UB minus LB). Correlations in groups with only a few observations are unstable.

[Four-way instance rows](investigation/tables/transfer_instances.csv) · [Transition counts](investigation/tables/transfer_transitions.csv) · [Transfer strata](investigation/tables/transfer_subgroups.csv)

## Question 3: Does learned PI change optimal solver routing?

### Three-way solver comparison

The three arms independently replay the same verified bounds and full incumbent sequence for each original. The routing gap is UB − (m − c). It differs from the certified optimality gap UB − LB.

| Cohort | n | Published PI proofs / final s | Learned PI proofs / final s | Published PE proofs / final s | Learned PI speedup over PE on joint proofs |
| --- | --- | --- | --- | --- | --- |
| cross_size | 6 | 1 / 62.29 | 0 / 72.04 | 0 / 72.03 | — |
| frozen_e11 | 75 | 72 / 79.98 | 71 / 75.67 | 68 / 100.89 | 1.052× (n=68) |
| routing_development | 19 | 17 / 34.68 | 18 / 17.45 | 17 / 38.87 | 1.168× (n=17) |


| Cohort | PI beats PE before → after | PE→PI | PI→PE | Material learned wins / losses | Double timeouts after |
| --- | --- | --- | --- | --- | --- |
| cross_size | 1 → 0 | 0 | 0 | 0 / 0 | 6 |
| frozen_e11 | 36 → 44 | 12 | 3 | 18 / 15 | 4 |
| routing_development | 6 → 11 | 5 | 0 | 6 / 5 | 1 |

**cross size preference transitions**

| Published → learned PI vs PE | PI | Double timeout |
| --- | --- | --- |
| PI | 0 | 1 |
| Double timeout | 0 | 5 |

**frozen e11 preference transitions**

| Published → learned PI vs PE | PI | PE | Double timeout |
| --- | --- | --- | --- |
| PI | 32 | 3 | 1 |
| PE | 12 | 24 | 0 |
| Double timeout | 0 | 0 | 3 |

**routing development preference transitions**

| Published → learned PI vs PE | PI | PE | Double timeout |
| --- | --- | --- | --- |
| PI | 6 | 0 | 0 |
| PE | 5 | 7 | 0 |
| Double timeout | 0 | 0 | 1 |


| Cohort | Threshold-4 route | n | Pairwise oracle switches | Material switches | Savings s | Additional proofs |
| --- | --- | --- | --- | --- | --- | --- |
| cross_size | PE | 3 | 0 | 0 | 0.00 | 0 |
| cross_size | PI | 3 | 0 | 0 | 0.00 | 0 |
| frozen_e11 | PE | 43 | 26 | 6 | 6.94 | 1 |
| frozen_e11 | PI | 32 | 10 | 5 | 0.65 | 0 |
| routing_development | PE | 14 | 9 | 5 | 21.82 | 1 |
| routing_development | PI | 5 | 2 | 1 | 0.11 | 0 |

The preferred solver changed on 15/71 E11 originals where both comparisons identified a winner (Wilson 95% interval 13.2%–32.0%).

The E11 oracle switch fraction on PE routes was 26/43 (45.6%–73.6% Wilson 95% interval). 6 switches were material.

The E11 oracle switch fraction on PI routes was 10/32 (18.0%–48.6% Wilson 95% interval). 5 switches were material.

### Policy and threshold comparison

Oracle policies select using observed outcomes and give diagnostic upper bounds. Equivalent outcomes retain a default arm, including double timeouts. All policies charge the observed preprocessing once per original. Final charges and paired intervals use routed originals. Full end-to-end charges also include shared preprocessing-only outcomes.


| Cohort | Policy | Routed proofs / n | All proofs / n | Final charge s | Full end-to-end s | Savings vs published s | Mean savings s [95% CI] |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cross_size | published threshold | 0 / 6 | 6 / 14 | 72.04 | 474.10 | 0.00 | [0.000, 0.000] |
| cross_size | learned pi at 4 | 0 / 6 | 6 / 14 | 72.03 | 474.10 | 0.01 | [0.000, 0.000] |
| cross_size | learned pi at dev 1 | 0 / 6 | 6 / 14 | 72.04 | 474.10 | 0.00 | [0.000, 0.000] |
| cross_size | oracle published pi pe | 1 / 6 | 7 / 14 | 62.29 | 464.36 | 9.74 | [0.000, 4.872] |
| cross_size | oracle learned pi pe | 0 / 6 | 6 / 14 | 72.03 | 474.10 | 0.01 | [0.000, 0.000] |
| cross_size | oracle all | 1 / 6 | 7 / 14 | 62.29 | 464.35 | 9.75 | [0.000, 4.872] |
| frozen_e11 | published threshold | 71 / 75 | 96 / 100 | 82.98 | 134.22 | 0.00 | [0.000, 0.000] |
| frozen_e11 | learned pi at 4 | 70 / 75 | 95 / 100 | 79.80 | 131.04 | 3.18 | [-0.055, 0.146] |
| frozen_e11 | learned pi at dev 1 | 71 / 75 | 96 / 100 | 74.12 | 125.36 | 8.86 | [-0.028, 0.324] |
| frozen_e11 | oracle published pi pe | 72 / 75 | 97 / 100 | 76.01 | 127.25 | 6.97 | [0.022, 0.212] |
| frozen_e11 | oracle learned pi pe | 71 / 75 | 96 / 100 | 72.22 | 123.46 | 10.76 | [-0.003, 0.348] |
| frozen_e11 | oracle all | 72 / 75 | 97 / 100 | 68.93 | 120.18 | 14.04 | [0.059, 0.378] |
| routing_development | published threshold | 17 / 19 | 21 / 23 | 38.85 | 60.50 | 0.00 | [0.000, 0.000] |
| routing_development | learned pi at 4 | 17 / 19 | 21 / 23 | 38.68 | 60.33 | 0.17 | [-0.002, 0.025] |
| routing_development | learned pi at dev 1 | 18 / 19 | 22 / 23 | 16.89 | 38.54 | 21.95 | [0.018, 2.843] |
| routing_development | oracle published pi pe | 18 / 19 | 22 / 23 | 31.73 | 53.38 | 7.12 | [0.007, 1.102] |
| routing_development | oracle learned pi pe | 18 / 19 | 22 / 23 | 16.76 | 38.40 | 22.09 | [0.027, 2.849] |
| routing_development | oracle all | 18 / 19 | 22 / 23 | 16.75 | 38.40 | 22.10 | [0.027, 2.850] |

Development selected **1** by maximizing proofs, then minimizing elapsed time charged at the common cap for each timeout, then preferring the threshold closest to 4 and finally the lower threshold in an exact tie. Candidates are the observed development gaps, the all-PI endpoint, and 4. Frozen E11 and cross-size results at the selected threshold are held-out evaluations. Other threshold rows are retrospective sensitivity points.

For held-out E11, threshold 1 changed the proof count by +1 and saved 5.68 s versus learned PI at threshold 4. The paired 95% interval for mean savings was [-0.009, 0.239] s per routed original.

Threshold 1 recovered a proof on held-out E11, and the runtime interval includes zero. Learned PI and PE both timed out on all six cross-size routes. The cross-size caps leave the case for changing hard-instance routing unresolved.


| Cohort | Threshold | Learned PI routes | Proofs / n | Final charge s |
| --- | --- | --- | --- | --- |
| cross_size | 1 | 6 | 0 / 6 | 72.04 |
| cross_size | 4 | 3 | 0 / 6 | 72.03 |
| frozen_e11 | 0 | 74 | 71 / 75 | 75.89 |
| frozen_e11 | 1 | 65 | 71 / 75 | 74.12 |
| frozen_e11 | 2 | 48 | 71 / 75 | 74.13 |
| frozen_e11 | 3 | 42 | 71 / 75 | 74.25 |
| frozen_e11 | 4 | 32 | 70 / 75 | 79.80 |
| frozen_e11 | 5 | 24 | 68 / 75 | 98.64 |
| frozen_e11 | 6 | 19 | 68 / 75 | 98.52 |
| frozen_e11 | 7 | 14 | 68 / 75 | 98.72 |
| frozen_e11 | 8 | 7 | 68 / 75 | 99.40 |
| routing_development | 1 | 13 | 18 / 19 | 16.89 |
| routing_development | 4 | 5 | 17 / 19 | 38.68 |


| E11 routing gap | n | Learned PI wins | Published PE wins | Double timeouts |
| --- | --- | --- | --- | --- |
| -2 | 1 | 1 | 0 | 0 |
| 1 | 9 | 4 | 5 | 0 |
| 2 | 17 | 8 | 9 | 0 |
| 3 | 6 | 4 | 2 | 0 |
| 4 | 10 | 9 | 1 | 0 |
| 5 | 8 | 6 | 2 | 0 |
| 6 | 5 | 2 | 2 | 1 |
| 7 | 5 | 1 | 4 | 0 |
| 8 | 7 | 3 | 1 | 3 |
| 9 | 2 | 1 | 1 | 0 |
| 10 | 3 | 3 | 0 | 0 |
| 11 | 1 | 1 | 0 | 0 |
| 14 | 1 | 1 | 0 | 0 |

[Matched solver rows](investigation/tables/matched_three_way.csv) · [Preference transitions and material margins](investigation/tables/solver_preference_transitions.csv) · [Policy table](investigation/tables/routing_policies.csv) · [Threshold sensitivity](investigation/tables/threshold_sensitivity.csv) · [Routing strata and joint-proof speedups](investigation/tables/routing_subgroups.csv)

## Additional controlled experiments

The historical pair journals and legacy router counterfactual archives referenced by manifests were unavailable in this checkout. I regenerated preprocessing snapshots with the existing enriched HGS, PE-short and PI-H stages, 60 s preprocessing cap, 1 ms short stage limits and HGS seed 42. Each unresolved original received three final solves. Historical or current PI routes also received two standalone PI solves. One native executable handles all five modes. The arm order is seeded by 42861 plus the original’s manifest index. Only one native solve runs at a time. The study-local worker adds counters, standalone input-order initialization, and optional tracing. Snapshot schema, bound evidence and KTNS witnesses are verified by the existing router. The worker also validates the incumbent using KTNS and IGA. We check the native snapshot/initial-state attestation and final feasible witnesses. Watchdog timeouts may lack counters and native attestation.

| Cohort | Processed | Preprocessing proofs | Preprocessing timeouts | PI routes | PE routes | Changed destination |
| --- | --- | --- | --- | --- | --- | --- |
| cross_size | 14 | 6 | 2 | 3 | 3 | 1 |
| frozen_e11 | 100 | 25 | 0 | 32 | 43 | 0 |
| routing_development | 23 | 4 | 0 | 5 | 14 | — |

The archived variant comparison charges the shared preprocessing once. The PI-only column uses the saved learned PI arm on PI routes and the published arm everywhere else, matching the historical PI-only study’s reuse rule.

| Archived cohort | Variant | Proofs / n | Final charge s | End-to-end charge s |
| --- | --- | --- | --- | --- |
| cross_size | published | 8 / 14 | 336.90 | 651.70 |
| cross_size | learned PI and PE | 7 / 14 | 387.87 | 702.67 |
| cross_size | learned PI only | 7 / 14 | 382.40 | 697.20 |
| frozen_e11 | published | 100 / 100 | 132.76 | 173.88 |
| frozen_e11 | learned PI and PE | 100 / 100 | 120.22 | 161.34 |
| frozen_e11 | learned PI only | 100 / 100 | 105.14 | 146.25 |

The development roster comes from the existing 102 PI validation originals. It includes all five 15-job originals and six each at 8, 9 and 10 jobs sampled by seed, with frozen evaluation and cross-size IDs and hashes excluded. The historical, outcome-blind fresh holdout had one PI route and zero PE routes. Its lone paired PI replay proved in 16.686 s with published PI and 21.096 s with learned PI, with 1.381× as many learned nodes. The primary matched replays cover both routing sides.

The study-local worker and a fresh uninstrumented build agreed on proof status, objective, bound, nodes and final witness on all six pilot solver checks. [Verification log](investigation/verification.log)

[Primary replay manifest](investigation/matched/manifest.json) · [Matched console](investigation/matched_console.log) · [Development manifest](investigation/development/manifest.json) · [All replay results](investigation/tables/matched_all_originals.csv)

## Instance-level regression analysis

**Yanasse__Tabela4__L12-5**, 20 jobs, 25 tools, 15 slots. The archived starting UB and LB were 15 and 10. Published PI proved objective 15 in 14.506 s after visiting 3,141 nodes. Expanded MLP PI timed out, costing 45.50 final seconds and one proof. The historical watchdog result has no native nodes or counters. The original standalone cross-size comparison timed out for both published PI and the earlier MLP at 180 s.

The targeted trace reused the newly verified snapshot `00dd5a99c1402aab4dd2fc6ca95ef27e6ed98bf5ff3c0eec87374b57344f9a42` with UB 15 and LB 10. Both arms had a 60 s outer watchdog and a 59 s internal final-stage limit so the worker could return its diagnostics.

| Arm | Status | Final UB | Charged / native s | Nodes | Bound / MST evaluations | Feature / inference / load s | Strict incumbent changes (UB @ nodes) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pi | PROVEN | 15 | 14.797 / 14.611 | 3141 | 3141 / 40601 | 0.000 / 0.000 / 0.000 | None |
| mlp | TIME_LIMIT | 15 | 60.000 / 59.005 | 13131 | 13131 / 154329 | 0.619 / 0.025 / 0.001 | None |

The published replay reproduced the archived 3,141-node proof. Learned PI visited 4.18× that count before timing out and spent 0.644 s in measured model work. Its native stage after subtracting that work took 58.360 s. Neither arm improved the starting UB of 15. The extra bound work at a fixed UB and small model cost implicate the branching trajectory. The learned node count is a lower bound on its full proof effort. The original archived witness is unavailable, and the replay used the original fixed weights.

[Diagnostic manifest](investigation/diagnostic/manifest.json) · [Full diagnostic trace](investigation/diagnostic/000_results.json) · [Diagnostic CSV](investigation/tables/regression_replay.csv)

## Limitations and unresolved questions

- The historic witness for L12-5 and the other archived pairs is unavailable. Timed short stages and different hardware can yield another snapshot. The new triples control the starting state within each original and preserve their own identities.
- Each timing is a single observation. Very short raw differences are sensitive to startup and host variability. The 12 s cap censors several cases with longer-cap proofs in the archive. The cross-size route count is small.
- The development sample has only five 15-job originals and no larger cases. It establishes a held-out threshold comparison at the tested cap. A better cutoff for hard cases or a different cap remains open.
- The native stage timer includes work besides tree traversal. Subtracting measured feature, inference and setup costs does not identify the counterfactual effect of selective inference, a new training distribution, or a new learning objective.

## Conclusions and recommended next experiments

The strongest explanation combines bypassed PI branching with a much smaller search after preprocessing. Useful learned PI branching survives on many routes, and total measured inference costs explain little of the aggregate savings that disappear. The L12-5 proof loss and fresh holdout loss make difficult-case robustness a separate priority. The preference reversals support using learned PI versus published PE as the target for any router intended to dispatch learned PI. The held-out threshold comparison limits what can be claimed for a threshold change. The next comparison should measure higher-cap matched solves on independently selected unresolved routes. Evaluate a proof-first, cost-sensitive selector alongside a selective-inference gate, and measure tail proof losses before changing the PI training distribution or objective.

## Reproduction instructions

Run from the repository root with Python 3.13 and MinGW g++ on PATH. These commands write only inside the investigation directory except for the root report.

```powershell
python -B investigation/build_worker.py
python -B investigation/replay.py --pilot
python -B investigation/replay.py
python -B investigation/replay.py --diagnostic
python -B investigation/replay.py --development
python -B investigation/report.py
python -B investigation/verify.py --native-parity
```

Use a separate copy of the investigation output directories for a timing replication. The runner checks manifests before resuming and uses completed original records as its resume boundary. The manifests pin commands, worker, generated sources, model hashes, caps, roster, and seed. Per-original preprocessing and result JSON files record snapshot identities and executed order. [Worker generator](investigation/build_worker.py) · [Replay driver](investigation/replay.py) · [Analysis](investigation/analyze.py) · [Report generator](investigation/report.py) · [Compiler](investigation/compiler.txt) · [Verification script](investigation/verify.py)
