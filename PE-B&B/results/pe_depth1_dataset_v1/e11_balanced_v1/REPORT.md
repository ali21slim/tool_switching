# PE E11 Depth-1 dataset audit

**VERIFIED TRAINING DATA / NO FROZEN HOLDOUT LABELS.** The archives yielded 60,594 unique complete states from 871 originals.

## Target and provenance

Q_PE counts visited nodes in a complete parent-subtree continuation, including the captured parent. Each candidate forces one legal prefix-extension child to go first exactly once. Remaining siblings and descendants follow the frozen published PE order under the same exact pruning rules. Each replay starts from the captured feasible incumbent and can improve it as search proceeds. PI E11 optimizes the choice of the job that defines insertion branches.

The audit pinned each commit ledger, parsed only newline-terminated committed records, independently checked KTNS witnesses and pre-child features, and matched labels and snapshots to their collection and evaluation operations. The published first child is the first legal job in the saved reference order. The archived native collector calls published PE with the original input order as its initial incumbent. No verified post-preprocessing C-B&B trajectories are represented by this schema and collector. A source with unsupported reference initialization is quarantined, and its baseline statistics are unavailable.

For the balanced union, native source provenance allows a match after LF/CRLF conversion. Archive hashes and committed offsets use the original bytes. The audit checks the saved node-count vectors and witnesses without recomputing native continuation counts.

Replay IDs cover normalized original content, ordered prefix, full incumbent objective and sequence, frozen reference order, rule configuration and counting convention. Duplicate semantic payloads collapse across runs. Costs, schema-paired features, proofs and final incumbent witnesses must agree. Timing observations remain attached to their runs. Source and cohort groups include each state once per group. The overall count deduplicates across both. Recovered records with no saved originating command are labeled unclassified and supply no evidence of production coverage.

The historical PI E11 report provides the audit comparison. The standalone E11 instructions and standalone PI audit analysis code were unavailable in this checkout. This run uses the repository's committed archive and PE validation helpers. [PI E11 report](../../../../PI-B%26B/results/pi_depth1_dataset_v1/e11_audit/REPORT.md) · [Native selector](../../../src/pe_bb.cpp) · [Independent PE validators](../../../scripts/pe_depth1_data.py) · [Input hashes and offsets](audit_manifest.json)

## Source census and exclusions

| Run | Cohort | Complete rows | Censored rows | Valid unique | Retained here | Invalid | Stop / pool exhausted |
| --- | --- | --- | --- | --- | --- | --- | --- |
| balanced_v1 | production | 56150 | 401 | 56150 | 56150 | 0 | TIME_BUDGET_REACHED / False |
| expanded_train_v1 | production | 6660 | 0 | 4444 | 4444 | 0 | SOURCE_EXHAUSTED / True |

| Run | Family | Original n | Remaining r | Exclusion | Detail | Records |
| --- | --- | --- | --- | --- | --- | --- |
| balanced_v1 | Catanzaro | 30 | 12 | censored | VECTOR_TIME_LIMIT | 3 |
| balanced_v1 | Catanzaro | 30 | 13 | censored | VECTOR_TIME_LIMIT | 7 |
| balanced_v1 | Catanzaro | 40 | 11 | censored | VECTOR_TIME_LIMIT | 3 |
| balanced_v1 | Catanzaro | 40 | 12 | censored | VECTOR_TIME_LIMIT | 13 |
| balanced_v1 | Catanzaro | 40 | 13 | censored | VECTOR_TIME_LIMIT | 19 |
| balanced_v1 | Crama | 30 | 10 | censored | VECTOR_TIME_LIMIT | 1 |
| balanced_v1 | Crama | 30 | 11 | censored | VECTOR_TIME_LIMIT | 1 |
| balanced_v1 | Crama | 30 | 12 | censored | VECTOR_TIME_LIMIT | 3 |
| balanced_v1 | Crama | 30 | 13 | censored | VECTOR_TIME_LIMIT | 20 |
| balanced_v1 | Crama | 40 | 11 | censored | VECTOR_TIME_LIMIT | 9 |
| balanced_v1 | Crama | 40 | 12 | censored | VECTOR_TIME_LIMIT | 17 |
| balanced_v1 | Crama | 40 | 13 | censored | VECTOR_CONTROLLER_TIMEOUT | 2 |
| balanced_v1 | Crama | 40 | 13 | censored | VECTOR_TIME_LIMIT | 35 |
| balanced_v1 | Mecler | 50 | 11 | censored | VECTOR_TIME_LIMIT | 4 |
| balanced_v1 | Mecler | 50 | 12 | censored | VECTOR_CONTROLLER_TIMEOUT | 1 |
| balanced_v1 | Mecler | 50 | 12 | censored | VECTOR_TIME_LIMIT | 16 |
| balanced_v1 | Mecler | 50 | 13 | censored | VECTOR_TIME_LIMIT | 11 |
| balanced_v1 | Mecler | 60 | 10 | censored | VECTOR_TIME_LIMIT | 10 |
| balanced_v1 | Mecler | 60 | 11 | censored | VECTOR_TIME_LIMIT | 31 |
| balanced_v1 | Mecler | 60 | 12 | censored | VECTOR_TIME_LIMIT | 27 |
| balanced_v1 | Mecler | 60 | 13 | censored | VECTOR_TIME_LIMIT | 19 |
| balanced_v1 | Mecler | 70 | 10 | censored | VECTOR_TIME_LIMIT | 6 |
| balanced_v1 | Mecler | 70 | 11 | censored | VECTOR_TIME_LIMIT | 21 |
| balanced_v1 | Mecler | 70 | 12 | censored | VECTOR_TIME_LIMIT | 22 |
| balanced_v1 | Mecler | 70 | 13 | censored | VECTOR_TIME_LIMIT | 19 |
| balanced_v1 | Yanasse | 15 | 11 | censored | VECTOR_TIME_LIMIT | 3 |
| balanced_v1 | Yanasse | 15 | 12 | censored | VECTOR_TIME_LIMIT | 7 |
| balanced_v1 | Yanasse | 15 | 13 | censored | VECTOR_TIME_LIMIT | 48 |
| balanced_v1 | Yanasse | 20 | 11 | censored | VECTOR_TIME_LIMIT | 2 |
| balanced_v1 | Yanasse | 20 | 12 | censored | VECTOR_TIME_LIMIT | 4 |
| balanced_v1 | Yanasse | 20 | 13 | censored | VECTOR_TIME_LIMIT | 11 |
| balanced_v1 | Yanasse | 25 | 11 | censored | VECTOR_TIME_LIMIT | 1 |
| balanced_v1 | Yanasse | 25 | 12 | censored | VECTOR_TIME_LIMIT | 1 |
| balanced_v1 | Yanasse | 25 | 13 | censored | VECTOR_TIME_LIMIT | 4 |
| expanded_train_v1 | Catanzaro | 10 | 10 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Catanzaro | 10 | 4 | training_policy_excluded |  | 19 |
| expanded_train_v1 | Catanzaro | 10 | 5 | training_policy_excluded |  | 19 |
| expanded_train_v1 | Catanzaro | 10 | 6 | training_policy_excluded |  | 18 |
| expanded_train_v1 | Catanzaro | 10 | 7 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Catanzaro | 10 | 8 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 10 | 9 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 10 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Catanzaro | 15 | 11 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Catanzaro | 15 | 12 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Catanzaro | 15 | 13 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Catanzaro | 15 | 4 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 5 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 6 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 7 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 8 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Catanzaro | 15 | 9 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Crama | 10 | 10 | training_policy_excluded |  | 10 |
| expanded_train_v1 | Crama | 10 | 4 | training_policy_excluded |  | 25 |
| expanded_train_v1 | Crama | 10 | 5 | training_policy_excluded |  | 24 |
| expanded_train_v1 | Crama | 10 | 6 | training_policy_excluded |  | 25 |
| expanded_train_v1 | Crama | 10 | 7 | training_policy_excluded |  | 23 |
| expanded_train_v1 | Crama | 10 | 8 | training_policy_excluded |  | 20 |
| expanded_train_v1 | Crama | 10 | 9 | training_policy_excluded |  | 20 |
| expanded_train_v1 | Crama | 15 | 10 | training_policy_excluded |  | 6 |
| expanded_train_v1 | Crama | 15 | 11 | training_policy_excluded |  | 6 |
| expanded_train_v1 | Crama | 15 | 12 | training_policy_excluded |  | 6 |
| expanded_train_v1 | Crama | 15 | 13 | training_policy_excluded |  | 5 |
| expanded_train_v1 | Crama | 15 | 4 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Crama | 15 | 5 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Crama | 15 | 6 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Crama | 15 | 7 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Crama | 15 | 8 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Crama | 15 | 9 | training_policy_excluded |  | 9 |
| expanded_train_v1 | Yanasse | 10 | 10 | training_policy_excluded |  | 5 |
| expanded_train_v1 | Yanasse | 10 | 4 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Yanasse | 10 | 5 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Yanasse | 10 | 6 | training_policy_excluded |  | 14 |
| expanded_train_v1 | Yanasse | 10 | 7 | training_policy_excluded |  | 13 |
| expanded_train_v1 | Yanasse | 10 | 8 | training_policy_excluded |  | 13 |
| expanded_train_v1 | Yanasse | 10 | 9 | training_policy_excluded |  | 13 |
| expanded_train_v1 | Yanasse | 15 | 10 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Yanasse | 15 | 11 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Yanasse | 15 | 12 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Yanasse | 15 | 13 | training_policy_excluded |  | 8 |
| expanded_train_v1 | Yanasse | 15 | 4 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Yanasse | 15 | 5 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Yanasse | 15 | 6 | training_policy_excluded |  | 15 |
| expanded_train_v1 | Yanasse | 15 | 7 | training_policy_excluded |  | 14 |
| expanded_train_v1 | Yanasse | 15 | 8 | training_policy_excluded |  | 14 |
| expanded_train_v1 | Yanasse | 15 | 9 | training_policy_excluded |  | 12 |
| expanded_train_v1 | Yanasse | 8 | 4 | training_policy_excluded |  | 170 |
| expanded_train_v1 | Yanasse | 8 | 5 | training_policy_excluded |  | 168 |
| expanded_train_v1 | Yanasse | 8 | 6 | training_policy_excluded |  | 160 |
| expanded_train_v1 | Yanasse | 8 | 7 | training_policy_excluded |  | 150 |
| expanded_train_v1 | Yanasse | 8 | 8 | training_policy_excluded |  | 63 |
| expanded_train_v1 | Yanasse | 9 | 4 | training_policy_excluded |  | 163 |
| expanded_train_v1 | Yanasse | 9 | 5 | training_policy_excluded |  | 166 |
| expanded_train_v1 | Yanasse | 9 | 6 | training_policy_excluded |  | 165 |
| expanded_train_v1 | Yanasse | 9 | 7 | training_policy_excluded |  | 160 |
| expanded_train_v1 | Yanasse | 9 | 8 | training_policy_excluded |  | 153 |
| expanded_train_v1 | Yanasse | 9 | 9 | training_policy_excluded |  | 62 |

The ledgers contain 62,810 complete rows and 401 censored rows. Exclusion totals are {'censored': 401, 'training_policy_excluded': 2216}. Censored attempts and unfinished candidates remain in the attempt accounting. The historical fixed-quota archive contributes only states verified under the balanced enrollment policy. The separate pilot is outside this union. [Source census](source_census.csv) · [Record-level exclusions](invalid_or_excluded_records.csv)

## Teacher gain and ambiguity

Each unique state has equal weight. Gain is (q_PE − q*) / max(1, q_PE). Agreement includes ties. Percentile interpolation is linear. Near-best membership and strict gain cutoffs use integer comparisons. The second order statistic counts exact ties and is undefined for a sole candidate.

| Metric | Mean or fraction | p10 | Median | p90 | Defined | Undefined |
| --- | --- | --- | --- | --- | --- | --- |
| Exact published PE agreement | 89.5% | — | — | — | 60594 | 0 |
| Baseline strictly suboptimal | 10.5% | — | — | — | 60594 | 0 |
| All costs equal | 87.6% | — | — | — | 60594 | 0 |
| Multiple exact minimizers | 89.3% | — | — | — | 60594 | 0 |
| Gain > 0% | 10.5% | — | — | — | 60594 | 0 |
| Gain > 5% | 9.7% | — | — | — | 60594 | 0 |
| Gain > 10% | 8.9% | — | — | — | 60594 | 0 |
| Gain > 25% | 6.3% | — | — | — | 60594 | 0 |
| Gain > 50% | 2.6% | — | — | — | 60594 | 0 |
| Gain | 3.7% | 0.0% | 0.0% | 3.3% | 60594 | 0 |
| Best/second gap | 5.7% | 0.0% | 0.0% | 0.6% | 60594 | 0 |
| Baseline cost | 59,424 | 12 | 205 | 39,011 | 60594 | 0 |
| Minimum cost | 53,472 | 12 | 194 | 35,725 | 60594 | 0 |
| Maximum cost | 64,647 | 12 | 216 | 43,244 | 60594 | 0 |
| Cost range | 11,175 | 0 | 0 | 39 | 60594 | 0 |
| Candidate count | 10.937 | 10 | 11 | 13 | 60594 | 0 |

| Within | Mean candidates | Mean state fraction | Defined | Undefined |
| --- | --- | --- | --- | --- |
| 0% | 9.9146 | 89.8% | 60594 | 0 |
| 5% | 9.9924 | 90.6% | 60594 | 0 |
| 10% | 10.056 | 91.2% | 60594 | 0 |
| 20% | 10.176 | 92.5% | 60594 | 0 |

### Teacher signal by collection source

| Source | States | PE exact-minimum agreement | All costs equal | Mean gain | Gain >10% |
| --- | --- | --- | --- | --- | --- |
| balanced_v1 | 56150 | 92.0% | 90.9% | 3.0% | 6.8% |
| expanded_train_v1 | 4444 | 57.3% | 46.4% | 12.4% | 35.4% |

The campaigns used different parent rosters, depth ranges and sampling policies. The source comparison describes the sampled states under each policy.

The sum of counterfactual parent continuations is 3,600,747,063 nodes for published PE and 3,240,099,183 for the best forced choice. The saved states can cover overlapping tree work, so these sums cannot estimate end-to-end runtime savings.

## Coverage, selection and efficiency

Recorded attempts reflect the configured quotas, visited branching states and the evaluation caps. The balanced collector allocates worker time across 10–13 remaining jobs. Missing depths and families are unobserved. A zero censor count among attempted states cannot account for earlier states never reached or outside the configured sampling range. Charged run wall includes overhead and censored work. Group vector times use saved measurements and can overlap across workers. They cannot substitute for charged run wall.

### Remaining jobs

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cohort_r | production/10 | 16046 | 16063 | 17 / 0.1% | 91.4% [16046] | 3.0% | 7.1% | 90.0% | 0.0010617 [16063] |
| cohort_r | production/11 | 16000 | 16075 | 75 / 0.5% | 92.0% [16000] | 2.9% | 6.8% | 90.8% | 0.001505 [16075] |
| cohort_r | production/12 | 16000 | 16114 | 114 / 0.7% | 92.9% [16000] | 2.8% | 6.2% | 92.0% | 0.0032062 [16113] |
| cohort_r | production/13 | 8376 | 8571 | 195 / 2.3% | 89.5% [8376] | 4.3% | 9.2% | 88.4% | 0.025204 [8569] |
| cohort_r | production/4 | 850 | 850 | 0 / 0.0% | 71.5% [850] | 7.5% | 25.4% | 56.9% | 2.975e-05 [850] |
| cohort_r | production/5 | 832 | 832 | 0 / 0.0% | 65.4% [832] | 9.6% | 30.6% | 52.5% | 6.08e-05 [832] |
| cohort_r | production/6 | 813 | 813 | 0 / 0.0% | 55.7% [813] | 12.2% | 37.3% | 46.6% | 0.0001411 [813] |
| cohort_r | production/7 | 785 | 785 | 0 / 0.0% | 55.8% [785] | 13.0% | 37.5% | 48.2% | 0.0004264 [785] |
| cohort_r | production/8 | 594 | 594 | 0 / 0.0% | 49.2% [594] | 14.1% | 37.5% | 38.2% | 0.0013228 [594] |
| cohort_r | production/9 | 298 | 298 | 0 / 0.0% | 41.9% [298] | 15.7% | 43.3% | 28.9% | 0.0018506 [298] |
| r | 4 | 850 | 850 | 0 / 0.0% | 71.5% [850] | 7.5% | 25.4% | 56.9% | 2.975e-05 [850] |
| r | 5 | 832 | 832 | 0 / 0.0% | 65.4% [832] | 9.6% | 30.6% | 52.5% | 6.08e-05 [832] |
| r | 6 | 813 | 813 | 0 / 0.0% | 55.7% [813] | 12.2% | 37.3% | 46.6% | 0.0001411 [813] |
| r | 7 | 785 | 785 | 0 / 0.0% | 55.8% [785] | 13.0% | 37.5% | 48.2% | 0.0004264 [785] |
| r | 8 | 594 | 594 | 0 / 0.0% | 49.2% [594] | 14.1% | 37.5% | 38.2% | 0.0013228 [594] |
| r | 9 | 298 | 298 | 0 / 0.0% | 41.9% [298] | 15.7% | 43.3% | 28.9% | 0.0018506 [298] |
| r | 10 | 16046 | 16063 | 17 / 0.1% | 91.4% [16046] | 3.0% | 7.1% | 90.0% | 0.0010617 [16063] |
| r | 11 | 16000 | 16075 | 75 / 0.5% | 92.0% [16000] | 2.9% | 6.8% | 90.8% | 0.001505 [16075] |
| r | 12 | 16000 | 16114 | 114 / 0.7% | 92.9% [16000] | 2.8% | 6.2% | 92.0% | 0.0032062 [16113] |
| r | 13 | 8376 | 8571 | 195 / 2.3% | 89.5% [8376] | 4.3% | 9.2% | 88.4% | 0.025204 [8569] |
| r_bin | 1 | 0 | 0 | 0 / UNAVAILABLE | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE [0] |
| r_bin | 11-13 | 40376 | 40760 | 384 / 0.9% | 91.8% [40376] | 3.2% | 7.0% | 90.8% | 0.0035473 [40757] |
| r_bin | 14+ | 0 | 0 | 0 / UNAVAILABLE | UNAVAILABLE [0] | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE [0] |
| r_bin | 2-4 | 850 | 850 | 0 / 0.0% | 71.5% [850] | 7.5% | 25.4% | 56.9% | 2.975e-05 [850] |
| r_bin | 5-6 | 1645 | 1645 | 0 / 0.0% | 60.6% [1645] | 10.9% | 33.9% | 49.6% | 8.83e-05 [1645] |
| r_bin | 7-10 | 17723 | 17740 | 17 / 0.1% | 87.6% [17723] | 4.0% | 10.1% | 85.4% | 0.0009979 [17740] |

### Remaining jobs by source

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| source_r | balanced_v1/10 | 15940 | 15957 | 17 / 0.1% | 91.8% [15940] | 2.9% | 6.8% | 90.5% | 0.0010434 [15957] |
| source_r | balanced_v1/11 | 15942 | 16017 | 75 / 0.5% | 92.2% [15942] | 2.8% | 6.6% | 91.1% | 0.0014827 [16017] |
| source_r | balanced_v1/12 | 15946 | 16060 | 114 / 0.7% | 93.1% [15946] | 2.7% | 6.0% | 92.2% | 0.0031665 [16059] |
| source_r | balanced_v1/13 | 8322 | 8517 | 195 / 2.3% | 89.9% [8322] | 4.1% | 8.8% | 88.8% | 0.024603 [8515] |
| source_r | expanded_train_v1/10 | 106 | 106 | 0 / 0.0% | 30.2% [106] | 20.9% | 48.1% | 17.0% | 0.0048195 [106] |
| source_r | expanded_train_v1/11 | 58 | 58 | 0 / 0.0% | 32.8% [58] | 30.8% | 62.1% | 29.3% | 0.016124 [58] |
| source_r | expanded_train_v1/12 | 54 | 54 | 0 / 0.0% | 35.2% [54] | 34.9% | 61.1% | 33.3% | 0.028157 [54] |
| source_r | expanded_train_v1/13 | 54 | 54 | 0 / 0.0% | 33.3% [54] | 31.7% | 64.8% | 31.5% | 0.077372 [54] |
| source_r | expanded_train_v1/4 | 850 | 850 | 0 / 0.0% | 71.5% [850] | 7.5% | 25.4% | 56.9% | 2.975e-05 [850] |
| source_r | expanded_train_v1/5 | 832 | 832 | 0 / 0.0% | 65.4% [832] | 9.6% | 30.6% | 52.5% | 6.08e-05 [832] |
| source_r | expanded_train_v1/6 | 813 | 813 | 0 / 0.0% | 55.7% [813] | 12.2% | 37.3% | 46.6% | 0.0001411 [813] |
| source_r | expanded_train_v1/7 | 785 | 785 | 0 / 0.0% | 55.8% [785] | 13.0% | 37.5% | 48.2% | 0.0004264 [785] |
| source_r | expanded_train_v1/8 | 594 | 594 | 0 / 0.0% | 49.2% [594] | 14.1% | 37.5% | 38.2% | 0.0013228 [594] |
| source_r | expanded_train_v1/9 | 298 | 298 | 0 / 0.0% | 41.9% [298] | 15.7% | 43.3% | 28.9% | 0.0018506 [298] |

### Family, original size and cohort

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cohort | production | 60594 | 60995 | 401 / 0.7% | 89.5% [60594] | 3.7% | 8.9% | 87.6% | 0.0017471 [60992] |
| family | Catanzaro | 7601 | 7646 | 45 / 0.6% | 88.6% [7601] | 3.7% | 9.5% | 87.1% | 0.0070603 [7646] |
| family | Crama | 7228 | 7316 | 88 / 1.2% | 88.2% [7228] | 4.3% | 10.3% | 86.7% | 0.008253 [7314] |
| family | Mecler | 1704 | 1891 | 187 / 9.9% | 86.0% [1704] | 3.7% | 11.0% | 85.7% | 0.96502 [1890] |
| family | Yanasse | 44061 | 44142 | 81 / 0.2% | 89.9% [44061] | 3.6% | 8.5% | 88.0% | 0.0008621 [44142] |
| n | 8 | 1313 | 1313 | 0 / 0.0% | 59.5% [1313] | 10.9% | 33.7% | 47.1% | 9.86e-05 [1313] |
| n | 9 | 1627 | 1627 | 0 / 0.0% | 57.8% [1627] | 11.4% | 34.1% | 47.4% | 0.0001916 [1627] |
| n | 10 | 738 | 738 | 0 / 0.0% | 59.8% [738] | 12.5% | 34.8% | 45.9% | 5.115e-05 [738] |
| n | 15 | 28087 | 28145 | 58 / 0.2% | 91.4% [28087] | 3.2% | 7.5% | 90.4% | 0.0024891 [28145] |
| n | 20 | 12561 | 12578 | 17 / 0.1% | 92.6% [12561] | 3.1% | 6.3% | 91.1% | 0.00048615 [12578] |
| n | 25 | 5665 | 5671 | 6 / 0.1% | 93.8% [5665] | 2.9% | 4.8% | 91.4% | 0.0001379 [5671] |
| n | 30 | 4973 | 5008 | 35 / 0.7% | 90.4% [4973] | 3.4% | 7.9% | 89.8% | 0.017172 [5008] |
| n | 40 | 3926 | 4024 | 98 / 2.4% | 88.2% [3926] | 3.5% | 9.9% | 87.5% | 0.24227 [4022] |
| n | 50 | 1274 | 1306 | 32 / 2.5% | 88.2% [1274] | 3.4% | 9.5% | 87.9% | 0.36544 [1305] |
| n | 60 | 254 | 341 | 87 / 25.5% | 81.5% [254] | 4.0% | 13.0% | 81.1% | 9.9796 [341] |
| n | 70 | 176 | 244 | 68 / 27.9% | 76.7% [176] | 5.4% | 18.8% | 76.1% | 11.955 [244] |
| trajectory_source | original_order | 60594 | 60995 | 401 / 0.7% | 89.5% [60594] | 3.7% | 8.9% | 87.6% | 0.0017471 [60992] |

### Incumbent quality and reference order

| Dimension | Group | States | Attempts | Censored / rate | PE agreement [n] | Mean gain | Gain >10% | All equal | Median vector s [n] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| first_absolute_reference_rank | 0 | 2097 | 2101 | 4 / 0.2% | 86.7% [2097] | 2.9% | 8.8% | 83.5% | 0.0036313 [2101] |
| first_absolute_reference_rank | 1 | 8813 | 8839 | 26 / 0.3% | 93.6% [8813] | 2.0% | 5.3% | 92.6% | 0.0021061 [8839] |
| first_absolute_reference_rank | 2 | 8991 | 9015 | 24 / 0.3% | 89.9% [8991] | 3.6% | 8.9% | 88.3% | 0.000812 [9015] |
| first_absolute_reference_rank | 3 | 8103 | 8107 | 4 / 0.0% | 88.4% [8103] | 4.2% | 10.5% | 86.3% | 0.000906 [8107] |
| first_absolute_reference_rank | 4 | 3841 | 3841 | 0 / 0.0% | 81.5% [3841] | 6.3% | 15.8% | 77.4% | 0.0010017 [3841] |
| first_absolute_reference_rank | 5 | 2780 | 2781 | 1 / 0.0% | 85.2% [2780] | 5.7% | 12.8% | 82.1% | 0.0002194 [2781] |
| first_absolute_reference_rank | 6 | 3316 | 3320 | 4 / 0.1% | 94.0% [3316] | 2.2% | 5.2% | 92.3% | 0.00071205 [3320] |
| first_absolute_reference_rank | 7 | 3942 | 3953 | 11 / 0.3% | 93.0% [3942] | 2.7% | 5.8% | 91.8% | 0.0004589 [3953] |
| first_absolute_reference_rank | 8 | 2552 | 2553 | 1 / 0.0% | 89.1% [2552] | 4.3% | 9.3% | 86.9% | 0.0006766 [2553] |
| first_absolute_reference_rank | 9 | 1641 | 1641 | 0 / 0.0% | 87.3% [1641] | 5.0% | 10.4% | 84.1% | 0.0001889 [1641] |
| first_absolute_reference_rank | 10 | 1271 | 1272 | 1 / 0.1% | 88.0% [1271] | 4.7% | 9.9% | 86.0% | 0.0001766 [1272] |
| first_absolute_reference_rank | 11 | 1265 | 1270 | 5 / 0.4% | 96.8% [1265] | 1.3% | 2.8% | 94.8% | 0.0001588 [1270] |
| first_absolute_reference_rank | 12 | 838 | 838 | 0 / 0.0% | 89.3% [838] | 5.2% | 9.2% | 85.9% | 0.00020575 [838] |
| first_absolute_reference_rank | 13 | 361 | 361 | 0 / 0.0% | 80.3% [361] | 10.4% | 15.5% | 74.2% | 0.0005396 [361] |
| first_absolute_reference_rank | 14 | 233 | 233 | 0 / 0.0% | 77.3% [233] | 9.8% | 15.5% | 73.0% | 0.0018073 [233] |
| first_absolute_reference_rank | 15 | 380 | 380 | 0 / 0.0% | 89.5% [380] | 5.6% | 8.9% | 89.2% | 0.0048297 [380] |
| first_absolute_reference_rank | 16 | 1348 | 1366 | 18 / 1.3% | 95.3% [1348] | 1.4% | 3.6% | 95.0% | 0.029937 [1366] |
| first_absolute_reference_rank | 17 | 1421 | 1434 | 13 / 0.9% | 90.5% [1421] | 3.4% | 8.1% | 89.9% | 0.017117 [1434] |
| first_absolute_reference_rank | 18 | 1234 | 1238 | 4 / 0.3% | 88.2% [1234] | 4.2% | 9.6% | 87.4% | 0.012422 [1238] |
| first_absolute_reference_rank | 19 | 454 | 454 | 0 / 0.0% | 84.1% [454] | 5.5% | 13.2% | 82.4% | 0.038214 [454] |
| first_absolute_reference_rank | 20 | 83 | 83 | 0 / 0.0% | 37.3% [83] | 23.5% | 50.6% | 37.3% | 0.11269 [83] |
| first_absolute_reference_rank | 25 | 82 | 86 | 4 / 4.7% | 92.7% [82] | 2.8% | 7.3% | 92.7% | 3.2087 [86] |
| first_absolute_reference_rank | 26 | 807 | 835 | 28 / 3.4% | 94.4% [807] | 1.4% | 4.1% | 94.1% | 0.79326 [833] |
| first_absolute_reference_rank | 27 | 1167 | 1211 | 44 / 3.6% | 91.3% [1167] | 2.7% | 7.2% | 91.1% | 0.21007 [1211] |
| first_absolute_reference_rank | 28 | 1211 | 1230 | 19 / 1.5% | 87.4% [1211] | 3.7% | 11.1% | 86.7% | 0.083897 [1230] |
| first_absolute_reference_rank | 29 | 568 | 571 | 3 / 0.5% | 81.7% [568] | 5.4% | 14.1% | 79.9% | 0.19394 [571] |
| first_absolute_reference_rank | 30 | 91 | 91 | 0 / 0.0% | 38.5% [91] | 19.4% | 56.0% | 36.3% | 0.69605 [91] |
| first_absolute_reference_rank | 35 | 102 | 102 | 0 / 0.0% | 98.0% [102] | 0.2% | 1.0% | 98.0% | 0.049948 [102] |
| first_absolute_reference_rank | 36 | 285 | 288 | 3 / 1.0% | 90.9% [285] | 2.7% | 7.4% | 90.9% | 0.59714 [288] |
| first_absolute_reference_rank | 37 | 323 | 342 | 19 / 5.6% | 91.3% [323] | 2.7% | 7.4% | 91.3% | 0.4239 [341] |
| first_absolute_reference_rank | 38 | 371 | 378 | 7 / 1.9% | 87.1% [371] | 3.1% | 10.0% | 86.5% | 0.27195 [378] |
| first_absolute_reference_rank | 39 | 165 | 168 | 3 / 1.8% | 82.4% [165] | 5.2% | 12.7% | 81.8% | 0.39453 [168] |
| first_absolute_reference_rank | 40 | 28 | 28 | 0 / 0.0% | 39.3% [28] | 26.1% | 60.7% | 35.7% | 2.3577 [28] |
| first_absolute_reference_rank | 46 | 7 | 11 | 4 / 36.4% | 85.7% [7] | 3.6% | 14.3% | 85.7% | 57.104 [11] |
| first_absolute_reference_rank | 47 | 41 | 69 | 28 / 40.6% | 82.9% [41] | 7.0% | 14.6% | 82.9% | 20.034 [69] |
| first_absolute_reference_rank | 48 | 86 | 121 | 35 / 28.9% | 89.5% [86] | 2.0% | 7.0% | 88.4% | 10.159 [121] |
| first_absolute_reference_rank | 49 | 104 | 120 | 16 / 13.3% | 82.7% [104] | 3.1% | 9.6% | 82.7% | 5.5884 [120] |
| first_absolute_reference_rank | 50 | 16 | 20 | 4 / 20.0% | 25.0% [16] | 13.7% | 62.5% | 25.0% | 7.0368 [20] |
| first_absolute_reference_rank | 56 | 17 | 23 | 6 / 26.1% | 88.2% [17] | 1.6% | 11.8% | 88.2% | 22.998 [23] |
| first_absolute_reference_rank | 57 | 21 | 45 | 24 / 53.3% | 95.2% [21] | 0.7% | 4.8% | 90.5% | 76.742 [45] |
| first_absolute_reference_rank | 58 | 51 | 76 | 25 / 32.9% | 82.4% [51] | 3.8% | 15.7% | 82.4% | 14.28 [76] |
| first_absolute_reference_rank | 59 | 77 | 87 | 10 / 11.5% | 75.3% [77] | 6.4% | 19.5% | 75.3% | 5.0365 [87] |
| first_absolute_reference_rank | 60 | 10 | 13 | 3 / 23.1% | 0.0% [10] | 22.3% | 70.0% | 0.0% | 8.8535 [13] |
| incumbent_ub_minus_m_minus_c | 1-2 | 8613 | 8618 | 5 / 0.1% | 95.2% [8613] | 1.8% | 4.0% | 91.2% | 9.41e-05 [8618] |
| incumbent_ub_minus_m_minus_c | 11+ | 24804 | 25191 | 387 / 1.5% | 86.0% [24804] | 4.5% | 11.8% | 84.9% | 0.046268 [25188] |
| incumbent_ub_minus_m_minus_c | 3-5 | 12076 | 12083 | 7 / 0.1% | 91.1% [12076] | 3.7% | 7.5% | 88.9% | 0.0002437 [12083] |
| incumbent_ub_minus_m_minus_c | 6-10 | 14783 | 14785 | 2 / 0.0% | 90.4% [14783] | 3.6% | 8.1% | 89.0% | 0.0008253 [14785] |
| incumbent_ub_minus_m_minus_c | <=0 | 318 | 318 | 0 / 0.0% | 95.9% [318] | 1.4% | 2.8% | 92.8% | 0.00012605 [318] |

### Capture and evaluation coverage

Capture slots sum the quotas for legal depths across launched collection operations. Capture observations include repeated runs. The final column counts distinct captured keys within each run that have no verified evaluation attempt.

| Remaining r | Requested capture slots | Verified captures | Captured without attempt |
| --- | --- | --- | --- |
| 4 | 1395 | 1278 | 0 |
| 5 | 1395 | 1260 | 0 |
| 6 | 1395 | 1231 | 0 |
| 7 | 1395 | 1181 | 0 |
| 8 | 1395 | 890 | 0 |
| 9 | 858 | 438 | 0 |
| 10 | 17659 | 16108 | 0 |
| 11 | 17035 | 16097 | 0 |
| 12 | 17524 | 16137 | 1 |
| 13 | 11075 | 8599 | 7 |

The incumbent buckets compare a saved feasible objective to static inference-time quantities. Absolute reference rank is the position of the first remaining job in the original frozen order. Depth, incumbent quality and reference order covary here, so their marginal summaries cannot establish whether stronger incumbents or different reference ordering shrink the teacher advantage.

### Run accounting

| Run | Charged wall s | Unique/hour | Attempted probes | Vector p50/p75/p90/p95 s [n] | CPU s/probe median [n] | Median vector/cap | Parents collected/enrolled | Pending | Outcomes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| balanced_v1 | 53,880 | 3,751.7 | 636487 | 0.002327 / 0.069849 / 1.0943 / 4.7834 [56548] | 0.010937 [24379] | 0.0% | 627/627 | UNAVAILABLE | {"PROVEN": 540, "QUOTA": 26451, "TIME_LIMIT": 2224} |
| expanded_train_v1 | 102.56 | 1.5599e+05 | 28415 | 0.0001286 / 0.00075767 / 0.0051029 / 0.01579 [4444] | 0.0022321 [516] | 0.0% | 465/465 | UNAVAILABLE | {"PROVEN": 468, "QUOTA": 108, "TIME_LIMIT": 1} |

| Run | Setup s | Queue wait s | Collection search s | Serialize s | Commit s | Dispatch s |
| --- | --- | --- | --- | --- | --- | --- |
| balanced_v1 | 22.648 | 1.3244e+05 | 41,235 | 9.0541 | 666.49 | 1,109.7 |
| expanded_train_v1 | 20.585 | 1.4195e+05 | 5.1715 | 0.42041 | 23.171 | 41.621 |

Across the saved runs, 664,902 candidate probes were recorded, including 398 unfinished probes. The runs charged 53,983 wall seconds in total, or 4,040.9 retained complete states per charged hour.

Probe counts are the emitted trial counts, including unfinished trials. A missing trial list provides no count. CPU per probe divides the saved total native CPU time by emitted trials. This can be coarse for short probes. Recorded native CPU time was zero in 0/24895 timed attempts. Vector/cap uses native whole-vector wall divided by its recorded limit. Use the per-source/depth rows to compare campaigns with different caps and enrollment policies. [Full group and timing summaries](group_summary.csv)

## Inference-time feature informativeness

Only fields in the verified pre-child schema enter the rank analysis. Within each state, Spearman ranks average exact ties. Eligibility requires three or more candidates with variation in costs and the feature. Undefined reasons are exclusive in that order. A state-only feature has no within-state variation and can still explain differences across states. Negative rho means higher feature values align with lower node costs. Candidate rank increases down the published reference order.

| Feature | Category | Eligible | <3 | Constant Q | Constant feature | Median rho | Median \|rho\| | Negative |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| missing_tools | candidate_incremental_cost_proxy | 7475 | 0 | 53104 | 15 | 0.18248 | 0.35355 | 34.5% |
| reference_rank | published_reference_order | 7490 | 0 | 53104 | 0 | 0.15419 | 0.31469 | 34.8% |
| last_magazine_overlap | tool_requirements_and_overlap | 7199 | 0 | 53104 | 291 | -0.12084 | 0.29194 | 60.9% |
| tool_count | tool_requirements_and_overlap | 7485 | 0 | 53104 | 5 | 0.018182 | 0.2895 | 46.6% |
| last_job_overlap | tool_requirements_and_overlap | 7143 | 0 | 53104 | 347 | -0.14043 | 0.28604 | 61.0% |
| prefix_union_overlap | tool_requirements_and_overlap | 7213 | 0 | 53104 | 277 | -0.046195 | 0.28398 | 53.5% |
| remaining_shared_uses | tool_requirements_and_overlap | 7478 | 0 | 53104 | 12 | 0.07695 | 0.27867 | 41.7% |
| c | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| incumbent_objective | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| m | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| n | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| parent_l4 | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| prefix_length | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| prefix_objective | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| r | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |
| root_l4 | state_only | 0 | 0 | 53104 | 7490 | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |

The descriptive reference-first heuristic hits an exact minimum in 89.5% of 60594 comparable states. Highest last-magazine overlap, with reference-first tie-breaking, hits an exact minimum in 90.8% of 60594 states. The offline teacher hits every exact minimum by construction. These descriptive correlations do not establish out-of-sample performance. [Full feature analysis](feature_correlations.csv)

## Frozen split coverage and leakage

| Split | Frozen original IDs | PE IDs | PE fingerprints | PE states | Production states |
| --- | --- | --- | --- | --- | --- |
| test | 100 | 0 | 0 | 0 | 0 |
| train | 472 | 305 | 305 | 8219 | 8219 |
| train_extension | 0 | 566 | 566 | 52375 | 52375 |
| validation | 102 | 0 | 0 | 0 | 0 |

The training union contains **60,594 train/train_extension rows** and has **0 integrity issues**. Manifest status is **VERIFIED_TRAINING_ONLY**. Split checks cover original IDs, aliases, normalized content fingerprints, parent traces, canonical state keys and reference contexts. The authoritative cross-size exclusions and optional reserved originals are applied during enrollment. Older exploratory participation alone does not change a frozen TRAIN assignment. The audit rechecks input hashes after analysis.

Cross-split overlaps across verified PE identities and verified frozen PI identities were zero.

Exact committed files and end-exclusive byte ranges appear in the union. [Split coverage](split_coverage.csv) · [Training-only union](training_union_manifest.json)

## Next collection and modeling experiment

Use the verified union to train initial PE students. For tuning, reserve whole original-instance fingerprints from the eligible training pool. Benchmark learned PE and published PE on the same frozen held-out originals, with the same initial incumbent and limits. Compare proof counts, elapsed time including inference, and visited nodes. Offline teacher agreement and regret on the frozen holdouts require PE labels for those originals.

Compare a tie-aware target with a cost-aware target such as log1p(Q_PE). Exact ties and material gains can coexist, so measure regret and gain on improvable states alongside exact-minimum agreement. XGBoost and a small MLP are candidate students. Neither training nor solver replay was performed during this audit.

In the audited sample, 89.3% of states had multiple exact minimizers and 91.2% of candidates per state were within 10% of best on average. Mean teacher gain was 3.7% with 8.9% of states above 10% gain. These observations favor retaining all exact ties in an initial target and checking whether relaxed labels dilute the useful ordering signal on improvable states.

Rerun from the repository root with `python -B 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py' --balanced-train 'PE-B&B/results/pe_depth1_dataset_v1/online/balanced_v1' --output-dir 'PE-B&B/results/pe_depth1_dataset_v1/e11_balanced_v1'`. Install Pillow for PNG output if needed.

## Figures

![teacher gain hist](teacher_gain_hist.png)
![best second gap hist](best_second_gap_hist.png)
![gain by remaining jobs](gain_by_remaining_jobs.png)
![state count by remaining jobs](state_count_by_remaining_jobs.png)
![all equal rate by remaining jobs](all_equal_rate_by_remaining_jobs.png)
![censor rate by remaining jobs](censor_rate_by_remaining_jobs.png)
