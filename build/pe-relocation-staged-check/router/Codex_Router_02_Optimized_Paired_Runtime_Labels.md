# CODEX ROUTER TASK 2/3 — CPU-optimized paired PI/PE runtime-label generator

**Prerequisite:** Router Task 1 must have a **verified faithful** C-B&B preprocessing/snapshot pipeline with reliable exact PI/PE forced-route continuation. If full fidelity (including PI-B&B-H / enriched HGS) is missing, **STOP the published-C-B&B dataset mode** and document the blocker. A clearly flagged nonfaithful diagnostic smoke may be used only to test infrastructure, not to train a claimed published-C-B&B router.  
**Mode:** IMPLEMENT + TEST + SMALL BOUNDED PILOT. **Do not launch a multi-hour generation campaign and do not train any model.**  
**Purpose:** Produce honest, reproducible, **one-record-per-original-instance** router labels from counterfactual exact solver runtimes after the *same* published C-B&B preprocessing state.

## Read and reuse the repo (mandatory)

- Inspect Task 1's faithful preprocessing/route/snapshot API and PE/PI native solvers; identify precisely how preprocessed incumbent witness and valid bounds enter each solver.
- Reuse the latest **optimized CPU PI Depth-1 generator** infrastructure where appropriate: native kernels, subprocess worker scheduling, checkpointing, logging, durable archives, committed offsets, retry/resume, memory limits, and Windows file-write fixes. **Do not reuse PI Depth-1 labels as router labels**; routing is at the original-instance level.
- Inspect E11's frozen original-instance assignments, approved `train_extension`, cross-size held-outs, explicit reserved parent IDs, instance catalog and content-fingerprint resolver. Never treat historical exploratory benchmark overlap with *frozen TRAIN* as a reason to silently remove it.
- Study the real source format of tool-switching instances, native CLI conventions and existing benchmark harnesses. Avoid unnecessary Python-in-the-inner-loop solver calls; keep exact searches native/compiled.

## 1. Define the *correct* paired router target

For every original **TRAIN / approved train_extension** SSP instance `I`:

1. Run **published C-B&B preprocessing exactly once** with fixed stage limits/configuration/seed. Record `t_pre`, proven status, stage outcomes, incumbent permutation witness, validated `UB`, valid `LB`, trivial `m-c`, gap `g=UB-(m-c)`, and published route `a_pub in {PI,PE}`.
2. If preprocessing proved optimality: log `PREPROCESS_PROVEN`, total preprocess time, proof stage and objective. **Do not generate a router training label** and don't waste paired exact runs. This record remains important for full end-to-end accounting/selection bias.
3. Otherwise **freeze the post-preprocessing snapshot** and independently run full exact `PI` and `PE` from the same snapshot. Use the **same wall cap C per final solver** and controlled single-thread execution per solve. Each trial must begin with the exact same incumbent witness, valid bound, instance, solver parameters and no shared mutable state. Optionally include already-frozen `ML-PI` and `ML-PE` later under a distinct dataset/schema version; **initial project targets only published PI versus PE**.
4. Save per-solver `PROVEN/TIME_LIMIT/ERROR`, measured solver wall time, charged time (see below), nodes, final proved objective when proven, feasible incumbent at timeout, valid lower bound, memory, error metadata, and input/solver hash. Include subprocess launch/model overhead if applicable in the full reported wall time.
5. A paired label is *observed*, not guessed. Define `T_PI`, `T_PE` as **observed times to proof only when PROVEN**. If timed out at C, the true proof time is **right censored**, known only to exceed the allowed work/time; do **not** assign `T=C` as an exact runtime target.

### Router decision and loss labels

For each pair record:

- `winner_proof`: `PI`, `PE`, `TIE`, or `UNKNOWN` under well-documented statuses. If one proves before C and the other times out at C, that is a valid **cap-aware preference** for the proving policy; it does **not** identify the other's exact total proof time. If both time out, winner is `UNKNOWN` regardless of who found the better incumbent. If either errors, mark `UNUSABLE_PAIR` (unless both precise complete results can be safely recovered and validated).
- `charged_cost_a = min(actual_proof_time, C)` for successful proofs or `C` for valid timeouts, with **`charged_cost` explicitly not equal to uncensored proof time**; add preprocessing cost to both arms for comparable **end-to-end charged cost**. Keep external scheduling overhead separate from actual solver end-to-end cost, but measure it.
- `baseline_choice = PE if g<=4 else PI`, `baseline_charged_cost`, `oracle_cap_charged_cost = min(charged_PI,charged_PE)` and `cap_regret = baseline_charged_cost - oracle_cap_charged_cost`. This *capped oracle* measures a fixed-cap policy objective, **NOT** total true optimal-runtime potential when censored. Report ties under the exact charge metric and additional proof-status comparisons.
- Use `t_pre + t_solver` as the end-to-end cost per hypothetical route; do not charge preprocessing twice for collection throughput. Distinguish actual collection time `t_pre + t_PI + t_PE` from a single C-B&B solve.
- Include `censored_PI`, `censored_PE`, solver limits, timeout reason, engine watchdog/native timing, and whether native reports valid partial search telemetry.

**Do not** use completed-search results as pre-route features or assign the smaller partial node count on two timeouts as the 'winning' router action.

## 2. Features and schema (all available before routing)

Build a documented, deterministic feature schema with names, units, normalization conventions and inference availability. Target a *small, cheap tabular set*, not hundreds of expensive statistics:

- `n_jobs`, `m_tools`, `magazine_capacity`, tools/job distribution (min/mean/max/std, etc.), tools/job ratio, demand frequency percentiles and variation.
- Pairwise job tool overlap/Jaccard and union distributions; cheap characteristics of zero-switch-compatible subsets, if actually computable before the final solver.
- `UB`, safe `LB`, `m-c`, `UB-LB` and published router gap `UB-(m-c)`; preserve **both** gap concepts with correct meanings.
- Incumbent prefix/adjacent job overlap, zero-switch run lengths, incumbent tool switch objective and pattern information obtained entirely from the saved incumbent permutation.
- Actual preprocessing stage elapsed/CPU time, improvement amounts, proof statuses, HGS invoked flag, and other observable pre-route outcomes; note any timing noise from 1ms stages.
- Benchmark family/size and parser metadata for stratified reporting; avoid relying on IDs as model predictive features. Mark the provenance and cost of each feature.

Write `feature_schema.json`, versioned `router_example_schema.json`, and a function to compute features from an immutable snapshot. Unit-test no leakage from the eventual PI/PE outcomes.

## 3. Sampling and split policy (absolute requirement)

- **Training-only generation.** Use frozen E11 TRAIN originals and approved durable `train_extension` IDs (including newly assigned, eligible 15+ job instances) as allowed. Existing 472/102/100 E11 original split remains unchanged.
- Strictly exclude every E11 VALIDATION/TEST original, cross-size benchmark original, and explicitly reserved evaluation original, resolving **canonical IDs, aliases and normalized input content fingerprints**. Quarantine uncertain identity; do not silently assume it is safe.
- Unassigned originals may be added only after a durable TRAIN-extension assignment, with the same exclusions; never move an existing validation/test original to train. Audit parent identity before work begins.
- Prefer **balanced coverage across benchmark family, original problem size, and published gap buckets** (`g<=2`, `3-4`, `5-6`, `7-10`, `>10`, plus cases with undefined gaps), where eligible; include both router sides. But do not oversample using the actual (future) preferred solver as a filter. Log selection probability/priority and all skips to quantify bias.
- Avoid wasting the campaign on easy preprocessing-proven small instances; still record their counts by size/family and preserve a representative sample so the real router-eligible fraction is known. Provide a **catalog eligibility / expected route-coverage dry run** with no native search.
- Dataset identity is **one original SSP input fingerprint per preprocessing configuration/version/seed and solver-pair specification**, with explicit policy for replicates/timing variance. Never merge unrelated preprocessing configurations into one label without versioning.
- Keep PE branch-state dataset, PI branch-state dataset and router paired runtime dataset completely separate. Never write to historical PI or PE data files.

## 4. CPU optimization, safe concurrency and budgets

- Reuse existing native compiled executables and direct snapshot transfer; preprocess once rather than twice; avoid recompiling per job; buffer outputs without losing crash consistency.
- Use configurable bounded worker pool. **Default to sequential exact solves / one CPU thread** during pilot; if parallelizing independent original instances later, ensure workers do not oversubscribe physical cores, saturate memory or bias runtime targets via CPU contention. Ideally a quiet machine or calibrated/serialized timing path for publishable runtime labels.
- Pair solvers in **rotated or randomized (seeded) run order** per original to reduce warmup/order bias; track order. Maintain equality of settings. Optionally support per-solver repeat runs to measure variance, with separate replicate IDs.
- Expose `dry-run`, `pilot/smoke`, `run`, `resume`, `report`; command-line options for `--output-dir`, registry/split, original sizes/families/gaps, `--workers`, `--seed`, `--solver-cap-seconds`, `--global-budget-seconds`, `--max-pairs`, native binary/config hash. Use actual existing CLI patterns where reasonable.
- Add a **cumulative global campaign budget** across resumption, including teardown/reporting; track elapsed spent across starts in a ledger and do not reset the budget on resume. Stop issuing work early enough to preserve shutdown/reporting reserve. Be explicit whether `--global-budget` includes preprocessing attempts and failed candidate runs.
- Save immutable output journal with `preprocess_records.jsonl`, `paired_results.jsonl` (complete paired records), `censored_or_failed.jsonl` / attempt statuses, `candidate_originals.csv`, `feature_schema.json`, training provenance manifest, `budget.json`, `summary.json`, and `RUN_REVIEW.md`.
- **Windows crash safety**: one writer per ledger, uniquely named temporary checkpoint files, serialized updates, bounded retry on confirmed transient `PermissionError`/file-sharing errors, flush/fsync where supported, atomic replace, append-only committed byte offsets, idempotent recovery after kill. Test the real failure mode seen in `label_commit.tmp -> label_commit.json` PI generator. Do not lose prior complete pairs or replay committed work unnecessarily.
- Provide a report of attempted vs completed pairs, preprocessing-proven, solver proof/timeout combinations, average label wall cost, totals by family/job size/gap, and measured throughput (complete pairs per hour and solver-proven pairs per hour), including censored work.

## 5. Validation and tests

1. Forced PI/PE always receive identical snapshot hash, incumbent witness, UB and bound semantics, and return the same optimum on fully proven fixtures. Results invariant to PI-first vs PE-first ordering up to timing noise.
2. Valid proof vs timeout logic and preference/charged cost: PI proved/PE timed out, reversed case, both proved with ties, both timed out `UNKNOWN`, one subprocess crash `UNUSABLE_PAIR`.
3. A `PREPROCESS_PROVEN` input never produces a paired route example; log its short-circuit for full C-B&B accounting.
4. Feature schema has no post-routing information; all feature computations reproduce exactly on serialized snapshot reload.
5. Training registry: frozen train, train_extension, excluded val/test, reserved/cross-size, aliases/fingerprints, duplicate original and unknown provenance, without mutating E11.
6. Atomic Windows ledger recovery at checkpoints: crash before/after JSONL append and before/after ledger commit, transient permission denial, two-worker contention, stale temp file, partial last JSONL line, retries exhausted.
7. Budget cap, process-tree kill/cleanup, native vs external timeouts, no orphan workers, correct resumed budget and reserved shutdown time.
8. Small native pilot **on a few non-reserved TRAIN instances** with several problem sizes, explicit cap and no more than a few minute total; log true sample counts. If all are preprocessing-proven or both solvers time out, state that clearly rather than presenting fabricated training signal.
9. Existing PI/PE tests and Task 1 C-B&B proof/fidelity tests still pass.

## 6. Deliverables and Codex final response

- Implementation, CLI, unit/integration tests, schema/feature docs, candidate/selection provenance and robust output paths under e.g. `results/cbb_router_dataset_v1/online/pilot_v1/` (adapt names to repo conventions).
- `IMPLEMENTATION_REPORT.md`: exact commands run, native/version hashes, measured pilot throughput and label counts, validation/proof results, censored cases, state of the published-fidelity gate, timing noise/overhead, and blockers to a scaled campaign.
- Do **not** train a model, run a production data campaign, or edit original PI/PE archives/splits.
- Finish with **one real copy-pasteable PowerShell command** to run a **short bounded pilot** from repository root; only use actual implemented flags. State that production allocation will be decided after the router oracle audit, not assumed in advance.
