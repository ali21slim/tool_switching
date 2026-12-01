# CODEX ROUTER TASK 1/3 — Reproduce and verify the published C-B&B pipeline and routing baseline

**Mode:** IMPLEMENT + TEST + SHORT VALIDATION + REPORT. **Do not launch a long data-generation or benchmarking campaign.**  
**Dependency:** Finish this before Task 2 (paired solver-label generator) and Task 3 (router oracle audit).  
**Repository:** The user's existing tool-switching / SSP repository. Inspect the actual code and current state first. Existing PI and newly implemented PE components may or may not be publication-faithful; verify rather than assume.

## Primary reference

Locatelli, Côté & Coelho (2026), *An Exact Combinatorial Branch-and-Bound Algorithm for the Job Sequencing and Tool Switching Problem*, https://arxiv.org/html/2609.03219 . Read **Sections 4–7**, **Algorithm 2**, the parameter calibration in **Section 8**, and the **C-B&B component analysis**. Treat the actual paper as authoritative over summaries. The publication describes:

1. Initialize `LB = L3(empty)` and `UB = infinity`, with a valid incumbent witness when available.
2. Short preliminary exact **PE-B&B** run, time cap `t_max`; update feasible incumbent, proved bounds and status. Return if `LB == UB`/optimality proved.
3. Short **PI-B&B-H** run with the same `t_max`; update feasible incumbent. Its almost-exact fathoming rule can be non-exact, so *only promote its returned lower bound when the non-exact rule was not used*. Return if optimality is correctly established.
4. **If PI-B&B-H timed out, run enriched HGS** (IGA-based evaluation, inject PI-B&B-H incumbent into initial population), update the incumbent. Return if optimality is correctly established.
5. Otherwise route to final exact **PE-B&B** if `UB - (m - c) <= Delta`, else exact **PI-B&B**; final solver runs to a proof or configured timeout. Paper calibrates `Delta = 4`, `t_max = 0.001 s` under its hardware/implementation; preserve exact meaning and record platform-resolution limitations.

**DO NOT** substitute a standard PI-B&B for PI-B&B-H, a generic genetic algorithm for enriched HGS, or a partial pipeline for published C-B&B while describing it as faithful. If the enriched HGS is unavailable, investigate the implementation/source/license options and report that fidelity blocker explicitly. A diagnostically useful `CBB_without_HGS` variant is permitted only if separately named, flagged `NON_PUBLISHED_VARIANT`, and never confused with the published baseline.

## 1. Repository inventory and baseline plan (before changes)

- Inspect existing solver core/CLI (`src/paper_ssp/`, CMake, tests), PE Task 1 implementation, PI engine, PI-B&B-H (including search strategy, completion pruning, aggressive fathoming), bounds `L1–L4`, KTNS/IGA, available HGS, timers, instance parser/catalog and training partition registry.
- Inspect optimized PI generator and dataset code only to reuse robust IO/validation mechanics; **do not change PI dataset semantics**.
- Inspect latest held-out manifests: E11 frozen assignments (472 train / 102 validation / 100 test originals), train-extension registry, prior cross-size instances, explicit reserved cohorts. Don't modify them.
- Record a paper-to-code compliance matrix before writing new code. Mark each component `present / incomplete / missing`, and state the exact fidelity criteria.
- Keep isolated baseline code paths/feature flags: running published PI or PE without the C-B&B wrapper must remain possible and unchanged.

## 2. Implement the published preprocessing and exact routing semantics

**Preprocessing:**

- Compute initial valid root lower bound `L3(empty)` exactly as in the paper; distinguish root/trivial LB from upper bound. No use of the true optimum or held-out results.
- Run short exact PE stage respecting the paper's timing/status/lower-bound semantics; validate the feasible incumbent sequence and objective (KTNS or independently validated sequence objective). Detect and return exact proofs from this stage.
- Implement faithful PI-B&B-H (Section 6), not only standalone PI. Respect its best-first/search policy, completion-pruning rule, and almost-exact fathoming. Track whether any non-exact rule fired; do not misrepresent the heuristic lower bound as a proof when it did. Expose `PIH_TIMED_OUT`, `PIH_NONEXACT_RULE_USED`, and valid incumbent and lower-bound-update flags.
- Reproduce the enriched HGS **as used in C-B&B**, if source is present or can be ported with acceptable license. Preserve random seed handling and the PI-H incumbent injection. If faithful replication is blocked, report the blocker; do not fabricate the component or silently skip it.
- If the preprocessing pipeline proves optimality, terminate and record a `PREPROCESS_PROVEN` result with the proving stage. Never emit a router training example for such a case.
- Preserve stage timings (PE_short / PIH_short / HGS) and total preprocessing time, post-preprocessing incumbent *sequence witness*, `UB`, any valid `LB`, the threshold gap `UB - (m-c)`, and status. Show precisely which values the router can access.

**Final routing and solving:**

- Default published selector: `PE` if `UB - (m-c) <= 4`, `PI` otherwise. Make `Delta` configurable, default 4. No learned routing yet.
- Final PI and PE both begin from the **same, immutable post-preprocessing snapshot**, including verified incumbent witness/objective, root bound and algorithm-compatible initialization; each gets independent native search scratch state. Implement `run_exact_from_snapshot(snapshot, algorithm, cap)` or equivalent. The two solvers may differ internally but must not receive different incumbents.
- Expose a forced-route switch (`published`, `force_pi`, `force_pe`) for **future training-instance-only experiments**, and preserve the published route as the default. No policy can declare an unsolved instance optimal merely because a heuristic found a good solution.
- Record `PROVEN / TIME_LIMIT / ERROR`, optimal objective and proof-validity flags, incumbent-at-timeout if any, node count, final-stage time, end-to-end time, and memory/exit diagnostics. If an instance times out, don't assert optimality; preserve its best feasible UB and proven LB separately.
- A strict **total wall-clock** cap and a configurable **final-stage cap** must be explicit; a cap is not equivalent to a proof. Include model load/feature overhead later when relevant.
- Any temporary shortcut that differs from the published pipeline must be named in results, with a reproducibility flag (`published_fidelity` boolean and reasons). A parity failure must block subsequent *paper-faithful* labels, not be suppressed.

## 3. Snapshot API / router feature boundary

Create a deterministic, versioned *post-preprocessing* snapshot serialization containing:

- Canonical original instance ID + family + normalized content fingerprint + `n,m,c` and tool requirement data/hash.
- Feasible incumbent sequence, verified `UB`, valid `LB`, baseline gap, route chosen at `Delta=4`, and algorithm-independent deterministic setup data.
- Preprocessing stage statuses, timings, proof flags, source/configuration/version of PE, PI-H, HGS, `t_max`, seed, snapshot hash, and the precise list of features computable **before routing**.
- Mark whether the instance is `PREPROCESS_PROVEN` or `ROUTE_ELIGIBLE`. Never route/label the former.
- A schema version and a stable replay contract. Recreate solver-specific scratch state on every run; do not serialize raw pointers or opaque process state.

Prevent any feature leakage: *no* full optimum, final PI/PE runtime, final search-node counts, post-route incumbents or counterfactual results in router input. Preprocessing runtime is legal only because it occurs before the actual decision.

## 4. Correctness and scientific fidelity tests

1. **Small exhaustive oracle:** enumerate all job permutations for small SSP instances (and validate KTNS/IGA sequence costs), compare C-B&B's proved optimum and witness to brute force, independently under forced PI and forced PE.
2. **Proof discipline:** PE_short success, PIH_short success without non-exact rule, PIH non-exact flag, HGS improvement without proof, final exact proofs, and timeouts. Verify LB is never invalidly promoted from a non-exact PI-H run.
3. **Router parity:** published decision reproduces threshold 4 on fixtures below, equal to, and above threshold. Include same-gap/different-feature examples.
4. **Snapshot replay:** PI/PE forced runs start from bitwise/deterministically equivalent incumbents, stable tool input, and independent scratch state. Running in opposite order does not change outcome.
5. **Determinism:** fixed seed, stable serialization and hashes, actual short run across Windows/Python/native CLI as used in repository. Very short `t_max` has platform variability; log and diagnose it.
6. **Regressions:** existing standalone PI/PE proof tests and previously trained PI model interfaces remain intact.
7. **Published paper comparison:** on a *small, non-reserved diagnostic sample* report proof statuses, objectives, preprocessing/route distribution and runtime versus paper's reported behavior. Do **not** claim machine-to-machine runtime equality; document hardware/software differences and missing components.
8. **Training isolation:** implement registry/access interfaces so later collectors can restrict to TRAIN or approved `train_extension`, excluding VALIDATION/TEST and cross-size/reserved originals by ID + aliases + fingerprints.

## 5. Deliverables

- Native C++ C-B&B driver or equivalent efficient implementation, a thin callable CLI and reproducible flags for published and forced routing; integration tests.
- `POST_PREPROCESS_SCHEMA.md` (or JSON schema), serializer/deserializer, validation and route-stage output.
- `PAPER_FIDELITY_MATRIX.md`: each Section 7 component, code reference, tests, missing details and `FULL_PUBLISHED_CBB: YES/NO` verdict. **Do not say YES if HGS or PI-H is absent/nonfaithful.**
- `IMPLEMENTATION_REPORT.md`: actual code changes, tests (commands/results), objective/proof parity, smoke run findings, timing caveats, and unresolved blockers.
- One *actual working* copy/pasteable PowerShell **short smoke** command from repo root, if implementation passes. Do not invent flags; use implemented CLI names.

**Do not:** launch a multi-hour run; mutate frozen PI/PE dataset archives or split files; produce training labels; train a router; claim published fidelity without verification. If a critical component is missing, implement what is safely possible, document the blocker and prohibit Task 2's paper-faithful data mode until fixed.

## Final Codex response

List files changed, tests and results, paper fidelity status (especially PI-H and enriched HGS), replay/snapshot interface, and exactly one executable **short** smoke command. State plainly whether the full published C-B&B is ready for Task 2. Do not run any production campaign.
