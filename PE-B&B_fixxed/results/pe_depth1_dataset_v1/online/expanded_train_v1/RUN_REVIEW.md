# Expanded PE Depth-1 run review

- Stop status `SOURCE_EXHAUSTED`.
- 465 enrolled originals and 1265 excluded catalog originals.
- 6660 unique complete vectors from 465 independent originals.
- 0 censored vectors and 42404 recorded candidate evaluations.
- 915 applicable parent/depth buckets below quota.
- 102.515 seconds of charged campaign wall time through report preparation.
- Training readiness `NEEDS_MORE_COLLECTION_OR_INTEGRITY_REVIEW`.

Original-order trajectories use the input-order incumbent. They contain zero post-preprocessing C-B&B states.
The historical pilot supplied 72 unique complete states from four independent originals.

See `source_census.csv` for each original and its eligibility reason.
See `parent_depth_coverage.csv` for quota completion and shortfalls.
CPU seconds omit intervals below the Windows accounting resolution. CPU cycles are reported independently.
Summed worker intervals can overlap. The final campaign charge is recorded in `budget.json`.

## Exclusion reasons

| Group or metric | Value |
| --- | --- |
| historical_holdout@results/pi_depth1_mlp_campaign_v1/split_manifest.json | `7` |
| frozen_test@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `99` |
| frozen_validation@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `101` |
| no_frozen_assignment@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `1040` |
| cross_size@results/pi_depth1_cross_size_2h_v1/cohort.csv; cross_size@results/pi_depth1_cross_size_2h_v1/solver_results.csv; no_frozen_assignment@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `8` |
| historical_holdout@results/pi_depth1_mlp_campaign_v1/split_manifest.json; frozen_validation@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `1` |
| alias_of:Crama__Tabela2__s2n003@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `1` |
| historical_holdout@results/pi_depth1_mlp_campaign_v1/split_manifest.json; frozen_test@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `2` |
| cross_size@results/pi_depth1_cross_size_2h_v1/cohort_extension.csv; cross_size@results/pi_depth1_cross_size_2h_v1/solver_results.csv; no_frozen_assignment@results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv | `6` |

## Coverage

| Group or metric | Value |
| --- | --- |
| family_complete | `{"Catanzaro": 744, "Crama": 759, "Yanasse": 5157}` |
| family_censored | `{}` |
| n_complete | `{"10": 1076, "15": 1064, "8": 2024, "9": 2496}` |
| n_censored | `{}` |
| r_complete | `{"10": 151, "11": 80, "12": 76, "13": 75, "4": 1278, "5": 1260, "6": 1231, "7": 1181, "8": 890, "9": 438}` |
| r_censored | `{}` |
| trajectory_source_complete | `{"original_order": 6660}` |
| trajectory_source_censored | `{}` |

## Missing coverage

| Group or metric | Value |
| --- | --- |
| family | `[]` |
| n | `[]` |
| r | `[]` |

## Censor reasons

| Group or metric | Value |
| --- | --- |

## Duplicate and conflict counts

| Group or metric | Value |
| --- | --- |

## Teacher gain and agreement

| Group or metric | Value |
| --- | --- |
| gain | `0.12003728375546774` |
| pe_agrees | `0.5837837837837838` |
| all_equal | `0.46936936936936935` |
| multiple_minimizers | `0.5758258258258259` |
| near_0_fraction | `0.5960402702069368` |
| near_5_fraction | `0.62551908343575` |
| near_10_fraction | `0.657274846024846` |
| near_20_fraction | `0.7188668359501693` |
| gain_gt_0 | `0.41621621621621624` |
| gain_gt_5 | `0.3848348348348348` |
| gain_gt_10 | `0.34534534534534533` |
| gain_gt_25 | `0.21441441441441442` |
| gain_gt_50 | `0.057207207207207206` |
| gain_distribution | `{"n": 6660, "p50": 0.0, "p90": 0.41025641025641024, "p95": 0.5261149862608326}` |

## Timing by depth

| Group or metric | Value |
| --- | --- |
| 4 | `{"native_search_cpu_cycles": {"n": 1278, "p50": 79424.0, "p90": 190502.3, "p95": 237678.64999999988}, "native_search_cpu_s": {"n": 30, "p50": 0.015625, "p90": 0.015625, "p95": 0.015625}, "native_vector_total_wall_s": {"n": 1278, "p50": 7.09e-05, "p90": 0.00013912999999999998, "p95": 0.000155415}}` |
| 5 | `{"native_search_cpu_cycles": {"n": 1260, "p50": 164221.0, "p90": 522546.00000000093, "p95": 687231.5999999996}, "native_search_cpu_s": {"n": 29, "p50": 0.015625, "p90": 0.015625, "p95": 0.015625}, "native_vector_total_wall_s": {"n": 1260, "p50": 0.00010425, "p90": 0.0002515500000000002, "p95": 0.00030994999999999997}}` |
| 6 | `{"native_search_cpu_cycles": {"n": 1231, "p50": 356031.0, "p90": 1728461.0, "p95": 2471304.5}, "native_search_cpu_s": {"n": 32, "p50": 0.015625, "p90": 0.015625, "p95": 0.015625}, "native_vector_total_wall_s": {"n": 1231, "p50": 0.0001769, "p90": 0.0006482, "p95": 0.00092095}}` |
| 7 | `{"native_search_cpu_cycles": {"n": 1181, "p50": 1046020.0, "p90": 7396197.0, "p95": 11440017.0}, "native_search_cpu_s": {"n": 73, "p50": 0.015625, "p90": 0.015625, "p95": 0.015625}, "native_vector_total_wall_s": {"n": 1181, "p50": 0.0004303, "p90": 0.0026287, "p95": 0.0039856}}` |
| 8 | `{"native_search_cpu_cycles": {"n": 890, "p50": 3497722.5, "p90": 33332140.100000005, "p95": 57370074.34999996}, "native_search_cpu_s": {"n": 183, "p50": 0.015625, "p90": 0.03125, "p95": 0.03125}, "native_vector_total_wall_s": {"n": 890, "p50": 0.0012652, "p90": 0.011606090000000001, "p95": 0.019875839999999992}}` |
| 9 | `{"native_search_cpu_cycles": {"n": 438, "p50": 5195546.0, "p90": 106224744.70000002, "p95": 218327371.14999998}, "native_search_cpu_s": {"n": 151, "p50": 0.015625, "p90": 0.09375, "p95": 0.15625}, "native_vector_total_wall_s": {"n": 438, "p50": 0.0018581000000000001, "p90": 0.036774690000000006, "p95": 0.07548059999999998}}` |
| 10 | `{"native_search_cpu_cycles": {"n": 151, "p50": 12125653.0, "p90": 115391894.0, "p95": 173942921.0}, "native_search_cpu_s": {"n": 64, "p50": 0.015625, "p90": 0.0625, "p95": 0.078125}, "native_vector_total_wall_s": {"n": 151, "p50": 0.0043016, "p90": 0.0398867, "p95": 0.060129}}` |
| 11 | `{"native_search_cpu_cycles": {"n": 80, "p50": 46629527.5, "p90": 522575318.70000076, "p95": 789879823.8499999}, "native_search_cpu_s": {"n": 56, "p50": 0.03125, "p90": 0.25, "p95": 0.2890625}, "native_vector_total_wall_s": {"n": 80, "p50": 0.01619205, "p90": 0.1803219900000003, "p95": 0.272531295}}` |
| 12 | `{"native_search_cpu_cycles": {"n": 76, "p50": 86281177.5, "p90": 1224465356.5, "p95": 2410756340.5}, "native_search_cpu_s": {"n": 56, "p50": 0.078125, "p90": 0.6953125, "p95": 1.109375}, "native_vector_total_wall_s": {"n": 76, "p50": 0.02985635, "p90": 0.42278135, "p95": 0.832397725}}` |
| 13 | `{"native_search_cpu_cycles": {"n": 75, "p50": 324757225.0, "p90": 8008983524.600012, "p95": 13930679465.199999}, "native_search_cpu_s": {"n": 66, "p50": 0.1484375, "p90": 3.375, "p95": 4.875}, "native_vector_total_wall_s": {"n": 75, "p50": 0.1123308, "p90": 2.7630277000000043, "p95": 4.804026449999999}}` |

## Timing totals

| Group or metric | Value |
| --- | --- |
| collection_search_s | `5.1715455` |
| collection_snapshot_s | `0.005629299999999999` |
| native_evaluation_wall_s | `112.9818992` |
| native_candidate_search_s | `112.5273447` |
| native_accounted_search_cpu_s | `113.390625` |
| native_search_cpu_cycles | `326159135495` |
| unmeasured_native_cpu_intervals | `5920` |
| queue_wait_s | `141948.3209093999` |
| controller_dispatch_s | `41.620734999276465` |
| collection_serialization_s | `0.4204088` |
| archive_serialization_s | `0.7318666955688968` |
| archive_commit_s | `23.171418198558968` |
