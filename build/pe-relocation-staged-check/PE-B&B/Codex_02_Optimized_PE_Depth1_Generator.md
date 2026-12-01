# CODEX TASK 2/3 — CPU-optimized PE-B&B Depth-1 teacher and resumable label generator

**Prerequisite:** Task 1 delivered a tested, exact published PE-B&B solver. If not, stop and report blockers.  
**Mode:** IMPLEMENT + VERIFY + BENCHMARK SHORT SMOKES. Do **not** start a multi-hour production dataset campaign.  
**Purpose:** Produce complete, trustworthy **counterfactual child-order cost vectors** suitable for training XGBoost, an MLP, and future rankers; use CPU efficiently, like the existing optimized PI Depth-1 generator.

## Read the existing implementation first

Inspect the actual code, not assumed paths:

- Task 1's native PE solver, KTNS/L4/dominance implementation, PE snapshot/continuation API and tests.
- Existing PI optimized Depth-1 native kernels and online generator: likely `src/paper_ssp/online_depth1.hpp`, `src/paper_ssp/depth1.hpp`, `scripts/run_pi_depth1_targeted_11_13.py`, `scripts/run_pi_depth1_balanced_15h_v1.py`, and related tests. Identify the **latest optimized** generator, NOT the older slow 12-hour implementation.
- Existing native/CLI protocol, state-key scheme, inference-safe 31-feature PI schema, dataset and committed-byte-offset readers, independent train split, benchmark exclusion and reserved-parent manifests.
- Current Windows checkpoint issue: saving `label_commit.tmp` -> `label_commit.json` via `os.replace` previously raised `PermissionError: [WinError 5]`. Check whether the repo already contains a verified fix; if not, implement and test safe shared ledger writes as part of this generator without damaging the PI pipeline.
- E11 PI audit/report (e.g. `results/pi_depth1_dataset_v1/e11_audit/REPORT.md`) for expected full-vector quality, provenance, deduplication and splits. PE must have its **own** schema and canonical state namespace.

## 1. Define the *correct* Depth-1 PE target

Published PE uses DFS with a fixed child reference ordering. A PE decision at a non-pruned parent state `s` is **which remaining job's child to explore first**. All other required children must still be considered.

For each eligible remaining job `j` at `s`:

```
order_j = [j] + [k for k in published_pe_reference_order(s) if k != j]
Q_PE(s,j) = count of native PE nodes in the FULL CONTINUATION OF PARENT s,
            with order_j applied ONCE at s, and the published PE
            child reference order used at all deeper nodes.
```

This includes *every child subtree of that parent*, including siblings after the forced-first child, until the parent subtree is fully proved/fathomed. It **does not** mean counting only the forced child's subtree. It also **does not** mean restarting the whole C-B&B pipeline or searching all ancestor siblings outside the captured parent. Record this distinction in the dataset.

- Every candidate starts from an **identical** saved pre-branch state: exact prefix, remaining jobs, original tool matrix/capacity, current feasible incumbent value **and full sequence witness**, reference ordering, pruning context, and node-count semantics.
- Let incumbent updates occur **naturally inside each rollout**; prune using the evolving UB as in published PE. Never fix UB artificially after the first child.
- Override exactly **one** parent decision. At descendants, use the published PE baseline. The published baseline candidate is the first job in its reference order, with documented tie convention.
- A vector is **COMPLETE** only if **every candidate** continuation reaches a valid full subtree proof within its cap. Each `Q_PE` is a finite, nonnegative **integer** in the declared counting convention. Canceled/timeout vectors are *CENSORED*, never training labels with fabricated costs.
- Accept ties exactly; `j_teacher` must be an exact minimizer, preferring the published baseline choice when it is among minimizers, then deterministic smallest-ID fallback. Save the **full candidate vector** rather than only `j_teacher`.
- Confirm using tests that forcing the published baseline job yields exactly the same visited node count, final parent-subtree incumbent and search trace as an unmodified published PE continuation from the same snapshot.

## 2. Snapshot real online states; preserve solver correctness

- Collect **real** states reached along the published PE DFS trajectory (not oracle-led and not student-led), with evolving incumbent. At the instant a state is ready to branch, snapshot it **before exploring any child**; skip pruned/terminal/single-choice states as appropriate.
- The parent trajectory and candidate counterfactuals must be **logically separate**. Sampling/labeling must not change the live PE trajectory's UB, stack, reference order or node visitation.
- A snapshot includes: benchmark original ID and canonical content fingerprint, family, original `n,m,c`, prefix job IDs in order, remaining IDs and baseline order, frozen incumbent objective+witness, fixed reference permutation, PE rule/configuration IDs, full native counting convention, source policy, trajectory/run/parent IDs, random seed/config, feature version, and any truly necessary global PE state. Avoid pointers to mutable scratch buffers.
- Evaluate a complete snapshot with the *same* PE algorithm (same KTNS, L4, dominance rules and deterministic reference-order policy) as deployed PE. No shortcut may alter the label's meaning.
- **Important:** For PE, do not copy PI's feature vector unchanged: some PI-specific `PI_score/rank/margin` features are not the published PE heuristic. Design a versioned **PE inference-safe state–candidate feature schema**. Possible candidates: `n,m,c`; normalized remaining/prefix lengths; candidate tool cardinality; tool overlap/union with last prefix job and current prefix tool union; candidate overlap with the **current KTNS last magazine**; missing-tool count; incremental prefix objective/bound information available at the decision; reference-order rank; candidate tool use among remaining jobs; current UB and root/parent bound/gap if cheaply and legitimately available. Benchmark feature cost. Never include teacher nodes, other candidates' rollout costs, outcomes of hypothetical searches, future incumbent, hidden optimum, or test-split information.
- Keep feature ordering, types, normalization and native/Python parity explicit; export `feature_schema.json` with names, version and definitions. The same features must be calculable on the live PE policy path without a teacher.
- Do not confuse `r` (**number of remaining jobs**) with original problem size `n`.

## 3. CPU optimization requirements — prioritize complete labels per wall hour

**Native hot path:** Perform each candidate rollout in optimized compiled C++ using the same native PE engine. Python is allowed as **orchestrator**, not for per-node/per-candidate search. One native process may evaluate many candidates/state vectors using reused immutable tool masks and workspace where safe.

1. Reuse the **latest optimized PI collector/scheduler framework** where it is solver-agnostic: pending queues, worker control, timeout handling, CPU scheduling, process monitoring, calibration, append-only archives, manifest/provenance and resume. Do not clone a slower generation implementation.
2. CPU efficiency: precompute bitset tool requirements, job intersections/unions and other immutable instance data; reuse/preallocate native arrays and scratch buffers; limit allocations and serialization in DFS; use small fast structures and deterministic traversal; minimize cross-process startup per state.
3. Crucially, **do not reuse UB-sensitive prunes or mutated solver state** from one candidate rollout in another. Restoration must be exact. Any caching of KTNS/magazine prefixes, bound inputs or symmetry decisions must be proven equivalent under different continuations and reference-order conventions.
4. Measure both `native_search_cpu_s` / wall time and overhead: feature extraction, snapshotting, queueing, Python orchestration, serialization, timeout cancellations, and checkpoint commits. Optimize **distinct complete state vectors per charged wall hour**, including censored vector time, not successful-candidate microbenchmarks alone.
5. Offer bounded worker parallelism (configurable), with a safe default based on available CPUs/memory, avoiding oversubscription. Each worker uses private solver workspaces; no global mutable native state shared across independent rollouts. Do not run alongside the 15h PI generation campaign or other solver benchmarks without an explicit non-overlap check.
6. Fast-start profiling: compare naive vs optimized PE Depth-1 on the **same small complete vectors**, ensuring identical candidate costs, tie sets and proof statuses. Report speedup and scalability. Never trade correctness for speed.
7. Set **per-full-vector** (not per-candidate) caps by remaining-job count. First calibrate using a small bounded pilot (prefer complete lower-`r` parents); record p50/p75/p90/p95 evaluation times, censor rates and **complete vectors/hour** per `r` and original size. Use those observations for adaptive caps and scheduling, with a maximum global campaign budget set by the user later. Do not promise 11–13 PE probes are cheap just because PI probes were.
8. Include robust termination/cancellation for Windows: process-tree shutdown, no orphan worker CPUs, safe output flush, and distinguish native timeout from controller timeout and hard termination.

## 4. Durable data, resumability, and leakage prevention

- Keep PE products under `PE-B&B/results/pe_depth1_dataset_v1/` and preserve the frozen PI E11 archives and splits.
- Default to **training originals only** using the existing frozen E11 original-instance partition and approved `train_extension` parent manifest. Retain exact original benchmark content fingerprints and canonical IDs/aliases. Exclude E11 validation/test, cross-size final evaluation, explicitly reserved future test parents, and their aliases/fingerprints. Existing older exploratory cohorts are not automatically banned when an original is legitimately in frozen train; preserve the previously agreed policy.
- Allow newly unassigned originals (including eligible 15-job and larger) **only with an explicit, durable train-extension assignment before data collection** and the same holdout/fingerprint exclusion checks. Never silently enroll a reserved original. If current repo policy provides stricter exclusions, keep it and report.
- Compute a PE-specific canonical state identity including instance content fingerprint, ordered prefix, remaining/baseline order, incumbent objective+witness, reference order, exact solver/policy version, rule toggles, objective/count convention, and any other state component needed for deterministic replay. Same exact state from multiple trajectories should deduplicate; different incumbent witnesses or reference orders must not collapse.
- Write append-only `completed_labels.jsonl` and `censored_labels.jsonl`; committed byte offsets/transactional ledgers; parent/trajectory manifests; attempted/canceled vectors; `feature_schema.json`; and reproducible `summary.json`, `RUN_REVIEW.md`. Make summaries derive from **committed** data, not attempted writes.
- For transient Windows `os.replace(... .tmp, ... .json)` failures: ensure one writer per ledger and uniquely named temp files, correct file-handle closing, bounded retry only for transient sharing/access errors, and correct crash-safe atomic replacement. Validate resume when crash occurs before vs after an archive append and before vs after ledger commit. Never reset total campaign budget or overcount committed labels on resume.
- Ensure a complete vector has exactly one entry per legally remaining candidate with matching IDs and features, matching positive `r`, a verified baseline job and nonnegative integer costs. No partially complete vector is allowed in the training union.
- Save **all** raw provenance needed for Task 3 to analyze per-size/budget selection bias and source trajectories.

## 5. CLI and implementation deliverables

Build a usable PE Depth-1 **evaluator and collection pipeline** rather than only a library function:

- Native CLI/JSON protocol for `evaluate_one_saved_PE_state`, `collect_baseline_PE_snapshots` and/or equivalent actual implemented commands.
- Thin Python CLI with `dry-run`, `pilot`/bounded `smoke`, `run`, `resume`, `report` behavior as appropriate for the existing repo. Options must expose `--output-dir`, `--split-file`, `--workers`, candidate/vector wall caps, a **global wall cap**, `--seed`, original-size/remaining-size eligibility, and a stop-after-N-vectors test option. Pick actual names according to current conventions.
- Default to **no big run**. `dry-run` must do no native search and preferably no output mutation. Bounded `smoke` must have explicit tiny time/vector limits. Make production command *available but not executed*.
- Main outputs under `PE-B&B/results/pe_depth1_dataset_v1/online/optimized_v1/`, source in `PE-B&B/src/` and `PE-B&B/scripts/`, and unit tests in `PE-B&B/tests/`.
- `PE-B&B/results/pe_depth1_dataset_v1/online/optimized_v1/IMPLEMENTATION_REPORT.md` with configuration, actual commands, small complete-vector parity samples, per-`r` calibration (if collected), attempted vs completed/censored, native-vs-Python overhead, optimizer changes + before/after, measured throughput, data schema, source/split provenance and outstanding limitations.

## 6. Tests — required before any production campaign

1. **Depth-1 semantics:** baseline `Q_PE(s,j_baseline)` equals ordinary parent continuation; force-first overrides only once; other siblings remain; descendants always use published order; candidate permutation does not affect proof objective.
2. **Full-vector correctness:** every legal candidate present exactly once; exact ties and published baseline tie preference; no complete vector promoted from any interrupted rollout; 1-candidate/pruned parent handled explicitly.
3. **State isolation:** changing candidate order cannot leak incumbent or KTNS/dominance/search scratch state across trials or into published PE collector trajectory.
4. **Correctness:** multiple forced child orders lead to identical proven parent-subtree optimum on oracle-sized cases; incumbent witness is feasible and cost-checked.
5. **Features:** native vs Python feature parity on fixed state snapshots, inference-only provenance, deterministic schema/hash/version.
6. **Leakage:** E11 original-instance groups and aliases/fingerprints; training extension enrollment; validation/test/cross-size/reserved exclusions; unchanged frozen files.
7. **Durability:** corrupted/partial last JSONL line, duplicate/committed offsets, process kill, Windows transient `PermissionError`, shared temp conflicts, concurrent workers, and restart/recovery.
8. **Budget:** parent/vector caps, global cumulative monotonic wall budget, worker shutdown/report overhead, canceled vector handling and multiple workers with no oversubscription.
9. **Regression:** published PI untouched; Task 1 native PE tests still pass.
10. **Short pilot:** a few controlled, small native PE states must complete and produce inspectable `Q_PE` vectors. **Do not extrapolate pilot throughput to untested large states.**

## Codex final response

1. List changed files, full test results, short pilot results, exact objective/node parity, measured throughput and feature schema. State candidly what remains untested.
2. Confirm **no lengthy label-generation run was started** and no PI archives/splits changed.
3. Finish with exactly **one copy-pasteable PowerShell command** that would start a user-configurable **bounded pilot** from repo root (not a 15-hour campaign). Use the **actual implemented** entrypoint and flags. We will decide the production PE generation time budget only after seeing the audit/pilot throughput.
