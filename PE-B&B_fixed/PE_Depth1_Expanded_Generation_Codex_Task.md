# Codex Task: Expand PE-B&B Depth-1 Data Generation

## Objective

Implement a production-ready, CPU-optimized PE-B&B Depth-1 data-generation campaign that expands the current pilot into a broad, deduplicated dataset suitable for training and later evaluation.

Reuse the **latest optimized PE Depth-1 evaluator/generator already in this repository** and its shared infrastructure. Do not create a second independent implementation of the PE search or counterfactual evaluator.

Your job is to:

1. Inspect the current PE generator, the PE E11 audit, the current archives/manifests, and the existing optimized PI generation infrastructure that PE already reuses.
2. Fix any implementation, sampling, coverage, throughput, checkpointing, or provenance problems identified below.
3. Implement and test the expanded generation workflow.
4. Provide the exact command I can run, with a user-configurable wall-clock budget in hours.
5. **Do not run a real production generation campaign.** Use unit tests, synthetic fixtures, and `--dry-run` only. I will launch the actual campaign myself.

The main report to use as the current baseline is `REPORT(4).md`, the PE E11 audit.

---

## 1. What the current PE pilot established

The current audit reports:

- 72 unique complete PE states.
- Only 4 independent original instances.
- The 4 originals comprise 2 Crama and 2 Catanzaro instances, with 10- and 15-job examples.
- The pilot covers `r=4,5,6,7,8,9`, with 12 unique states per depth.
- There are no states at `r=10–13` or `r=14+`.
- 52.8% of states have all candidate continuation costs equal.
- 61.1% have multiple exact minimizers.
- Mean teacher gain over the published first-child choice is 9.0%; median gain is 0%.
- 27.8% of states have more than 10% gain.
- The audit reports zero integrity issues and `VERIFIED_TRAINING_ONLY` for the saved sample.
- The 72 states are from only four frozen E11 TRAIN originals; no production C-B&B post-preprocessing states are represented.
- The native collector uses the original input order as its initial incumbent. The saved PE reference order determines the published first-child choice.
- The previous generator prioritized lower remaining-job counts and did not provide adequate independent-parent, larger-depth coverage.

These results are exploratory only. Do not train a model as part of this task and do not treat the 72-state pilot as a representative dataset.

---

## 2. Freeze the PE label semantics

Do not change the teacher definition.

For a captured PE parent state `s`:

- The state contains the ordered prefix, remaining jobs, complete feasible incumbent sequence and objective, valid bound information, frozen PE reference order, and all solver-relevant search context.
- Every legal remaining job is a candidate first child.
- For candidate `j`, force the corresponding prefix-extension child to be explored first exactly once.
- Explore all remaining siblings in the frozen published PE order.
- Below this parent, use the frozen published PE policy and exact pruning rules.
- Each candidate evaluation runs the **complete remaining parent-subtree continuation**, not merely the forced child's subtree.
- `Q_PE(s,j)` is the number of PE search nodes visited by that complete continuation, **including the captured parent**, using the audited counting convention.
- Each candidate replay starts from the same immutable captured state and feasible incumbent. The incumbent may improve naturally during that replay.
- Use the published PE `L4` lower bound and both published dominance rules exactly as implemented by the validated PE solver.
- Do not change exactness, pruning, reference-order semantics, or node-counting convention to increase throughput.

The label for a state is the full candidate cost vector. Retain every exact minimizer; never arbitrarily select one winner when there are ties.

The published baseline candidate is the first legal remaining job in the saved frozen reference order.

### Completeness and censoring

A state vector is complete only if **every legal candidate continuation** finishes and passes validation.

- Complete vectors enter the training archive.
- Incomplete, timed-out, interrupted, or failed vectors go into a separate attempt/censor ledger.
- Never fill missing candidate costs with caps, estimates, or partial subtree counts.
- Never treat an incomplete vector as a complete training label.
- A candidate-level timeout makes the whole state vector incomplete.
- Preserve enough information to resume or retry incomplete vectors safely.
- Do not count retries, candidate runs, aliases, or duplicate state keys as independent states.

---

## 3. Source eligibility and split protection

The initial generation command must default to **frozen E11 TRAIN originals only**.

The frozen E11 split is authoritative:

- Include eligible originals marked `TRAIN`, even if the generic catalog independently marks them validation or test.
- Exclude frozen E11 `VALIDATION` and `TEST`.
- Exclude explicit holdouts, reserved parents, cross-size benchmark cohorts, and every alias of those excluded originals.
- Preserve the frozen split files and all existing archives unchanged.
- Deduplicate by original content and parent identity, not only display name or catalog row.
- Never use validation/test originals or their aliases in training generation.
- Record the exact reason and source for every included/excluded original.
- Recompute the eligible roster from the repository; do not hardcode the pilot's four parents or assume the catalog counts have stayed unchanged.

The PE audit reported a frozen split of 472 TRAIN, 102 VALIDATION, and 100 TEST originals. Re-read the actual split and manifest rather than hardcoding those counts.

### Separate validation and test modes

Implement explicit split selection so that future validation/test PE labels can be generated into separate output roots:

- `--split train` is the default and is the only mode used by the command you provide for this task.
- `--split validation` writes only to a validation-specific archive and manifest, for later model selection.
- `--split test` writes only to a test-specific archive and manifest, and must require an explicit confirmation flag such as `--confirm-final-test-collection`.

Never combine these archives into a single training table. The test split must remain sealed from training, feature selection, threshold selection, and model selection. Do not launch validation or test collection in this task.

---

## 4. Expand independent-parent coverage first

The primary weakness is not the number of rows; it is the number of independent original instances.

The scheduler must:

1. Enumerate all eligible frozen TRAIN originals before launching collection.
2. Deduplicate aliases and parents before enrollment.
3. Stratify across benchmark family and original job-count bands.
4. Rotate fairly across eligible originals so one parent cannot consume most of the campaign.
5. Enforce per-original/per-depth quotas.
6. Prefer new independent parents over collecting additional states from a parent that has already met its quota.
7. Report unique complete states and independent originals separately.
8. Preserve parent-level train/validation grouping; no state from one original may appear in more than one split.

Use these exact initial quotas:

| Remaining jobs `r` | Initial quota per original per depth | Purpose |
|---|---:|---|
| 4–9 | 3 complete unique states | Maintain comparable pilot/control coverage |
| 10–13 | 2 complete unique states | Bounded initial large-state coverage |

A quota is a maximum target, not permission to fabricate states. If a parent has fewer eligible distinct states at a depth, record the shortfall and move on.

After every eligible TRAIN parent has had one fair opportunity to satisfy the `r=10–13` initial quotas, continue balanced rounds across parents and depths until the wall-clock budget expires or no new eligible states can be found.

Do not let `r=4–9` consume the campaign simply because those states are cheaper. The scheduler must give `r=10–13` a deliberate, persistent priority while retaining `r=4–9` controls.

### Depth scheduling

Use the following deterministic weighted scheduler among currently eligible, under-quota depth buckets:

- `r=4,5,6,7,8,9`: weight 1 each.
- `r=10,11,12,13`: weight 2 each until their initial per-parent quotas have been attempted across all eligible parents.
- After that first balanced large-depth pass, use equal weight 1 for every still-under-quota depth from 4 through 13.

If a depth is unavailable for a selected parent, skip it and select the next eligible parent/depth. Do not repeatedly retry an exhausted parent/depth bucket.

### Optional `r=14+` extension

Implement `--include-r14-plus` as an opt-in flag, but leave it **disabled by default**. Do not collect `r=14+` in the default command. Only enable it in a later campaign after the `r=10–13` feasibility and coverage results have been reviewed.

---

## 5. Trajectory-source provenance

The existing pilot's native collector uses the original input order as its initial incumbent. It does not contain verified post-preprocessing C-B&B trajectories.

Keep these source types distinct:

### A. Standalone original-order PE trajectories

- This is the supported default source for the initial expanded campaign.
- Use the existing collector's exact original-input-order initialization and frozen PE reference-order semantics.
- Tag every record `trajectory_source=original_order`.
- Do not describe these as post-preprocessing C-B&B states.

### B. Post-preprocessing diagnostic C-B&B trajectories

- Implement or preserve a separate source mode only if the repository has a verified state-capture path from `CBB_without_HGS`.
- Tag every record `trajectory_source=cbb_without_hgs` and `pipeline_variant=CBB_without_HGS`.
- Store the full actual post-preprocessing incumbent, UB, valid LB, reference order, and solver state.
- Keep these records in a separate archive and output directory from `original_order`.
- Do not silently substitute original input order for a missing post-preprocessing state.
- If the state-capture path is not implemented or cannot be validated, report the blocker and leave this mode unavailable. Do not fabricate C-B&B provenance.

The default training command must use `trajectory_source=original_order`. A later C-B&B diagnostic campaign can be run separately. Never merge these distributions without an explicit compatibility study.

The current enriched HGS integration and full published C-B&B parity are not established. Do not claim that `CBB_without_HGS` is the complete published algorithm.

---

## 6. CPU optimization and evaluator reuse

Reuse the latest optimized PE Depth-1 evaluator and the optimized PI generation infrastructure where they are genuinely shared.

Do not implement a second PE search engine or duplicate the PI-specific insertion evaluator.

Requirements:

- Keep the expensive PE continuation hot path in optimized native C++.
- Compile the native evaluator in the repository's optimized release configuration (e.g. `-O3` or the platform-equivalent).
- Keep Python for orchestration, source enrollment, scheduling, manifests, and reporting.
- Reuse compact job/tool bitsets and precomputed tool-use information where the existing implementation supports them.
- Avoid repeated allocation and copying of immutable instance data.
- Clone only the mutable solver context required for an independent candidate replay.
- Do not share mutable incumbent, bound, dominance, or search state across candidate replays.
- Parallelize independent state vectors or independent candidate replays using bounded workers.
- Avoid oversubscribing CPU threads.
- Make `--workers` configurable; `0` means a documented automatic worker count based on available logical CPUs and a conservative reserve for the OS.
- Keep all candidate replays for a vector on the same immutable parent snapshot.
- Record native wall time and CPU time with sufficient resolution; do not report zero CPU time merely because measurements are shorter than a coarse timer resolution.
- Profile collection search, vector evaluation, native CPU time, serialization, queue wait, and commit time separately.

Do not optimize by weakening exact pruning, skipping candidates, approximating Q values, or changing the published PE order.

---

## 7. Vector caps and incomplete-vector handling

Make per-depth whole-vector caps configurable from the command line.

Use these defaults for the expanded campaign:

| `r` | Whole-vector cap |
|---|---:|
| 4–9 | 5 seconds |
| 10–13 | 60 seconds |
| 14+ (only when explicitly enabled) | 120 seconds |

The cap applies to the complete candidate vector for one state, not independently to each candidate. Preserve the exact elapsed time and the candidate at which the vector stopped.

If a vector reaches its cap:
- Mark the entire vector incomplete/censored.
- Save completed candidate attempts separately for diagnostics only.
- Do not put any part of that vector into the complete training archive.
- Continue with another eligible state after committing the censor record.
- Do not repeatedly retry the same censored state during the same campaign.
- Permit explicit resume/retry in a later campaign with a larger cap, preserving the original attempt history.

Allow CLI overrides for each cap. The final command must show the default caps explicitly so the run is reproducible.

---

## 8. Deduplication and record schema

Use the repository's canonical PE state key if it matches the audited semantics. Otherwise, implement and test a semantic key over at least:

- Normalized original instance content/fingerprint.
- Original ID and canonical parent ID.
- Ordered prefix.
- Remaining-job set.
- Full feasible incumbent sequence and objective.
- Frozen PE reference order.
- Rule/configuration version.
- Node-counting convention.
- Trajectory source and pipeline variant.

A repeated semantic state from another run or alias is a duplicate, not a new independent state. Collapse duplicate semantic payloads only when the candidate costs, candidate features, proof/witness data, and configuration agree. If they conflict, quarantine the conflicting records and report the conflict; do not choose one silently.

Each complete state record must contain:

- Schema version and unique state key.
- Original ID, parent ID, normalized content fingerprint, benchmark family, original job count `n`, tools `m`, capacity `c`.
- Frozen split and eligibility provenance.
- Trajectory source and pipeline variant.
- Ordered prefix, remaining jobs, and `r`.
- Full incumbent sequence, incumbent objective, valid bounds, and reference order.
- Complete candidate list in the correct published reference order.
- Per-candidate feature vector.
- Per-candidate complete continuation node count `Q_PE`.
- Exact set of minimum-cost candidates, minimum cost, second-best cost (nullable if undefined), and published baseline candidate/cost.
- Teacher gain and baseline agreement fields, with the audit's exact conventions.
- Native vector wall time, native CPU time, and evaluation configuration.
- Solver commit/build identifier and random seed if relevant.
- Snapshot/content hashes and validation status.

Preserve the existing audited pre-child feature schema, including available fields such as:

- `missing_tools`
- `reference_rank`
- `last_magazine_overlap`
- `tool_count`
- `remaining_shared_uses`
- `prefix_union_overlap`
- `last_job_overlap`

Also preserve state-only features already emitted by the current evaluator, including available fields such as `n`, `m`, `c`, incumbent objective, `parent_l4`, prefix length, prefix objective, `r`, and `root_l4`.

Do not remove or silently redefine existing feature columns. Add new features only if they are deterministic, available before the forced child decision, and documented in a versioned feature dictionary.

---

## 9. Checkpointing, restart, and Windows safety

Reuse the existing optimized generator's durable archive/commit design.

Required behavior:

- Append-only JSONL (or the repository's established equivalent) for complete state records.
- Separate append-only attempt/censor ledger.
- Durable commit ledger with byte offsets or equivalent committed-record boundaries.
- Atomic manifest and checkpoint updates.
- Flush and `fsync` data before advancing the committed offset.
- Unique temporary filenames per writer/process.
- A single serialized commit writer or explicit lock; no concurrent writers replacing the same manifest.
- Windows-safe atomic replacement; test actual replacement semantics on Windows.
- A campaign lock preventing two processes from writing to the same output directory.
- Idempotent commits and duplicate-state protection.
- On restart, read only fully committed records and ignore/truncate uncommitted tails safely.
- Resume queue state, parent/depth quotas, source cursor, and RNG state.
- Do not mutate the existing pilot archives or the frozen E11 split.
- Reserve the final 2 minutes of the requested wall budget for checkpoint flush, manifest finalization, and graceful shutdown. For shorter runs, reserve the smaller of 2 minutes or 10% of the budget.

The user must be able to stop the process normally and resume later without losing completed vectors or duplicating states.

---

## 10. User-configurable wall-clock budget

The new runner must expose:

`--max-wall-hours FLOAT`

This is the **total wall-clock campaign budget**, including setup, parent enrollment, trajectory collection, vector evaluation, commits, and shutdown. It must use a monotonic deadline; do not rely on wall-clock timestamps for elapsed-time enforcement.

Examples that must work:

- `--max-wall-hours 1`
- `--max-wall-hours 3.5`
- `--max-wall-hours 15`
- `--max-wall-hours 24`

Reject zero, negative, NaN, or infinite values with a clear error.

Stop scheduling new work when the deadline reserve begins. Finish or safely cancel the current vector, commit all completed records, write a final manifest/report, and exit cleanly.

If the eligible roster is exhausted before the deadline, exit with a clear `SOURCE_EXHAUSTED` status. If all quotas are satisfied, exit with `QUOTAS_MET`. If the time budget expires, exit with `TIME_BUDGET_REACHED`.

The command must also expose:
- `--workers`
- `--split`
- `--trajectory-source`
- `--output-dir`
- `--vector-cap-r4-9`
- `--vector-cap-r10-13`
- optional `--include-r14-plus`

The final command must be one line, copy-pasteable from the repository root. Do not provide a guessed command: implement the parser and run `--help`/dry-run tests so every flag exists.

---

## 11. Output layout and reports

Write a new versioned output directory, for example:

`results/pe_depth1_dataset_v1/online/expanded_train_v1/`

Do not overwrite:
- The existing PE pilot archives.
- The current PE E11 audit outputs.
- Frozen E11 split files.
- Existing PI Depth-1 datasets.

Produce:

1. `complete_states.jsonl` (or the repository's established complete archive format).
2. `attempts_censored.jsonl`.
3. `commit_ledger.json`.
4. `manifest.json`.
5. `RUN_REVIEW.md`.
6. `source_census.csv`.
7. `parent_depth_coverage.csv`.
8. `feature_dictionary.md`.
9. A concise run summary with counts by family, original job count, remaining-job depth, trajectory source, and completion/censor status.

`RUN_REVIEW.md` must report:
- Eligible originals enrolled and excluded, with reasons.
- Unique independent originals with complete states.
- Complete unique states by `r`, family, and original size.
- Per-original/per-depth quota completion.
- Number of candidate continuation evaluations.
- Complete versus censored vectors.
- Duplicate and conflicting-state counts.
- Teacher gain distribution and published-order agreement.
- Exact-tie and near-best candidate rates.
- Median/p90/p95 vector wall and CPU times by `r`.
- Collection-search time, evaluation time, queue wait, serialization, commit, and total charged wall time.
- Source/pipeline provenance and explicit statement that original-order states are not post-preprocessing C-B&B states.
- Any missing depth/family/size coverage.
- Whether the resulting dataset is ready for initial student training or needs more collection.

The audit must continue to distinguish 72 states from 4 independent originals. Never use the raw state count as a substitute for independent-parent coverage.

---

## 12. Tests required before returning the command

Implement and run tests for:

1. PE forced-first candidate order and exact-once override.
2. Complete parent-subtree node counting, including the parent.
3. Frozen reference order for all remaining siblings.
4. Exact L4 and both dominance rules retained.
5. Each candidate replay starts from an identical immutable state hash.
6. Dynamic incumbent updates are isolated between candidate replays.
7. Full vector completeness and censor behavior.
8. Exact tie retention and second-best handling.
9. Semantic state-key deduplication and conflict quarantine.
10. Frozen E11 TRAIN precedence and all exclusion/alias rules.
11. Balanced parent/depth scheduler and quota accounting.
12. `r=4–9` controls and prioritized `r=10–13` sampling.
13. `r=14+` disabled by default.
14. Wall-hour parser, monotonic deadline, and shutdown reserve.
15. Resume without duplicate commits or repeated completed vectors.
16. Windows-safe atomic writes and campaign locking.
17. Feature schema compatibility with the current PE E11 audit.
18. Dry-run output and one-line command validity.

Use mocks, synthetic fixtures, and dry-run mode. Do not launch a real multi-hour data-generation campaign.

---

## 13. Deliverables and final response to the user

When implementation and tests are complete, provide:

1. A concise explanation of what was reused and what was changed.
2. The root causes of any pilot limitations that required code changes.
3. Test results.
4. The exact output directory and archive schema.
5. The exact **one-line command** to launch generation from the repository root.
6. Explain that I can change only the `--max-wall-hours` value to choose the duration.
7. A second one-line resume command if the campaign is interrupted.
8. The exact command to rerun PE E11 after collection.
9. Any remaining blockers or unsupported trajectory sources.

Use this as the expected command shape (replace only paths/flag spellings if the implemented CLI requires it, and make the final command match the actual parser):

```bash
python scripts/run_pe_depth1_expanded.py --split train --trajectory-source original_order --max-wall-hours 15 --workers 0 --vector-cap-r4-9 5 --vector-cap-r10-13 60 --output-dir results/pe_depth1_dataset_v1/online/expanded_train_v1
```

Do not run this command. It is for the user to run.

Do not ask the user to decide routine engineering details. Follow this specification, inspect the repository, make conservative implementation choices where necessary, document them, and proceed. Ask only if a genuine correctness or authorization blocker cannot be resolved from the repository.

**Success criterion:** The user can launch a resumable, CPU-optimized PE Depth-1 training-data campaign for any chosen number of hours; the campaign preferentially expands independent TRAIN originals and larger `r=10–13` states, retains `r=4–9` controls, preserves exact PE teacher semantics, and produces a versioned, audited, leakage-free dataset without mixing standalone and post-preprocessing C-B&B trajectories.
