# E11 Depth-1 dataset audit

The combined archives yielded **39,373 distinct complete evolving-incumbent states**. The expected count is 39,373 and the observed difference is +0. Published PI belongs to the exact minimum-cost tie set in **79.68%** of 39,373 comparable states. Exact best-cost ties occur in **44.26%** of 39,373 states.

## Inputs and validation

The combined dataset is the canonical-key union described in the 12-hour run review. The audit streams the three saved JSONL archives and honors the 12-hour committed byte offsets. Calibration rows represent the shared pilot/calibration states and both source memberships are preserved. Counts by run and raw parent trajectory can therefore overlap. [Run review](../online/generation_12h_v1/RUN_REVIEW.md) · [Pilot labels](../online/completed_labels.jsonl) · [Calibration labels](../online/instance_cap_calibration/completed_labels.jsonl) · [12-hour labels](../online/generation_12h_v1/completed_labels.jsonl)

| Source | Archive rows | Complete-file rows | Censored | Invalid | Valid complete rows | Distinct states seen | Representatives retained |
| --- | --- | --- | --- | --- | --- | --- | --- |
| instance_cap_calibration | 1,424 | 1,341 | 83 | 0 | 1,341 | 1,341 | 1,341 |
| pilot | 161 | 161 | 0 | 0 | 161 | 161 | 0 |
| generation_12h_v1 | 38,304 | 38,032 | 272 | 0 | 38,032 | 38,032 | 38,032 |
| Combined | 39,889 | 39,534 | 355 | 0 | 39,534 | 39,373 | 39,373 |

Across the union, 161 duplicate complete rows were collapsed, 0 conflicting canonical keys were found, and 0 rows had out-of-scope provenance inside the inspected files. The fixed-optimum A1/A2 archives were outside the input paths. The two historical archives use [the online collector](../../../scripts/run_pi_depth1_online_data_v1.py) and the campaign uses [the 12-hour writer and committed reader](../../../scripts/pi_depth1_generation_12h.py).

| Censored source | Saved reason | Actual PI fallback flag | Excluded rows |
| --- | --- | --- | --- |
| generation_12h_v1 | PARENT_DEADLINE | False | 43 |
| generation_12h_v1 | TIME_LIMIT | True | 229 |
| instance_cap_calibration | TIME_LIMIT | True | 83 |

The archive validation logged 0 invalid entries. Checks covered saved status, original numeric job IDs, ordered remaining and Q1 candidate IDs, finite nonnegative integer costs, saved tie summaries, parent metadata, and recomputed canonical state keys.

## Schema and provenance

- Each complete `Q1` vector has one `{job, Q1}` object per recorded remaining job. A forced candidate starts from the saved incumbent objective and solution. The probe counts its root and runs published PI on the descendants, visits insertion positions in ascending order, and can improve its own incumbent during the continuation. [Online continuation](../../../src/paper_ssp/online_depth1.hpp)
- The published selector maximizes the minimum number of tools in the union of the candidate's tool set and each prefix job's tool set. It breaks ties by the first job in ascending remaining-job order. Saved `PI_job` was independently verified on 39,534 complete archive rows before deduplication. Reconstruction from the selector was needed on 0 rows. The teacher preserves PI when PI is an exact minimizer and otherwise chooses the lowest minimizing ID. [PI selector](../../../src/paper_ssp/core.hpp) · [Decision encoding](../../../src/paper_ssp/depth1.hpp)
- `state_sha256` uses the repository's `state_key`, which hashes dimensions, capacity and the ordered requirements matrix together with the ordered prefix, incumbent objective and exact solution witness, and fixed policy, insertion-order and root-counting conventions. [Canonical state identity](../../../scripts/run_pi_depth1_online_data_v1.py)
- Archive `parent_id` maps to the original benchmark `instance_id` in the catalog. Parent metadata came from the historical `parents.jsonl` files and the 12-hour `attempts.jsonl`. The saved `trajectory_id` can recur in the historical archives, where `raw_trace` identifies the run-specific observation. [Benchmark catalog](../../../data/catalog.csv)
- Saved `features` has one row per candidate in `remaining` order. The 31 columns reproduce the native feature list and the Python training schema. They use the instance, prefix, candidate tools and remaining-job tools, including PI's score, rank and margin. The historical MLP loader reads `*_decisions.jsonl` in its separate campaign and uses `remaining` and `features` in this same paired order. The audit uses the online collector's state key for evolving incumbents. [Native features](../../../src/paper_ssp/mlp.hpp) · [Training schema and loader](../../../scripts/pi_mlp_training.py) · [Training row normalization](../../../scripts/run_pi_depth1_mlp_campaign_v1.py)

## Teacher gain and ambiguity

All means and fractions weight each state equally. Percentiles linearly interpolate sorted values at index (n − 1)p. Gain thresholds and near-best membership are compared with integer arithmetic. The second-best statistic includes ties and is undefined with fewer than two candidates.

| Metric | Value | Defined n | Undefined n |
| --- | --- | --- | --- |
| Exact PI agreement | 31,371 (79.68%) | 39,373 | 0 |
| Gain mean | 8.43% | 39,373 | 0 |
| Gain median | 0.00% | 39,373 | 0 |
| Gain p10 | 0.00% | 39,373 | 0 |
| Gain p90 | 40.37% | 39,373 | 0 |
| Gain > 0% | 8,002 (20.32%) | 39,373 | 0 |
| Gain > 5% | 7,529 (19.12%) | 39,373 | 0 |
| Gain > 10% | 7,040 (17.88%) | 39,373 | 0 |
| Gain > 25% | 5,250 (13.33%) | 39,373 | 0 |
| Gain > 50% | 2,447 (6.21%) | 39,373 | 0 |
| Sum of counterfactual PI continuations | 4,729,030 | 39,373 | 0 |
| Sum of counterfactual teacher continuations | 2,212,709 | 39,373 | 0 |
| At least two exact minimizers | 17,426 (44.26%) | 39,373 | 0 |
| Gap min | 0.00% | 39,373 | 0 |
| Gap mean | 122.12% | 39,373 | 0 |
| Gap median | 12.94% | 39,373 | 0 |
| Gap p10 | 0.00% | 39,373 | 0 |
| Gap p90 | 210.00% | 39,373 | 0 |
| Gap max | 296266.67% | 39,373 | 0 |

The two sums describe counterfactual continuations from saved states. Actual end-to-end solver savings were outside the scope of this audit. Different states can represent overlapping tree work. [Gain histogram](teacher_gain_hist.png) · [Gap histogram](best_second_gap_hist.png) · [Per-state metrics](state_metrics.csv)

| Cost within | Mean candidates per state | Mean fraction per state | Defined n | Undefined n |
| --- | --- | --- | --- | --- |
| Exact best | 1.6868 | 43.60% | 39,373 | 0 |
| 5% of best | 1.7166 | 44.15% | 39,373 | 0 |
| 10% of best | 1.7538 | 44.82% | 39,373 | 0 |
| 20% of best | 1.8425 | 46.53% | 39,373 | 0 |

| Candidates per state | States | Share of states | Defined n | Undefined n |
| --- | --- | --- | --- | --- |
| 2 | 5,172 | 13.14% | 39,373 | 0 |
| 3 | 9,074 | 23.05% | 39,373 | 0 |
| 4 | 8,611 | 21.87% | 39,373 | 0 |
| 5 | 5,968 | 15.16% | 39,373 | 0 |
| 6 | 4,196 | 10.66% | 39,373 | 0 |
| 7 | 2,887 | 7.33% | 39,373 | 0 |
| 8 | 2,005 | 5.09% | 39,373 | 0 |
| 9 | 1,007 | 2.56% | 39,373 | 0 |
| 10 | 336 | 0.85% | 39,373 | 0 |
| 11 | 85 | 0.22% | 39,373 | 0 |
| 12 | 25 | 0.06% | 39,373 | 0 |
| 13 | 7 | 0.02% | 39,373 | 0 |

## Coverage

PI and gap entries show defined and undefined counts. The group CSV includes all gain thresholds, near-best summaries and raw before/after counts by source run, family, original instance, saved parent ID and raw parent trace. [Full group summary](group_summary.csv) · [Gain by remaining jobs](gain_by_remaining_jobs.png) · [State counts by remaining jobs](state_count_by_remaining_jobs.png)

| Group | States | PI n / undef. | Agreement | Mean gain | Median gain | Gain p10 / p90 | Best tied | Gap n / undef. | Median gap | Gap p10 / p90 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Remaining jobs 2-4 | 22,857 | 22,857 / 0 | 89.46% | 4.11% | 0.00% | 0.00% / 4.55% | 44.63% | 22,857 / 0 | 23.64% | 0.00% / 300.00% |
| Remaining jobs 5-6 | 10,164 | 10,164 / 0 | 68.80% | 12.55% | 0.00% | 0.00% / 50.00% | 42.55% | 10,164 / 0 | 9.23% | 0.00% / 200.00% |
| Remaining jobs 7-10 | 6,235 | 6,235 / 0 | 62.44% | 17.18% | 0.00% | 0.00% / 66.67% | 46.08% | 6,235 / 0 | 4.72% | 0.00% / 200.00% |
| Remaining jobs 11-13 | 117 | 117 / 0 | 30.77% | 28.44% | 18.93% | 0.00% / 71.92% | 23.93% | 117 / 0 | 11.36% | 0.00% / 101.70% |
| Remaining jobs 14+ | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Family Catanzaro | 7,096 | 7,096 / 0 | 77.20% | 10.94% | 0.00% | 0.00% / 50.00% | 50.27% | 7,096 / 0 | 0.00% | 0.00% / 262.83% |
| Family Crama | 6,910 | 6,910 / 0 | 75.75% | 11.95% | 0.00% | 0.00% / 55.73% | 48.80% | 6,910 / 0 | 3.12% | 0.00% / 300.00% |
| Family Mecler | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Family Yanasse | 25,367 | 25,367 / 0 | 81.44% | 6.77% | 0.00% | 0.00% / 30.61% | 41.34% | 25,367 / 0 | 18.92% | 0.00% / 200.00% |
| Original jobs 8 | 6,541 | 6,541 / 0 | 82.63% | 5.39% | 0.00% | 0.00% / 24.56% | 37.96% | 6,541 / 0 | 24.00% | 0.00% / 200.00% |
| Original jobs 9 | 14,763 | 14,763 / 0 | 84.55% | 5.10% | 0.00% | 0.00% / 20.61% | 41.85% | 14,763 / 0 | 18.92% | 0.00% / 200.00% |
| Original jobs 10 | 3,434 | 3,434 / 0 | 75.83% | 8.67% | 0.00% | 0.00% / 39.40% | 47.70% | 3,434 / 0 | 3.93% | 0.00% / 200.00% |
| Original jobs 15 | 14,635 | 14,635 / 0 | 74.34% | 13.09% | 0.00% | 0.00% / 66.67% | 48.70% | 14,635 / 0 | 3.42% | 0.00% / 300.00% |
| Original jobs 20 | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Original jobs 30 | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Original jobs 50 | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Source online_depth1_trajectory | 39,373 | 39,373 / 0 | 79.68% | 8.43% | 0.00% | 0.00% / 40.37% | 44.26% | 39,373 / 0 | 12.94% | 0.00% / 210.00% |
| Saved fallback false | 39,373 | 39,373 / 0 | 79.68% | 8.43% | 0.00% | 0.00% / 40.37% | 44.26% | 39,373 / 0 | 12.94% | 0.00% / 210.00% |
| Saved fallback true | 0 | 0 / 0 | — | — | — | — / — | — | 0 / 0 | — | — / — |
| Prior fallback false | 24,937 | 24,937 / 0 | 82.81% | 5.67% | 0.00% | 0.00% / 24.50% | 41.89% | 24,937 / 0 | 16.50% | 0.00% / 200.00% |
| Prior fallback true | 14,436 | 14,436 / 0 | 74.27% | 13.19% | 0.00% | 0.00% / 66.67% | 48.35% | 14,436 / 0 | 4.22% | 0.00% / 300.00% |

The saved `fallback` flag identifies a current PI fallback and `mixed_trajectory_before_decision` records an earlier fallback in the same trajectory. Complete vectors use the saved online Depth-1 source flag. The archives provide no separate normal-PI source label for complete vectors.

## Inference-available features

Spearman uses average ranks for exact ties and requires at least three candidates, a nonconstant feature and a nonconstant cost vector. A negative correlation means larger feature values tend to accompany lower continuation costs. 19 of the 31 saved features have defined correlations. The CSV includes the exclusion breakdown for every column, including the 12 state-only columns that cannot vary within a state. [All feature correlations](feature_correlations.csv)

| Rank | Feature | Eligible n | Undefined n | Median ρ | Median \|ρ\| | Negative |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | PI_margin_over_m | 31,288 | 8,085 | 0.7379 | 0.7404 | 7.03% |
| 2 | PI_rank_fraction | 31,288 | 8,085 | 0.7379 | 0.7404 | 7.03% |
| 3 | PI_score_over_m | 31,288 | 8,085 | -0.7379 | 0.7404 | 88.70% |
| 4 | candidate_count_over_capacity | 31,359 | 8,014 | -0.7071 | 0.7379 | 86.58% |
| 5 | candidate_count_over_m | 31,359 | 8,014 | -0.7071 | 0.7379 | 86.58% |
| 6 | prefix_overlap_over_m | 31,585 | 7,788 | -0.6508 | 0.6923 | 83.47% |
| 7 | other_union_mean_over_m | 31,613 | 7,760 | -0.6325 | 0.6708 | 82.66% |
| 8 | prefix_jaccard | 31,655 | 7,718 | -0.6124 | 0.6452 | 80.78% |
| 9 | absent_count_over_m | 16,651 | 22,722 | -0.2546 | 0.5000 | 58.49% |
| 10 | absent_fraction | 17,197 | 22,176 | -0.0385 | 0.5000 | 50.40% |
| 11 | candidate_tool_frequency | 31,782 | 7,591 | 0.2893 | 0.5000 | 30.68% |
| 12 | first_jaccard | 31,556 | 7,817 | -0.1768 | 0.5000 | 56.73% |
| 13 | first_overlap_over_m | 30,619 | 8,754 | -0.3441 | 0.5000 | 66.40% |
| 14 | last_jaccard | 31,611 | 7,762 | -0.1928 | 0.5000 | 56.66% |
| 15 | last_overlap_over_m | 30,791 | 8,582 | -0.3689 | 0.5000 | 67.44% |
| 16 | other_overlap_max_over_m | 26,876 | 12,497 | -0.4146 | 0.5000 | 69.07% |
| 17 | other_overlap_mean_over_m | 31,034 | 8,339 | -0.4104 | 0.5000 | 69.20% |
| 18 | other_overlap_min_over_m | 16,381 | 22,992 | -0.3953 | 0.5000 | 65.83% |
| 19 | prefix_union_over_m | 16,651 | 22,722 | -0.2546 | 0.5000 | 58.49% |

## Leakage-safe split

The audit found 161 canonical states and 3 original instances in more than one complete-label source run. The retained states represent 677 raw parent trajectories with 674 distinct saved trajectory IDs. The overlapping original IDs are Catanzaro__Tabela1__datA1, Crama__Tabela1__s1n001, Yanasse__Tabela1__L1-1.

Families and original IDs are sorted lexically before each within-family shuffle using a single Python `Random(42)` stream. Rounded 70% and 15% instance slices go to train and validation, and test receives the remainder. Counts refer to instances and parent trajectories represented by eligible labels. Verification found zero cross-split original IDs, canonical state keys or parent traces.

| Partition | Original instances | Raw parent trajectories | Saved trajectory IDs | States |
| --- | --- | --- | --- | --- |
| train | 472 | 474 | 472 | 27,805 |
| validation | 102 | 102 | 102 | 5,209 |
| test | 100 | 101 | 100 | 6,359 |

[State-to-partition assignments](split_assignments.csv)

## Implications for the branching target

- Treat hard single-job classification as a baseline. 44.26% of states have multiple exact best jobs. A tie-aware target preserves those valid choices.
- Prioritize a relaxed, cost-aware ranking comparison. The mean fraction of candidates within 10% of best is 44.82%, and 13.33% of PI-comparable states have gains above 25%. An objective can give similar scores to close candidates while penalizing errors that carry larger regret.
- Evaluate cost regression against within-state ranking and regret if absolute continuation magnitude is needed. The best-to-second-best gap median is 12.94%, with p90 210.00%. Best continuation costs range from 5.0000 to 54409.0000 nodes, with a median of 12.0000. Absolute error can be dominated by large continuations, while ranking measures whether the cheaper candidate is chosen.
- Compare outcomes by remaining jobs and benchmark family. There are 33,021 states with 2–6 jobs remaining and 117 with 11 or more. The data reflect completed probes, including some from unfinished trajectories, and the high-remaining-job samples are sparse.
- The leading features are `PI_margin_over_m`, `PI_rank_fraction`, `PI_score_over_m`, with median absolute ρ 0.7404 over 31,288 eligible states each. They encode the same PI score ordering up to reversal and feature ties. Joint predictive performance remains unmeasured.

Verified `q_star <= q_pi` and gain in `[0,1]` on all 39,373 comparable states. The audit ran on saved observations and performed no search, label generation or training. To reproduce the audit from this directory, run `python run_e11.py` with NumPy and Matplotlib installed.
