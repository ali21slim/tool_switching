# Router Dataset: Fix Collection Bottlenecks, Complete E11, and Prepare for Training

## Objective

Make the router dataset genuinely ready for an initial model-training experiment.

Do not merely rerun the existing two-pair pilot or regenerate the same report. Inspect the current implementation, identify and fix the causes of poor informative-label yield, collect a representative paired PI/PE dataset from eligible training originals, rerun the Router E11 oracle audit, and produce clean training/validation artifacts.

The previous `REPORT(3).md` is the starting point. Read it and inspect the exact code, manifests, archives, logs, and Task 2/Task 3 implementations that produced it.

### Facts established by the previous report

- `pilot_v1`: catalog 1,730; selectable 290.
- Only 6 preprocessing attempts were made.
- 4 were solved during preprocessing.
- Only 2 reached final PI/PE routing.
- Both paired originals had PI and PE time out at a 0.5-second final-stage cap.
- There were 2 valid pairs but 0 identifiable solver preferences.
- No hard integrity findings, missing completed pairs, unusable pair rows, or interrupted phases were reported.
- Author-executable parity with the complete published C-B&B remains unverified.
- The report's bootstrap rule is already agreed: require at least 30 independent originals per protocol before calculating bootstrap intervals. Below that, report descriptive statistics only.

The pilot therefore does **not** establish that the audit implementation is broken. It establishes that the pilot was too small and its 0.5-second cap produced no informative comparisons. Diagnose the actual cause of the six-attempt limit and the low informative yield before changing code.

---

## 1. Repository and provenance audit — do this first

Inspect:

1. The current router paired-runtime generator.
2. The Router E11 audit implementation and its tests.
3. The latest Task 2 instructions and saved protocol.
4. `pilot_v1` archives, committed offsets, manifests, logs, and source census.
5. The original SSP catalog and frozen E11 split.
6. The current `CBB_without_HGS` implementation and the status of the independent enriched-HGS implementation.
7. The PI-B&B and PE-B&B solver entry points, timeout handling, snapshot serialization, and result verification.

Produce a short diagnosis identifying:
- Why only six preprocessing attempts were scheduled.
- Whether six was an intentional pilot limit, a scheduler cap, a sampling bug, or an exhausted eligible roster.
- Why four of six instances were solved during preprocessing.
- Why the two routed pairs both timed out.
- Whether the 0.5-second cap was a pilot-only setting or an unintended production default.
- Whether the generator can safely restore the same post-preprocessing state for both solver arms.
- Whether external watchdog termination is being confused with a valid solver timeout.
- Which changes are required in code versus only in campaign configuration.

Do not infer a code defect from the small pilot if the cause was simply the pilot command's limits.

---

## 2. Eligibility, split, and leakage rules

Use only eligible frozen E11 TRAIN originals for this initial dataset.

The frozen E11 split is authoritative:
- Preserve originals marked TRAIN even if the generic catalog split calls them validation or test.
- Exclude frozen E11 VALIDATION and TEST originals.
- Exclude explicit holdouts, reserved parents, cross-size cohorts, and all aliases of excluded originals.
- Preserve the frozen split files and archives unchanged.
- Do not use any E11 validation/test or cross-size evaluation result to train, tune, select thresholds, or choose features.
- Keep every alias of an original in the same partition.
- Do not allow one original or parent to appear more than once as an independent observation.

For model development, create a deterministic, original-level train/validation partition *within the eligible frozen E11 TRAIN roster* (default 80/20, stratified as far as feasible by benchmark family and job-count band). Keep the frozen E11 VALIDATION, TEST, and cross-size cohorts untouched for later external evaluation. Save the exact partition manifest and seed.

The previous report identified 290 selectable catalog entries; recompute the current eligible roster rather than hardcoding this count.

If the eligible roster is too small to support the proposed collection targets, report the actual maximum and explain why. Never relax exclusions to hit a target.

---

## 3. Fix the sampling and preprocessing-throughput bottleneck

The current pilot attempted only six originals. Determine why, then implement a production-capable scheduler.

Requirements:

1. Enumerate all eligible TRAIN originals before scheduling.
2. Use stratified selection across benchmark family and job count.
3. Prioritize larger, route-eligible instances because the previous small instances were frequently solved during preprocessing.
4. Do not restrict collection to only the largest instances: retain coverage across available sizes and families.
5. Continue selecting new originals until the training-readiness target is reached or the eligible TRAIN roster is exhausted.
6. Avoid repeatedly selecting aliases or duplicate parent instances.
7. Persist progress and sampling decisions so an interrupted campaign can resume without losing completed work.
8. Report preprocessing proof rate by family and size, as well as the fraction reaching the final routing stage.

Preprocessing must be run once per original. If it proves optimality, record that result and do not create a final-stage pair for that instance.

Do not alter the published preprocessing logic merely to increase the number of routed examples. Do not bypass a preprocessing proof or fabricate a routing state.

---

## 4. Increase the final-stage runtime cap and handle censoring correctly

The previous 0.5-second cap is too restrictive for useful comparisons on the observed instances.

Implement configurable paired runtime caps with these defaults:

- Initial paired cap: 10 seconds per solver.
- If **both** arms time out, escalate the same pair to 30 seconds per solver.
- If both arms still time out, escalate to 120 seconds per solver, subject to the campaign's configured total compute budget.
- Stop escalation as soon as a pair has an identifiable winner: both solvers prove, or one proves while the other times out at the same cap.
- If both time out at the maximum cap, retain the pair as doubly censored and do not invent a winner.

Escalation must preserve paired comparability:
- Both arms for an original must use the same final cap.
- If safe solver checkpoints exist, resume both from their own valid checkpoints.
- Otherwise rerun both from the identical saved post-preprocessing snapshot with the larger common cap. In that case, retain the final common-cap run as the authoritative observation; do not add repeated attempts as independent samples.
- Store all earlier attempts as escalation history, not as separate originals.

A timeout is a censored observation, not an exact runtime. A crash, invalid state, corrupted output, or failed proof verification is an infrastructure failure, not a timeout. Retry infrastructure failures under a bounded retry policy and record every retry.

For each arm record:
- Solver identity and version/commit.
- Exact configuration and compile mode.
- Actual wall time.
- Common cap.
- Timeout/censoring indicator.
- Proof status and independently verified objective if proved.
- Explored nodes and other available final telemetry.
- Exit code and termination reason.
- Whether the result came from a resumed checkpoint or a clean rerun.

If both arms time out, the pair remains useful for censored-runtime analysis and coverage reporting, but it is not an identifiable binary preference.

---

## 5. Ensure paired runs are fair and reproducible

For each route-eligible original:

1. Save one complete, immutable post-preprocessing snapshot.
2. Save the incumbent sequence, incumbent objective/UB, valid lower bound, gap, and all solver-relevant state.
3. Restore the same snapshot independently for PI and PE.
4. Verify restoration by comparing state hashes and critical fields before each arm.
5. Ensure neither solver can mutate the snapshot or the other arm's state.
6. Run arms sequentially by default to avoid CPU contention corrupting wall-time comparisons.
7. Alternate or randomize PI-first versus PE-first order using a recorded seed to reduce systematic order effects.
8. Use identical CPU resource limits, process priority, binary optimization level, and timeout semantics.
9. Do not run unrelated heavy jobs concurrently with paired timing experiments.
10. Count preprocessing wall time once in each hypothetical end-to-end route cost.

If a worker is externally killed before final telemetry is written, preserve only verified starting-state information and classify the run as externally interrupted/censored according to the protocol. Do not fabricate nodes, proof status, or a completed result.

---

## 6. Training-readiness targets

Use the following as project collection targets, not universal statistical guarantees.

### Preferred initial dataset

- At least 100 valid, independent paired originals.
- At least 50 identifiable preferences (both proved, or one proved while the other times out under the same cap).
- At least 30 independent originals for bootstrap intervals.
- Coverage across at least three benchmark families and multiple job-count bands, where the eligible catalog permits.
- Meaningful representation of instances on both sides of the published gap threshold of 4.

### Minimum prototype fallback

If the eligible TRAIN roster is exhausted or the configured campaign budget is reached before the preferred target:

- Aim for at least 50 valid independent pairs.
- Aim for at least 30 identifiable preferences.
- Bootstrap intervals remain disabled unless there are at least 30 independent originals for the specific protocol/metric being bootstrapped.
- Clearly label any model trained on this smaller dataset as a preliminary prototype, not a validated router.

Do not count multiple caps, retries, aliases, or solver arms as independent originals.

If neither target is reached, still produce the best valid dataset and a precise explanation of the limiting factor. Do not relax split protections or label double timeouts as preferences to meet the target.

---

## 7. Router E11 audit: fix and rerun completely

After collection, rerun the full Router E11 audit on the committed dataset.

Verify that the audit:
- Reads committed offsets and archives correctly.
- Reapplies frozen eligibility and alias deduplication.
- Checks snapshot and witness consistency.
- Recomputes pre-route features from the saved pre-routing state.
- Uses only features available before the routing decision.
- Verifies exact results and objective charges.
- Distinguishes preprocessing proofs, route-eligible originals, valid pairs, informative pairs, and censored pairs.
- Uses correct denominators for every metric.
- Does not report 0/0 agreement as 0% or 100%; report it as undefined.
- Does not treat a double timeout as a known proof winner.
- Does not claim uncapped speedup from capped observations.
- Includes preprocessing once in end-to-end hypothetical route costs.
- Computes the published baseline decision using PE when gap <= 4 and PI when gap > 4.
- Computes the fixed-cap oracle as the retrospectively cheaper charged alternative, clearly identifying it as an oracle lower bound rather than a deployable policy.
- Keeps threshold sweeps and all model-selection analysis within the training partition.
- Reports bootstrap intervals only when at least 30 independent originals support the relevant protocol/metric; resample original-level paired observations, keeping both arms together.
- Flags heavy censoring and small samples even when the bootstrap threshold is met.

Report, at minimum:
- Source census and exclusion counts.
- Preprocessing proof rate by family and size.
- Route eligibility by family and size.
- Valid paired rows and informative preferences.
- Both-proved, PI-only, PE-only, and neither-proved counts.
- Published threshold agreement on identifiable cases.
- Baseline charged runtime versus oracle charged runtime.
- End-to-end and final-stage regret distributions.
- Extra proofs under the oracle.
- Censoring rate by size, family, and gap.
- Threshold sweep on TRAIN only.
- Feature coverage and missingness.
- Sampling/collection throughput and compute time.
- Explicit limitations and learning-readiness decision.

Preserve the prior report and pilot archive. Write a new versioned audit output; never overwrite frozen source artifacts.

---

## 8. Features and label schema for the first router models

Create one row per independent original that reaches routing.

Only include features available after preprocessing and before choosing PI or PE.

Start with:
- Number of jobs, tools, and magazine capacity.
- Incumbent UB, valid LB, UB-LB, and published gap UB-(m-c).
- Per-job tool-demand statistics.
- Tool-frequency and tool-sharing statistics.
- Pairwise job-tool overlap summaries.
- Incumbent sequence structural statistics.
- Preprocessing duration and documented preprocessing outcomes available at the routing point.
- Any additional inexpensive, deterministic, pre-route features already supported by the code.

Do not include:
- PI/PE runtime.
- PI/PE explored nodes.
- Final solver proof status.
- Any post-routing or post-search information.
- Test, cross-size, or held-out labels.

Store both raw measurements and derived fields. Document units, missing-value handling, feature availability time, and schema version.

For labels, preserve:
- `pi_runtime_observed`
- `pe_runtime_observed`
- `pi_censored`
- `pe_censored`
- `common_cap_seconds`
- `pi_proved`
- `pe_proved`
- `identifiable_preference`
- `preferred_solver_under_cap` (nullable)
- `pi_charged_seconds`
- `pe_charged_seconds`
- `published_router_choice`
- `oracle_choice_under_cap` (nullable when the comparison is not identifiable)
- `preprocessing_seconds`
- `end_to_end_pi_charged_seconds`
- `end_to_end_pe_charged_seconds`
- `original_id`, `parent_id`, `family`, `n_jobs`, `gap`, and split/provenance fields.

Never turn a censored runtime into an observed completion time. Keep observed and charged times as separate columns.

---

## 9. Keep diagnostic and publication provenance separate

The current pipeline is explicitly `CBB_without_HGS`, and author-executable parity with complete published C-B&B is unverified.

Therefore:

- Continue using `CBB_without_HGS` for diagnostic development if the enriched HGS implementation is not yet integrated and verified.
- Tag every record, manifest, report, and model artifact with the exact pipeline variant and commit.
- Never mix `CBB_without_HGS` records with a later full-HGS C-B&B dataset in one training/evaluation table without an explicit pipeline-version feature and a justified compatibility analysis.
- Do not describe diagnostic results as results against the complete published C-B&B.
- If the independently implemented enriched HGS is ready, run its correctness/parity checks and create a separate full-pipeline collection campaign.
- Keep the paired PI/PE final-stage protocol identical within each pipeline variant.

The immediate objective is to make a useful, clearly labelled diagnostic router dataset. Full published-pipeline claims remain blocked until HGS and preprocessing parity are verified.

---

## 10. CPU efficiency, checkpointing, and Windows reliability

Reuse the optimized PI/PE execution infrastructure where appropriate.

Implement:
- Bounded worker count and explicit CPU resource allocation.
- Sequential paired timing within each original by default.
- Durable atomic checkpoint writes that work on Windows.
- Unique temporary filenames per writer; prevent concurrent writers from replacing the same manifest/ledger.
- Safe recovery after process termination.
- Idempotent commits and duplicate-pair prevention.
- A campaign lock to prevent two generators from corrupting the same output.
- Progress reporting by preprocessing, paired arms, cap escalation, and audit stages.
- A resume command that does not repeat already committed completed pairs.
- Separate logs for solver timeout, watchdog termination, crash, invalid output, and proof-verification failure.

Test Windows-safe checkpoint replacement and simulated interruption/restart before launching the production campaign.

---

## 11. Tests required before collection

Add or run tests for:

1. Frozen E11 TRAIN eligibility precedence and exclusion rules.
2. Alias and parent deduplication.
3. Preprocessing proof versus route-eligible classification.
4. Snapshot serialization, restoration, and state-hash equality.
5. PI and PE independent state isolation.
6. Paired common-cap semantics.
7. 10 -> 30 -> 120 second escalation logic.
8. Double-timeout handling and nullable preference.
9. One-proof/one-timeout identifiable preference.
10. Crash/watchdog versus solver-timeout classification.
11. Correct end-to-end charge with preprocessing counted once.
12. Audit denominators and undefined 0/0 agreement.
13. Bootstrap resampling at the original-instance level.
14. Resume and idempotent commit behavior.
15. Windows-safe concurrent-write protection.

Use synthetic fixtures for timeout/escalation and audit logic. Do not consume real benchmark instances merely to test bookkeeping.

---

## 12. Execution instructions and deliverables

Complete the implementation, run all tests, then run a bounded expanded diagnostic collection campaign using the eligible frozen TRAIN roster.

Use the 10/30/120-second paired escalation protocol. Do not launch an unbounded campaign. If the repository already defines a compute budget, respect it; otherwise choose a conservative bounded pilot/campaign, report the chosen budget, and expose it as a command-line option.

Continue collection until:
- The preferred training-readiness target is reached; or
- The eligible TRAIN roster is exhausted; or
- The configured campaign budget is reached.

Then rerun Router E11 and produce the training artifacts.

Deliver:

1. Root-cause report for the previous six-attempt/two-pair pilot.
2. Code changes and tests.
3. Versioned paired-runtime archive and manifest.
4. Versioned Router E11 report and all supporting CSVs/plots.
5. Clean original-level training and validation tables, with deterministic split manifest.
6. Feature dictionary and label/provenance schema.
7. A readiness report stating whether the preferred or fallback target was reached.
8. Exact command to resume collection if more data is needed.
9. Exact command to train the first XGBoost baseline (do not train models in this task unless explicitly requested).
10. A concise summary of remaining limitations, especially HGS parity and any unresolved censoring.

Do not modify frozen E11 split files, reserved test/cross-size cohorts, existing PI/PE Depth-1 datasets, or prior audit archives.

Do not ask the user to choose routine engineering defaults. Make conservative, configurable decisions, document them, and proceed. Ask only if a genuine correctness or authorization blocker cannot be resolved from the repository and papers.

**Success criterion:** We can start a first router-model experiment using clean, versioned, leakage-free training/validation data with enough informative PI-versus-PE comparisons to fit a preliminary model, and the E11 audit accurately quantifies what the data does and does not establish.
