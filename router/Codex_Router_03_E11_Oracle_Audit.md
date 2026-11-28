# CODEX ROUTER TASK 3/3 — Router-E11: Oracle routing potential, dataset quality and learning-readiness audit

**Prerequisite:** Task 2 has saved genuine, validated *paired post-preprocessing exact PI/PE solver outcomes*, and Task 1 marked the C-B&B pipeline genuinely publication-faithful. If only pilot/synthetic data exist, produce descriptive tables and report **INSUFFICIENT REAL DATA**; do not invent improvement claims.  
**Mode:** IMPLEMENT THE READ-ONLY AUDIT + RUN IT ON ALREADY SAVED DATA + REPORT. **No native solving, no new labels, no model training, no edits to dataset archives or split manifests.**  
**Purpose:** This is the router counterpart to the existing **PI E11** and **PE-E11** audits. Its primary question is: **How much end-to-end runtime can we plausibly save, on previously seen training instances, by choosing the faster exact solver after C-B&B preprocessing instead of using the paper's threshold `UB-(m-c) <= 4`?**

## 0. Inspect actual data and established audit conventions

- Read the source E11 PI specification and report (`E11_Codex_Instructions.md`, `results/pi_depth1_dataset_v1/e11_audit/REPORT.md`) and new PE-E11 audit. Match their provenance, honest exclusions, grouped original-instance splits, versioning, plots, and clear denominators, **not** their candidate-vector metrics—here there is **one example per post-preprocessing original instance**, with two solver actions.
- Locate Task 2's frozen schema, committed JSONL offsets, preprocessing outcome records, actual paired outcomes, attempt ledgers, feature schema, original ID/fingerprint registry and paper-fidelity markers.
- No invented numbers, no reusing standalone-PI vs standalone-PE runtimes as post-C-B&B runtime pairs, and no mixing full published preprocessing with a `NON_PUBLISHED_VARIANT` sample.
- Keep `PROVEN`, `TIME_LIMIT`, `ERROR`, proof-validity and censoring separate throughout the report.

## 1. Input census, eligibility and integrity

Reconstruct a read-only, immutable, canonical view of the campaign:

1. Source counts: original candidate catalog; ineligible split/reserved; attempted preprocessing; `PREPROCESS_PROVEN`; route-eligible; attempts without full pair; full paired records; PI/PE prove/timeout/error breakdown; retries and duplicate snapshots; total spent compute time.
2. Only accept a paired record if it has the **same complete snapshot hash** for both actions, same original fingerprint, consistent published route, verified feasible incumbent/UB, valid LB, actual solver configuration/version, matching per-solver cap semantics, independent search context, and valid status/elapsed. Quarantine bad/ambiguous records with reasons.
3. Deduplicate by original fingerprint + preprocessing configuration/seed/version + common snapshot hash + solver pair/config + cap/replicate identity; never average unrelated seeds/caps or confuse retries with new independent instances. Resolve aliases before exclusion.
4. Verify both proven exact policies return the same optimal objective; independently validate returned permutation cost. If one proves and the other times out, ensure no contradiction with the timeout solver's valid incumbent/LB. A disagreement is a **hard integrity error** and must be reported and excluded.
5. Read only fully committed JSONL records/byte offsets. Ignore partial tail after crash. Do not change ledgers/archives. Record input file hashes and committed offsets in `audit_manifest.json`.
6. **Leakage audit:** Reuse frozen PI E11 original partition membership (472 TRAIN / 102 VALIDATION / 100 TEST), and durable `train_extension` assignments, not a new random split. Exclude validation/test and cross-size/reserved originals from training; require canonical ID + aliases + content fingerprints. Previously exploratory benchmarked originals remain eligible only if they were explicitly already assigned TRAIN. Report any split conflicts. Never derive features from the solved optimal objective or from future solver outcomes.
7. Report cohort representativeness: original n, family, tool count, capacity, gap bucket, routing baseline side, preprocessing-proven fraction, attempted vs successful/censored label pairs. Training-only sampling can be biased; document what the sampled pairs represent, and **do not** claim they are a random sample of all SSP instances.

## 2. Correct oracle / baseline definitions (censor-aware)

Let `C(I)` be the **same per-solver final-stage cap** for both exact algorithms for instance `I`, `t_pre(I)` the shared preprocessing runtime, and `p(I) = PE if UB-(m-c)<=4 else PI` the published decision.

For a **valid exact solver result**:

- `status_a = PROVEN`: `T_a` is observed elapsed end-to-end **final-stage wall** (including any solver startup/model load when applicable); exact proof-time observed. `c_a = T_a` (capped at C only if the native timing semantics are documented and consistent).
- `status_a = TIME_LIMIT`: true proof time is **right-censored**, not equal to C. Define `c_a = C` for the **fixed-cap charged runtime objective only**. Keep proof status and separately record actual observed elapsed time, native/external cap discrepancies, and any valid lower/upper bounds.
- `status_a = ERROR`: exclude from cap-oracle comparisons; don't treat crash as a timeout or successful proof.

For each valid pair:

- `cost_base = t_pre + c_{p(I)}`.
- `cost_oracle_cap = t_pre + min(c_PI, c_PE)`.
- `cap_regret = c_{p(I)} - min(c_PI,c_PE)` (preprocessing cancels).
- `cap_oracle_gain = cap_regret / max(epsilon, cost_base)` as **end-to-end** percent improvement, `epsilon` a documented numerical floor; also report final-stage-only gain with explicit denominators.
- `routing_disagreement = (p(I) != best cap-action)` when **strict best** exists; if equal charged costs, it's a `TIE` rather than a mistake. Distinguish both-proven with exact seconds, one-proven/one-timeout (provable fixed-cap preference), and both-timeout (unknown best-to-proof; typically cost tie at cap).
- `oracle_proof_choice`: when one policy proves and other times out, Oracle-at-cap can prove even if baseline fails. Track **number of additional optimality proofs** attainable under the fixed cap, separate from charged savings.

**Critical limitation:** `min(c_PI,c_PE)` is a retrospective *fixed-cap oracle lower bound on charged cost*, not a feasible learned policy, not a lower bound on uncapped total time-to-optimality, and not an observed solver speedup. If both policies timeout, no true runtime ordering is identified. Don't assign winner based on partial node counts/objective quality.

## 3. Required descriptive metrics and tables

Report **actual numerators and denominators** (number of independently labeled original instances, not number of solver runs) for:

- Breakdown: 0/1/2 solvers proved; PI-only proof, PE-only proof, both proof, neither proof, errors, preprocessing-proven, baseline route proportions, all by original size and family.
- Baseline threshold correctness/agreement on identifiable cases; tied decisions and **unknown cases** reported separately rather than omitted from the denominator without explanation.
- Oracle-cap `sum(cost_base)` vs `sum(cost_oracle_cap)` and associated aggregate reduction; paired median/mean per-instance regret, p50/p90/p95/max, and fractions with regret `>0`, `>1s`, `>10s`, `>60s` (thresholds adjustable but label exact ones used). Show end-to-end and final-stage-only aggregates separately.
- Baseline proof count vs retrospective oracle-at-cap proof count, and how many additional proofs are due to the alternative solver. Show which instances and statuses support that statement.
- Stratification by **exact gap** (and buckets `<=2`, `3-4`, `5-6`, `7-10`, `>10`), original job count, family, `UB`, `LB`, HGS used, route side, degree of tool-sharing, and saved preprocessing stages. No table without sample sizes.
- Small sample/dominance: top 10 *positive* regret instances plus top 10 *negative effects from alternative route* (e.g. forced opposite solver costs more), with IDs/families/config/status and whether sums are dominated by a handful of outliers. A perfect oracle cannot have negative regret by definition; **do not** invent an `oracle loss` measure to fill this table.
- Distribution of `t_pre`, `c_PI`, `c_PE`, solver nodes (proofs only for paired node comparison), timeouts, and measured label-generation wall per successful pair. Distinguish preprocessing cost (common) from paired data collection overhead.
- Comparison against simple `Delta` threshold alternatives **only as a descriptive retrospective sweep**, with thresholds e.g. `0..12` on TRAIN and cap-aware fixed-policy charged cost. Clearly mark the best TRAIN threshold as **tuned on train / not a held-out result**. No peeking at test/reserved originals. The original threshold 4 must be included. Optionally show leave-one-family-out diagnostic stability when sample size allows, not claim independent validation.
- Feature relevance: each cheap pre-route feature's association with `log(cost_PE/cost_PI)` **on jointly PROVEN pairs only**, plus separate association with identifiable cost preference and cap regret on cap-aware pairs; report missing/censored counts, ties, and when correlations are not defined. No future outcome leakage. A feature-only model is not trained in this task.
- Cohort selection bias and throughput: complete pairs / attempted originals / wall hour, portion exhausted on two-timeout cases, per-size/gap yield; explain whether route-eligible sample is skewed toward easy preprocessing survivors or hard censored cases.

Confidence/uncertainty: on enough independent originals, provide bootstrap intervals for **aggregate cap-oracle gain, threshold baseline agreement, and extra oracle-at-cap proofs**, resampling by original instance (and optionally stratifying family). Do not bootstrap candidate rows or multiple replicates as though independent. If N small, explicitly say intervals are unstable / descriptive only.

## 4. Router feasibility and model-target recommendations

The report must answer the following **from the real collected observations**:

1. Is the original threshold surprisingly good? Is there **material avoidable cap regret**, especially on large/hard instances?
2. Are mistakes concentrated near gap 4, or do structural features matter even for the same gap?
3. How many **informative examples** are there after excluding `PREPROCESS_PROVEN`, two-timeout unknown preferences and invalid pairs? Is the dataset enough to learn a router (vs needing broader data)?
4. Does a **re-tuned scalar threshold** already capture most of the capped oracle potential? This is a critical baseline for any subsequent ML claim.
5. Recommend model targets: binary XGBoost only on identifiable outcomes, **cost-sensitive** classification/decision regret, capped-runtime regression with proper censoring disclosure, and survival models when censoring warrants. Explain which target is identifiable and why. Do not assume `TIME_LIMIT` is the true runtime.
6. Suggest a cautious first learning experiment using frozen **TRAIN** data and held-out **validation** for hyperparameter choices, saving untouched test/cross-size instances for final evaluation. A learned router should be compared with published `Delta=4` and **validation-tuned scalar Delta**, as well as retrospective cap oracle.
7. We ultimately may extend router choices to `PI`, `ML-PI`, `PE`, `ML-PE`, but **do not** silently relabel original PI/PE runtime pairs as learning labels for those four options. They require their own matched counterfactual measurements after the learned solvers are frozen.

Do not declare a learned router worthwhile just because the oracle differs on a few easy, negligible-time instances. Our primary end goal is **end-to-end full C-B&B runtime and proof-count improvement**, not decision classification accuracy.

## 5. Outputs

Create `results/cbb_router_dataset_v1/e11_audit/` or the repo-consistent counterpart with:

- `run_router_e11.py`: deterministic **read-only** report builder with configurable archive/offset input; no calls into native solvers.
- `REPORT.md`: proof/timeout provenance, real tables, cost definitions, threshold 4 vs capped oracle, regret by family/n/gap, observations about informative labels and learning feasibility, limitations and next collection targets.
- `source_census.csv`, `invalid_or_excluded.csv`, `paired_instance_metrics.csv` (one original per independent config/replicate), `group_summary.csv`, `threshold_sweep_train.csv`, `feature_associations.csv`, `split_coverage.csv`, `audit_manifest.json` (input hashes/committed offsets and version hashes).
- Figures, if Matplotlib installed: `cap_regret_hist.png`, `regret_by_gap.png`, `proof_counts_by_n.png`, `baseline_vs_oracle_charged.png`, `route_eligibility_by_n.png`, `censoring_by_n.png`. Else write plot-ready CSV and record that plots were unavailable; never claim missing output exists.
- Optional `DATASET_READINESS.md` explaining counts of identifiable training examples and exact blockers to production labeling/training.

## 6. Acceptance tests

1. Synthetic fixture: published router chooses PI/PE correctly at `g=4` boundary, matching stored baseline route; both-proven ties; PE faster; PI faster.
2. One-proven/one-timeout correctly produces a fixed-cap preference and extra oracle proof when baseline timed out; neither-proven correctly yields `UNKNOWN` true winner even if partial nodes differ.
3. `charged_cost` always nonnegative and bounded by cap for valid runs; `cap_regret >= 0` with numerical tolerance; Oracle capped cost `<=` baseline capped cost; one preprocessing cost per hypothetical solve.
4. Different solver caps or different snapshots are rejected; errors not converted to timeouts; proof objective disagreement invalidates pair.
5. Stable dedup and read-only committed-offset handling after interrupted JSONL append; input archives/checkpoints/partition manifests byte-for-byte unchanged by audit.
6. Strict frozen TRAIN / train_extension vs validation/test/reserved/cross-size isolation, including matching normalized input fingerprints and ambiguous aliases.
7. Correct threshold sweep with no access to held-out labels; compute from true observed cost/censor fields, not an unobserved runtime estimate.
8. On actual saved dataset run audit once, inspect report for plausible figures, and validate that all group totals reconcile with the input census. If there is only a small pilot, mark **PENDING REPRESENTATIVE DATA** explicitly.

## Codex final response

List changed code/tests, exact source data/complete paired counts, preprocessing-proven and censoring counts, baseline threshold agreement where identifiable, measured fixed-cap oracle advantage or honest insufficient-data statement, and the path to `REPORT.md`. End with one real copy-pasteable PowerShell command to rerun the **read-only audit**. Do **not** train the router, start a long label-generation run, or change frozen manifests.
