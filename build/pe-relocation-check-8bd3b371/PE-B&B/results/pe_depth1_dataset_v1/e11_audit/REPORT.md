# PE E11 Depth-1 dataset audit

**PENDING MORE REAL DATA.** The committed PE archives yielded **72 unique complete states from 4 original instances**. Cohort counts are {'pilot': 72}. There are insufficient real PE data for a training-readiness decision. The study needs broader parent, depth and held-out coverage before drawing conclusions about learnability or starting student training.

## Target and provenance

Q_PE counts visited nodes in a complete parent-subtree continuation, including the captured parent. Each candidate forces one legal prefix-extension child to go first exactly once. Remaining siblings and descendants follow the frozen published PE order under the same exact pruning rules. Each replay starts from the captured feasible incumbent and can improve it as search proceeds. PI E11 optimizes the choice of the job that defines insertion branches.

The audit pinned each commit ledger, parsed only newline-terminated committed records, independently checked KTNS witnesses and pre-child features, and matched labels and snapshots to their collection and evaluation operations. The published first child is the first legal job in the saved reference order. The archived native collector calls published PE with the original input order as its initial incumbent. No verified post-preprocessing C-B&B trajectories are represented by this schema and collector. A source with unsupported reference initialization is quarantined, and its baseline statistics are unavailable.

Replay IDs cover normalized original content, ordered prefix, full incumbent objective and sequence, frozen reference order, rule configuration and counting convention. Duplicate semantic payloads collapse across runs. Costs, schema-paired features, proofs and final incumbent witnesses must agree. Timing observations remain attached to their runs. Source and cohort groups include each state once per group. The overall count deduplicates across both. Recovered records with no saved originating command are labeled unclassified and supply no evidence of production coverage.

The historical PI E11 report provides the audit comparison. The standalone E11 instructions and standalone PI audit analysis code were unavailable in this checkout. This run uses the repository's committed archive and PE validation helpers. [PI E11 report](../../../../PI-B%26B/results/pi_depth1_dataset_v1/e11_audit/REPORT.md) · [Native selector](../../../src/pe_bb.cpp) · [Independent PE validators](../../../scripts/pe_depth1_data.py) · [Input hashes and offsets](audit_manifest.json)

## Source census and exclusions

| Run | Cohort | Complete rows | Censored rows | Valid unique | Retained here | Invalid | Stop / pool exhausted |
| --- | --- | --- | --- | --- | --- | --- | --- |
| optimized_v1 | pilot | 48 | 0 | 48 | 48 | 0 | STOP_AFTER / False |
| optimized_v1/pilot_censor | forced_censor_pilot | 0 | 4 | 0 | 0 | 0 | STOP_AFTER / False |
| optimized_v1/pilot_one_worker | pilot | 48 | 0 | 48 | 0 | 0 | STOP_AFTER / False |
| optimized_v1/review_r8_r9 | pilot | 24 | 0 | 24 | 24 | 0 | STOP_AFTER / False |

| Run | Family | Original n | Remaining r | Exclusion | Detail | Records |
| --- | --- | --- | --- | --- | --- | --- |
| optimized_v1/pilot_censor | Catanzaro | 15 | 7 | censored | VECTOR_TIME_LIMIT | 2 |
| optimized_v1/pilot_censor | Crama | 10 | 7 | censored | VECTOR_TIME_LIMIT | 2 |
| optimized_v1/pilot_one_worker | Catanzaro | 15 | 4 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Catanzaro | 15 | 5 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Catanzaro | 15 | 6 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Catanzaro | 15 | 7 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Crama | 10 | 4 | duplicate |  | 6 |
| optimized_v1/pilot_one_worker | Crama | 10 | 5 | duplicate |  | 6 |
| optimized_v1/pilot_one_worker | Crama | 10 | 6 | duplicate |  | 6 |
| optimized_v1/pilot_one_worker | Crama | 10 | 7 | duplicate |  | 6 |
| optimized_v1/pilot_one_worker | Crama | 15 | 4 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Crama | 15 | 5 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Crama | 15 | 6 | duplicate |  | 3 |
| optimized_v1/pilot_one_worker | Crama | 15 | 7 | duplicate |  | 3 |

The ledgers contain 120 complete rows and 4 censored rows. Exclusion totals are {'censored': 4, 'duplicate': 48}. Censored attempts and unfinished candidates remain in the attempt accounting. Legacy and fixed-optimum archives are outside the native PE scope. The forced-censor pilot deliberately used a microsecond vector cap. Its outcomes do not estimate the censor rate of the ordinary pilots. [Source census](source_census.csv) · [Record-level exclusions](invalid_or_excluded_records.csv)

## Teacher gain and ambiguity

Each unique state has equal weight. Gain is (q_PE − q*) / max(1, q_PE). Agreement includes ties. Percentile interpolation is linear. Near-best membership and strict gain cutoffs use integer comparisons. The second order statistic counts exact ties and is undefined for a sole candidate.

| Metric | Mean or fraction | p10 | Median | p90 | Defined | Undefined |
| --- | --- | --- | --- | --- | --- | --- |
| Exact published PE agreement | 66.7% | — | — | — | 72 | 0 |
| Baseline strictly suboptimal | 33.3% | — | — | — | 72 | 0 |
| All costs equal | 52.8% | — | — | — | 72 | 0 |
| Multiple exact minimizers | 61.1% | — | — | — | 72 | 0 |
| Gain > 0% | 33.3% | — | — | — | 72 | 0 |
| Gain > 5% | 33.3% | — | — | — | 72 | 0 |
| Gain > 10% | 27.8% | — | — | — | 72 | 0 |
| Gain > 25% | 15.3% | — | — | — | 72 | 0 |
| Gain > 50% | 4.2% | — | — | — | 72 | 0 |
| Gain | 9.0% | 0.0% | 0.0% | 34.3% | 72 | 0 |
| Best/second gap | 9.5% | 0.0% | 0.0% | 21.9% | 72 | 0 |
| Baseline cost | 300.42 | 7 | 46 | 1,057.9 | 72 | 0 |
| Minimum cost | 267.12 | 7 | 37 | 1,031.8 | 72 | 0 |
| Maximum cost | 362.88 | 7 | 50 | 1,266 | 72 | 0 |
| Cost range | 95.75 | 0 | 0 | 310.8 | 72 | 0 |
| Candidate count | 6.5 | 4 | 6.5 | 9 | 72 | 0 |

| Within | Mean candidates | Mean state fraction | Defined | Undefined |
| --- | --- | --- | --- | --- |
| 0% | 4.1528 | 64.2% | 72 | 0 |
| 5% | 4.2917 | 66.0% | 72 | 0 |
| 10% | 4.5 | 69.1% | 72 | 0 |
| 20% | 4.8611 | 75.2% | 72 | 0 |

The sum of counterfactual parent continuations is 21,630 nodes for published PE and 19,233 for the best forced choice. The saved states can cover overlapping tree work, so these sums cannot estimate end-to-end runtime savings.

## Coverage, selection and efficiency

Recorded attempts reflect the configured quotas, visited branching states and the evaluation caps. The collector prioritizes lower remaining-job counts in the pending queue. Missing depths and families are unobserved. A zero censor count among attempted states cannot account for earlier states never reached or outside the configured sampling range. Charged run wall includes overhead and censored work. Group vector times use saved measurements and can overlap across workers. They cannot substitute for charged run wall.

### Remaining jobs

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cohort_r | forced_censor_pilot/7 | 0 | 4 | 4 / 100.0% | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | 8.455e-05 [4] |
| cohort_r | pilot/4 | 12 | 24 | 0 / 0.0% | 75.0% [12] | 6.0% | 25.0% | 66.7% | 2.96e-05 [24] |
| cohort_r | pilot/5 | 12 | 24 | 0 / 0.0% | 58.3% [12] | 6.4% | 25.0% | 50.0% | 4.9e-05 [24] |
| cohort_r | pilot/6 | 12 | 24 | 0 / 0.0% | 58.3% [12] | 11.9% | 33.3% | 33.3% | 5.475e-05 [24] |
| cohort_r | pilot/7 | 12 | 24 | 0 / 0.0% | 75.0% [12] | 8.8% | 25.0% | 58.3% | 0.00014735 [24] |
| cohort_r | pilot/8 | 12 | 12 | 0 / 0.0% | 58.3% [12] | 13.1% | 33.3% | 50.0% | 0.0006147 [12] |
| cohort_r | pilot/9 | 12 | 12 | 0 / 0.0% | 75.0% [12] | 7.9% | 25.0% | 58.3% | 0.0019663 [12] |
| r | 4 | 12 | 24 | 0 / 0.0% | 75.0% [12] | 6.0% | 25.0% | 66.7% | 2.96e-05 [24] |
| r | 5 | 12 | 24 | 0 / 0.0% | 58.3% [12] | 6.4% | 25.0% | 50.0% | 4.9e-05 [24] |
| r | 6 | 12 | 24 | 0 / 0.0% | 58.3% [12] | 11.9% | 33.3% | 33.3% | 5.475e-05 [24] |
| r | 7 | 12 | 28 | 4 / 14.3% | 75.0% [12] | 8.8% | 25.0% | 58.3% | 0.0001415 [28] |
| r | 8 | 12 | 12 | 0 / 0.0% | 58.3% [12] | 13.1% | 33.3% | 50.0% | 0.0006147 [12] |
| r | 9 | 12 | 12 | 0 / 0.0% | 75.0% [12] | 7.9% | 25.0% | 58.3% | 0.0019663 [12] |
| r_bin | 1 | 0 | 0 | 0 / UNAVAILABLE | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE [0] |
| r_bin | 11-13 | 0 | 0 | 0 / UNAVAILABLE | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE [0] |
| r_bin | 14+ | 0 | 0 | 0 / UNAVAILABLE | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE [0] |
| r_bin | 2-4 | 12 | 24 | 0 / 0.0% | 75.0% [12] | 6.0% | 25.0% | 66.7% | 2.96e-05 [24] |
| r_bin | 5-6 | 24 | 48 | 0 / 0.0% | 58.3% [24] | 9.1% | 29.2% | 41.7% | 5.245e-05 [48] |
| r_bin | 7-10 | 36 | 52 | 4 / 7.7% | 69.4% [36] | 9.9% | 27.8% | 55.6% | 0.00039385 [52] |

### Family, original size and cohort

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cohort | forced_censor_pilot | 0 | 4 | 4 / 100.0% | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | 8.455e-05 [4] |
| cohort | pilot | 72 | 120 | 0 / 0.0% | 66.7% [72] | 9.0% | 27.8% | 52.8% | 5.995e-05 [120] |
| family | Catanzaro | 18 | 32 | 2 / 6.2% | 77.8% [18] | 3.3% | 16.7% | 55.6% | 0.0001085 [32] |
| family | Crama | 54 | 92 | 2 / 2.2% | 63.0% [54] | 10.9% | 31.5% | 51.9% | 5.76e-05 [92] |
| n | 10 | 36 | 62 | 2 / 3.2% | 61.1% [36] | 12.7% | 33.3% | 55.6% | 5.33e-05 [62] |
| n | 15 | 36 | 62 | 2 / 3.2% | 72.2% [36] | 5.4% | 22.2% | 50.0% | 0.0001027 [62] |
| trajectory_source | original_order | 72 | 124 | 4 / 3.2% | 66.7% [72] | 9.0% | 27.8% | 52.8% | 6.265e-05 [124] |

### Incumbent quality and reference order

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| first_absolute_reference_rank | 0 | 4 | 4 | 0 / 0.0% | 100.0% [4] | 0.0% | 0.0% | 100.0% | 0.0015505 [4] |
| first_absolute_reference_rank | 1 | 6 | 6 | 0 / 0.0% | 66.7% [6] | 11.1% | 33.3% | 66.7% | 0.0003366 [6] |
| first_absolute_reference_rank | 2 | 6 | 11 | 1 / 9.1% | 66.7% [6] | 15.2% | 33.3% | 66.7% | 6.82e-05 [11] |
| first_absolute_reference_rank | 3 | 7 | 15 | 1 / 6.7% | 42.9% [7] | 26.3% | 57.1% | 28.6% | 9.87e-05 [15] |
| first_absolute_reference_rank | 4 | 4 | 8 | 0 / 0.0% | 50.0% [4] | 7.3% | 25.0% | 25.0% | 5.475e-05 [8] |
| first_absolute_reference_rank | 5 | 11 | 18 | 0 / 0.0% | 72.7% [11] | 5.4% | 18.2% | 63.6% | 2.465e-05 [18] |
| first_absolute_reference_rank | 6 | 8 | 10 | 0 / 0.0% | 62.5% [8] | 8.5% | 37.5% | 37.5% | 0.0003704 [10] |
| first_absolute_reference_rank | 7 | 6 | 11 | 1 / 9.1% | 66.7% [6] | 8.5% | 16.7% | 50.0% | 0.0002746 [11] |
| first_absolute_reference_rank | 8 | 6 | 13 | 1 / 7.7% | 66.7% [6] | 6.0% | 33.3% | 50.0% | 0.0001009 [13] |
| first_absolute_reference_rank | 9 | 7 | 14 | 0 / 0.0% | 71.4% [7] | 3.6% | 14.3% | 57.1% | 7.685e-05 [14] |
| first_absolute_reference_rank | 10 | 6 | 12 | 0 / 0.0% | 66.7% [6] | 6.3% | 33.3% | 50.0% | 4.86e-05 [12] |
| first_absolute_reference_rank | 11 | 1 | 2 | 0 / 0.0% | 100.0% [1] | 0.0% | 0.0% | 0.0% | 0.00011015 [2] |
| incumbent_ub_minus_m_minus_c | 11+ | 42 | 73 | 3 / 4.1% | 61.9% [42] | 9.2% | 31.0% | 42.9% | 0.0001161 [73] |
| incumbent_ub_minus_m_minus_c | 3-5 | 13 | 20 | 0 / 0.0% | 92.3% [13] | 4.3% | 7.7% | 92.3% | 1.32e-05 [20] |
| incumbent_ub_minus_m_minus_c | 6-10 | 17 | 31 | 1 / 3.2% | 58.8% [17] | 12.0% | 35.3% | 47.1% | 4.93e-05 [31] |

### Capture and evaluation coverage

Capture slots sum the quotas for legal depths across launched collection operations. Capture observations include repeated runs. The final column counts distinct captured keys within each run that have no verified evaluation attempt.

| Remaining r | Requested capture slots | Verified captures | Captured without attempt |
| --- | --- | --- | --- |
| 4 | 24 | 24 | 0 |
| 5 | 24 | 24 | 0 |
| 6 | 24 | 24 | 0 |
| 7 | 28 | 28 | 0 |
| 8 | 12 | 12 | 0 |
| 9 | 12 | 12 | 0 |

The incumbent buckets compare a saved feasible objective to static inference-time quantities. Absolute reference rank is the position of the first remaining job in the original frozen order. Depth, incumbent quality and reference order covary here, so their marginal summaries cannot establish whether stronger incumbents or different reference ordering shrink the teacher advantage.

### Run accounting

| Run | Charged wall s | Unique/hour | Attempted probes | Vector p50/p75/p90/p95 s [n] | CPU s/probe median [n] | Median vector/cap | Parents collected/enrolled | Pending | Outcomes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| optimized_v1 | 1.6024 | 1.0784e+05 | 264 | 3.575e-05 / 0.00011175 / 0.00027047 / 0.00042912 [48] | 0 [48] | 0.0% | 4/4 | 0 | {"QUOTA": 4} |
| optimized_v1/pilot_censor | 1.7514 | 0 | 4 | 8.455e-05 / 0.0001302 / 0.00018294 / 0.00020052 [4] | 0 [4] | 8455.0% | 2/2 | 0 | {"QUOTA": 2} |
| optimized_v1/pilot_one_worker | 2.1011 | 82,241 | 264 | 6.265e-05 / 0.00019415 / 0.00070007 / 0.0011037 [48] | 0 [48] | 0.0% | 4/4 | 0 | {"QUOTA": 4} |
| optimized_v1/review_r8_r9 | 0.65804 | 1.313e+05 | 204 | 0.00097735 / 0.0019811 / 0.0045113 / 0.0059261 [24] | 0 [24] | 0.1% | 4/4 | 0 | {"QUOTA": 4} |

| Run | Setup s | Queue wait s | Collection search s | Serialize s | Commit s | Dispatch s |
| --- | --- | --- | --- | --- | --- | --- |
| optimized_v1 | 1.3733 | 0.41043 | 0.000815 | 0.0035648 | 0.0615 | 0.09176 |
| optimized_v1/pilot_censor | 1.4394 | 0.0001677 | 0.000951 | 0.0044149 | 0.036214 | 0.071714 |
| optimized_v1/pilot_one_worker | 1.4432 | 0.0038826 | 0.0016793 | 0.010967 | 0.10017 | 0.14666 |
| optimized_v1/review_r8_r9 | 0.38503 | 0.001183 | 0.004875 | 0.0032714 | 0.058838 | 0.09297 |

Across the saved runs, 736 candidate probes were recorded, including 4 unfinished probes. The runs charged 6.1129 wall seconds in total, or 42,402 unique complete states per charged hour at pilot scale.

Probe counts are the emitted trial counts, including unfinished trials. A missing trial list provides no count. CPU per probe divides the saved total native CPU time by emitted trials. This can be coarse for short probes. Recorded native CPU time was zero in 119/124 timed attempts. Vector/cap uses native whole-vector wall divided by its recorded limit. Use the per-source/depth rows for timing comparisons that keep the forced-censor pilot separate. [Full group and timing summaries](group_summary.csv)

## Inference-time feature informativeness

Only fields in the verified pre-child schema enter the rank analysis. Within each state, Spearman ranks average exact ties. Eligibility requires three or more candidates with variation in costs and the feature. Undefined reasons are exclusive in that order. A state-only feature has no within-state variation and can still explain differences across states. Negative rho means higher feature values align with lower node costs. Candidate rank increases down the published reference order.

| Feature | Category | Eligible | <3 | Constant Q | Constant feature | Median rho | Median \|rho\| | Negative |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| missing_tools | candidate_incremental_cost_proxy | 34 | 0 | 38 | 0 | 0.41646 | 0.47591 | 17.6% |
| reference_rank | published_reference_order | 34 | 0 | 38 | 0 | 0.12204 | 0.43095 | 35.3% |
| last_magazine_overlap | tool_requirements_and_overlap | 32 | 0 | 38 | 2 | -0.32176 | 0.42353 | 81.2% |
| tool_count | tool_requirements_and_overlap | 34 | 0 | 38 | 0 | 0.0904 | 0.42036 | 38.2% |
| remaining_shared_uses | tool_requirements_and_overlap | 34 | 0 | 38 | 0 | 0.034659 | 0.40311 | 44.1% |
| prefix_union_overlap | tool_requirements_and_overlap | 34 | 0 | 38 | 0 | -0.16386 | 0.39292 | 67.6% |
| last_job_overlap | tool_requirements_and_overlap | 31 | 0 | 38 | 3 | -0.31623 | 0.36515 | 71.0% |
| c | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| incumbent_objective | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| m | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| n | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| parent_l4 | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| prefix_length | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| prefix_objective | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| r | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| root_l4 | state_only | 0 | 0 | 38 | 34 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |

The descriptive reference-first heuristic hits an exact minimum in 66.7% of 72 comparable states. Highest last-magazine overlap, with reference-first tie-breaking, hits an exact minimum in 75.0% of 72 states. The offline teacher hits every exact minimum by construction. This pilot does not support ranking features by expected out-of-sample performance. [Full feature analysis](feature_correlations.csv)

## Frozen split coverage and leakage

| Split | Frozen original IDs | PE IDs | PE fingerprints | PE states | Production states |
| --- | --- | --- | --- | --- | --- |
| test | 100 | 0 | 0 | 0 | 0 |
| train | 472 | 4 | 4 | 72 | 0 |
| train_extension | 0 | 0 | 0 | 0 | 0 |
| validation | 102 | 0 | 0 | 0 | 0 |

The training union contains **72 train/train_extension rows** and has **0 integrity issues**. Manifest status is **VERIFIED_TRAINING_ONLY**. Split checks cover original IDs, aliases, normalized content fingerprints, parent traces, canonical state keys and reference contexts. The authoritative cross-size exclusions and optional reserved originals are applied during enrollment. Older exploratory participation alone does not change a frozen TRAIN assignment. The audit rechecks input hashes after analysis.

Cross-split overlaps across verified PE identities and verified frozen PI identities were zero.

Exact committed files and end-exclusive byte ranges appear in the union. Where only pilot TRAIN labels exist, this is a provenance artifact for the saved sample and held-out performance remains unknown. [Split coverage](split_coverage.csv) · [Training-only union](training_union_manifest.json)

## Next collection and modeling experiment

For the next calibration, sample across more independent originals and families with a quota per original and depth. Retain cheaper later depths as controls and prioritize a stepped cap experiment at the scarce earlier depths before committing collection wall time. In these ordinary pilot rows, counts of states with gain above 10% by observed depth were r=4 3/12, r=5 3/12, r=6 4/12, r=7 3/12, r=8 4/12, r=9 3/12. Median complete-vector time was 2.96e-05 s at r=4 and 0.0019663 s at r=9. Start with comparable quotas across r=4–9 where feasible, then use measured censoring and material gain to adjust. Measure complete, unique and materially improvable states per charged hour under realistic caps. Probe r=10–13 with a bounded initial quota and establish feasibility before expanding to r=14+. Keep input-order and independently verified post-preprocessing incumbent cohorts explicit.

Collect genuine PE labels for distinct frozen VALIDATION and TEST originals using a prespecified depth and family design. Preserve the same cross-size and reserved registry. Use VALIDATION for policy choices and leave TEST for the final evaluation. If training proceeds after coverage grows, start with tie-aware classification and a reference-order fallback. Compare 10%-near-best ranking if near ties are frequent, and pairwise/cost-aware ranking or log1p(Q_PE) regression if held-out cost differences justify modeling their size. XGBoost and a small MLP are candidate students at that point. No student was trained and no new solver continuations were run.

In the audited sample, 61.1% of states had multiple exact minimizers and 69.1% of candidates per state were within 10% of best on average. Mean teacher gain was 9.0% with 27.8% of states above 10% gain. These observations favor retaining all exact ties in an initial target and checking whether relaxed labels dilute the useful ordering signal on improvable states.

Rerun from the repository root with `python -B 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py'`. Install Pillow for PNG output if needed.

## Figures

![teacher gain hist](teacher_gain_hist.png)
![best second gap hist](best_second_gap_hist.png)
![gain by remaining jobs](gain_by_remaining_jobs.png)
![state count by remaining jobs](state_count_by_remaining_jobs.png)
![all equal rate by remaining jobs](all_equal_rate_by_remaining_jobs.png)
![censor rate by remaining jobs](censor_rate_by_remaining_jobs.png)
