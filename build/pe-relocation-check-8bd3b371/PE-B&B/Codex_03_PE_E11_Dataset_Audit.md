# CODEX TASK 3/3 — PE-E11: Depth-1 PE dataset audit and training-readiness report

**Prerequisite:** Task 2 produced complete native PE Depth-1 vectors and a documented source/schema.  
**Mode:** Implement the audit, run it on **already committed** PE labels, check outputs, and write an evidence-based report. **DO NOT** train models, run new PE/PI solver searches, or generate Depth-1 labels while auditing.

## Objective

Make a PE counterpart to the existing **PI E11 exploratory data audit**. Read the original specification and report in the repo (expected references: `E11_Codex_Instructions.md` if accessible, `results/pi_depth1_dataset_v1/e11_audit/REPORT.md`, and its analysis code/CSV files). Match the **rigor, measures, tables, figures and provenance checks**, while adapting the decision semantics correctly:

- **PI E11:** chooses the job that defines the insertion branches.
- **PE-E11:** chooses the first *prefix-extension child* in a complete parent-subtree continuation; the remaining children are still searched in published PE order, with changing incumbent and identical exact pruning rules.

PE's ordering effect may be weak, substantial or highly state-dependent. **Do not assume** PE learns as easily as PI. The central scientific question is **whether the collected PE Depth-1 vectors contain enough learnable improvement over published PE reference ordering to justify training XGBoost/MLP, and in what state regimes.**

## 1. Inputs, identity and validation

1. Discover the Task 2 PE archive(s) and **committed offsets** in `PE-B&B/results/pe_depth1_dataset_v1/online/`, the PE schema/source manifests and the currently approved frozen original-instance partition. Read only fully committed records from each source; do not treat a partial trailing line as valid.
2. Load **complete** evolving-incumbent candidate-cost vectors only. Keep **censored** vector attempts, unfinished candidates and any hypothetical fixed-optimum/legacy PE labels out of the main dataset. Document excluded counts and reasons by source, family, original size and remaining-job count. If Task 2 has emitted only small test fixtures, analyze those separately and say **insufficient real PE data** rather than manufacturing a large report.
3. Deduplicate on the PE **canonical replay state** including original instance fingerprint, ordered prefix, incumbent objective+full sequence, frozen reference order and PE policy/rule/counting convention. Confirm duplicate payloads agree; conflicting keys are quarantined and reported. Deduplicating solely by `prefix` or original instance ID is invalid.
4. Validate each vector: `r == len(remaining)`, ordered IDs consistent with legal extensions, one and only one cost for each candidate, `Q_PE` finite nonnegative integers, exact `published_PE_first` in candidate set, all `features` paired to candidate IDs and matching declared schema, complete/proven status for every counterfactual, valid incumbent witness and source `published_PE` trajectory.
5. Verify the baseline's first-child decision **from saved reference-order metadata** or independently reconstruct it using the *actual published PE* selector without B&B search. If its reconstruction is impossible, mark baseline-dependent statistics `UNAVAILABLE` and explain; do not guess from Q costs.
6. Provide a deterministic read-only rerun script; do not modify solver code, source JSONL, commit ledgers, original manifests, the historical PI E11 split, or PE generator state.

## 2. Teacher gain / ambiguity metrics (state weighted)

For each valid complete PE state `s`, define `q[j] = Q_PE(s,j)`, `q* = min_j q[j]`, `j_PE` = first job of the unmodified published PE ordering, `q_PE = q[j_PE]`. The second order statistic `q2` **includes exact ties**.

- **PE-vs-teacher agreement:** `j_PE in argmin_j q[j]` (ties accepted).
- **Best possible PE override gain:** `gain = (q_PE - q*) / max(1, q_PE)`; report mean, median, p10, p90 and fractions with gain `>0%`, `>5%`, `>10%`, `>25%`, `>50%`.
- **Near-optimal ambiguity:** number and **within-state fraction** of candidates with `q[j] <= (1+t)*q*` for `t = 0, 0.05, 0.10, 0.20`, using exact integer comparisons for percent thresholds; rate of multiple exact minimizers; best/second-best gap `(q2 - q*)/max(1,q*)`, null when only one candidate.
- **Raw cost magnitudes:** distributions of `q_PE`, `q*`, candidate minimum/maximum, coefficient of variation or range, and candidate count. Report fractions where **all candidate costs are identical**, where baseline is strictly suboptimal, and where the improvement is material. These identify whether child-ordering is learnable.
- Sum of `q_PE` and `q*` may be shown only as **sum of counterfactual parent continuations**. Make clear it is **not** an end-to-end runtime speedup, and tree work from different saved states overlaps.
- Report metrics both **overall** and by: exact remaining-job `r`, bins `2–4`, `5–6`, `7–10`, `11–13`, `14+`; original job count `n`; family; source run/parent; baseline incumbent quality (e.g., saved `UB-(m-c)` buckets, if inference-time valid); and reference-order rank/order features. Include counts and defined/undefined denominators for every metric.
- Where available, distinguish trajectories initialized with a simple original-order incumbent from **true C-B&B post-preprocessing** incumbent states; don't pool them without labeling the source difference.
- State-count plots and per-`r` tables must explicitly reveal both **depth imbalance** and **censoring/selection bias** from costly earlier states. Report attempted vectors and their censored proportion (if source ledgers permit) alongside complete-only labels.

## 3. Feature informativeness (no leakage)

Use only the PE `feature_schema.json` fields that are available at **live inference time before exploring any child**. No teacher costs, later incumbent updates, proof outcomes, parent-specific probe runtimes, full optimum or future sequence information.

- For each candidate-varying feature, compute **within-state Spearman rho(feature_j, q[j])** on states having at least 3 candidates, nonconstant costs, and nonconstant feature values; average ranks for exact ties. Report eligible state count, undefined count by reason, median rho, median absolute rho, and fraction of negative correlations. Report top 20 feature entries with **names from the actual schema**.
- Note that state-only features have undefined within-state rho; never interpret that as lack of usefulness across states. Separate baseline/reference-order-correlated features from tool-overlap and cost/bound features.
- Report how often the strongest simple heuristic (e.g., first in PE reference order; highest candidate tool overlap, if present) matches the exact minima; label these **offline upper bounds or descriptive baselines**, not solver speedups.
- If data are too small, still produce correctly denominator-labeled descriptive summaries and explicitly withhold unreliable inference. Do **not** train XGBoost or MLP in this task.

## 4. Grouped split and global dataset-leakage audit

The PI E11 partition is already **frozen**: `472 TRAIN / 102 VALIDATION / 100 TEST` original E11 IDs (actual membership defined by `results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv`), and later approved `train_extension` enrollments. **Do not generate a new independent random 70/15/15 split for PE.**

- Reuse the **same original-instance assignments** for all PE states whose original IDs exist in PI E11. Keep newly approved original parents in `train_extension`; never move existing VALIDATION/TEST originals to TRAIN.
- Exclude the cross-size held-out benchmark originals and explicitly reserved future evaluation originals from training, matching by canonical IDs, aliases **and normalized content fingerprints**. Older exploratory cohorts that overlap legitimate E11 train are not automatically forbidden, per agreed policy.
- Check original IDs, fingerprints, parent traces, canonical state keys and reference-context identities for duplicates or train/val/test overlap. Report zero if validated, otherwise list precise offenders and make the training-union manifest **FAIL CLOSED**.
- Do not silently use frozen PI validation/test labels for PE training. Whether PE contains genuine validation/test PE labels or only training labels, describe the status honestly. If no held-out PE labels exist, provide a **split coverage and future collection plan** without fabricating evaluation scores.
- Publish a PE training-only union **manifest** referencing exact committed byte offsets/files, split assignments, source policy and feature schema. Preserve original input archives, PI E11 split and PE ledgers byte-for-byte.

## 5. Sampling-efficiency and next-experiment recommendations

Compute (from saved attempt metadata, not guesses):

- attempted vs completed vs censored vectors per `r`, `n`, family and trajectory source;
- attempted candidate continuations, total charged wall time (including censored attempts), median/p75/p90/p95 **whole-vector** time, throughput of **unique complete state vectors/hour**, and source pool exhaustion;
- distribution of child count and measured CPU time/probe, full-vector cap usage, queue/generation overhead, and any bias toward easy late nodes;
- whether stronger incumbents and reference ordering shrink the teacher advantage.

Recommend the **next dataset collection distribution** based on both (a) scarcity/teacher gain and (b) obtainable complete labels per wall hour. Avoid promising a fixed multi-hour budget will produce a given number of PE labels. Recommend whether initial student target is tie-aware classification, 10% near-best ranking, pairwise/cost-aware ranking, or `log1p(Q_PE)` regression. Mention XGBoost and small MLP as initial candidates, but base the choice on PE results, not PI performance alone.

## 6. Output artifacts

Create `PE-B&B/results/pe_depth1_dataset_v1/e11_audit/` with:

- `run_pe_e11.py` — deterministic, read-only dataset audit, using existing loaders and immutable committed offsets;
- `REPORT.md` — real numeric tables, PE target definition, source census, invalid/censored exclusions, base/teacher gains, ties and candidate distribution, family/size/depth stratification, features, leakage audit, data efficiency, limitations and model-target recommendations;
- `state_metrics.csv` — replay state key, source instance/parent/family, original n, remaining r, reference-first ID, candidate count, `q*`, `q_PE`, gain, exact ties, near-best counts, second gap, feature schema version, split;
- `group_summary.csv` — **explicit denominators** for every group and metric;
- `feature_correlations.csv` — full per-feature correlations/eligibility;
- `source_census.csv`, `invalid_or_excluded_records.csv`, `split_coverage.csv`, `training_union_manifest.json`, `audit_manifest.json` (input hashes/committed byte offsets/settings);
- `teacher_gain_hist.png`, `best_second_gap_hist.png`, `gain_by_remaining_jobs.png`, `state_count_by_remaining_jobs.png`, plus a **PE order-insensitivity plot** (e.g. `all_equal_rate_by_remaining_jobs.png`), and a **censor_rate_by_remaining_jobs.png** only if attempts metadata supports it.

If an image library is unavailable, output reproducible plot-ready CSV and log the dependency blocker rather than falsely claiming figures were generated.

## 7. Tests and acceptance criteria

1. Unit fixtures with intentional ties, one-candidate vectors, reversed candidate order, censored vector, corrupt JSONL last record, duplicate state key, conflicting payload, wrong incumbent witness, missing candidate, and mismatched schema.
2. Synthetic known vectors to verify gain, exact ties, 5/10/20% near-best counts, second-order gap including ties and zero/one-node denominators.
3. Within-state Spearman fixtures for constant feature/cost, tied ranks, and sign interpretation.
4. Strict split tests for E11 original ID, `train_extension`, aliases/content fingerprints, cross-size/reserved exclusions, and quarantine-on-uncertain-identities.
5. Read-only regression: hashing archived inputs before/after analysis yields identical hashes; no native solver process is invoked.
6. Actual saved-data audit (where complete PE records exist) with checked invariants: `q* <= q_PE`, `gain in [0,1]`, baseline first job legal, no incomplete vectors included, all valid state identities unique, no leakage.
7. If only small smoke-test data exist, **do not** present stable empirical claims; still ship working audit and fixture results, mark full E11 study **PENDING MORE REAL DATA**, and provide a rerun command.

## Codex final response

List changed files, test commands/results, real data counts and exclusions, main measured findings (or explicit insufficient-data status), exact report location and a one-line command to rerun the read-only audit. **No PE label generation, no model training, no original data/split mutation.**
