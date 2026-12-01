# CODEX TASK 1/3 — Implement and verify the published PE-B&B exact solver

**Dependency:** This task comes before Task 2 (PE Depth-1 teacher) and Task 3 (PE-E11 audit).  
**Mode:** IMPLEMENT + TEST + REPORT. Do not launch any long data-generation campaign or a broad benchmark.  
**Repository:** The user's existing tool-switching (SSP) repo. Inspect its files; do not assume that a currently named component is already an exact PE-B&B implementation.

## Goal

Add a **faithful, independent, CPU-efficient Positional-Extension Branch-and-Bound (PE-B&B)** implementation matching Section 5 of:

> Locatelli, Côté, and Coelho (2026), *An Exact Combinatorial Branch-and-Bound Algorithm for the Job Sequencing and Tool Switching Problem*, https://arxiv.org/html/2609.03219

The published solver uses prefix-extension branching; depth-first search; a reference child ordering derived from an incumbent sequence (or input order where unavailable); an optimal **KTNS** schedule of magazine configurations for each prefix; the **L4** lower bound of Proposition 4; and the **two exact dominance rules** (Propositions 5 and 6). This is **not** PI insertion branching, PI-B&B-H, or a basic permutation enumerator.

### Before coding: investigate the repository

1. Locate the existing native SSP solver, build system and instance catalog. In particular inspect `src/paper_ssp/` (e.g. `core.hpp`, `depth1.hpp`, `online_depth1.hpp`, other relevant headers), available CLI/JSON protocol, `scripts/`, `tests/`, and existing PI/B&B correctness tests. These are starting pointers, not a claim about repo layout.
2. Check whether any PE-related code, KTNS/IGA implementations, tool-mask utilities, incumbent handling, time-limit conventions, or a partially integrated C-B&B already exist. Reuse reliable primitives; do **not** implement PE by patching PI's insertion tree.
3. Read the cited **full Section 5 and Propositions 4–6**, then identify any ambiguity in the publication (e.g., exact KTNS tie handling or reference-order refresh). Record the chosen deterministic implementation convention and why it preserves exactness. Do not silently guess a pruning rule.
4. Write a short pre-implementation checklist mapping each published PE component to a repository implementation location.

## Functional specification

### A. PE search tree and reference order

- A node is an **ordered prefix** `sigma=(j_1,...,j_l)`. Every eligible remaining job `j` produces the child `sigma + (j,)` (append only). From the root, enumerate all required prefix-extension branches, subject to **sound** bounds/dominance.
- Search depth-first; maintain a deterministic published-style child reference order based on the incumbent permutation when available, else input order. Keep a documented stable tie convention. Investigate whether the paper's **fixed** reference ordering stays fixed after incumbent improvements; do not quietly reinterpret it as dynamic reordering.
- The search maintains a feasible complete incumbent **sequence witness** and its tool-switching objective. The incumbent improves during search. Support both (1) normal feasible initialization and (2) a supplied externally computed incumbent from future C-B&B preprocessing, validating its permutation and true objective.
- Expose a safe, explicit *child-order override hook* or a policy callback **only for order**, which Task 2 can use. The baseline path must be byte-for-byte/decision-parity deterministic when the override is absent.
- A learned policy must never discard otherwise non-prunable children; preserve solver completeness and optimality.

### B. KTNS prefix objective and magazine configurations

- At every relevant prefix, compute **optimal magazine configurations** `M_1,...,M_l` using **KTNS**, and the consistent prefix objective `z(sigma)`. This is required for **both dominance rules**. IGA may be reused for independent numerical checks, but a mere objective count without magazine configurations is insufficient.
- Verify magazine capacity and job-tool coverage at every position, and independently recompute tool-switch counts from consecutive magazines in tests.
- Beware that KTNS over a partial prefix can select different configurations after extending the prefix. Any reuse/caching must preserve the canonical correct prefix result, not assume the magazine schedule stays unchanged.

### C. Published `L4` lower bound (Proposition 4)

For nonempty prefix `sigma`, with remaining jobs `R`, all tool sets `T_j`, capacity `c`, prefix tool union `T_sigma = union(T_{sigma_i})`, let:

```
A_sigma = T_{sigma_l} union (union_{j in R} T_j)
s_sigma = |T_sigma intersect A_sigma| + max(c - |T_sigma|, 0)
L4(sigma) = z(sigma) + |A_sigma| - min(c, s_sigma)
```

- Implement this expression faithfully, using signed arithmetic and exact integer set operations/bitsets, handling boundary cases (empty root, singleton prefix, no remaining jobs) explicitly.
- Integrate sound fathoming with incumbent UB (`LB >= UB` when appropriate to prove no **strict** improvement exists, while preserving a valid incumbent witness) and report the convention.
- Do not substitute PI bounds `L1–L3` as PE's published `L4`, or add unproven pruning optimizations.
- For small instances, compare bound values to an independently enumerated **best completion consistent with the prefix**; every valid `L4` must be <= that completion optimum.

### D. Both *exact* dominance rules (Propositions 5 and 6)

Using KTNS's optimal configuration sequence `M` for the **current prefix**:

1. **Prop. 5:** for `l>=2`, if `M[l-1] == M[l]` and the penultimate job ID is **greater** than the last job ID, the prefix is dominated by the adjacent swap. Use explicit 0-based/1-based mapping to avoid off-by-one mistakes.
2. **Prop. 6:** for **any** `p in {2,...,l}` (paper's 1-based indexing), if ALL of the following hold:
   - `T[sigma[p-1]]` is a subset of `M[p]`;
   - `T[sigma[p-1]]` is a subset of `union_{k=p}^l T[sigma[k]]`;
   - `sigma[p-1] > sigma[p]`;
   then the prefix is dominated by swapping adjacent jobs at `p-1,p`.

Implement both rules at their full published strength, not a weaker test checking only the last pair for Prop. 6. Record counters for their contributions. Verify exactness with rules individually enabled/disabled and together. **Do not borrow the non-exact fathoming rule of PI-B&B-H**; it is explicitly not sound for exact PE.

### E. State, instrumentation and integration interface

Provide a stable native interface to:

- Solve an original catalog SSP instance with `policy=published_PE` and optional validated incumbent witness; report `{status, optimality_proven, best_objective, best_sequence, elapsed_wall_s, search_nodes, incumbent_updates, bound_prunes, dominance5_prunes, dominance6_prunes, ...}`. Distinguish `TIME_LIMIT`/external stop/error from `PROVEN`.
- Specify exact node-count convention: root included/excluded, count at generated/visited/expanded point, handling a pruned child, etc. Keep consistent for all future PE rollouts and policies.
- Safely *snapshot a pre-branching, non-pruned PE state* for Task 2: parent prefix, ordered remaining IDs, original instance fingerprint, incumbent objective + full witness, frozen reference order/tie convention, relevant branch/global context, and runtime feature inputs. Do not snapshot a state after visiting any of its children.
- Provide a testable continuation API that resumes **the full subtree of the captured parent**, with a specified child order at that parent and the normal published PE order below it. This is a required foundation for Task 2, but the counterfactual vector runner is implemented in Task 2.
- Support a fixed budget/time limit and graceful cancellation using the repo's native time-control style. Do not report timed-out searches as optimality proofs.
- Preserve PI code and its output behavior; adding PE must not change existing PI tests or model inference.
- Add an ergonomic CLI/JSON mode matching current repo conventions; report the **actual implemented** command(s), rather than inventing interface names.

## Correctness test requirements (mandatory)

1. **Independent brute-force oracle:** On a diverse deterministic suite of small SSP instances (e.g., `n=3..8`, varying capacities/tool overlap), enumerate complete job sequences and evaluate optimal switch cost using a *separate, checked* KTNS/TRP evaluator. Compare exact optimum and valid incumbent witness against PE. Include ties, near-full magazines, identical tool sets, disjoint tool sets and pathological symmetries.
2. **Published PI cross-check:** On small/medium instances where both terminate, PE and the existing exact PI baseline must prove the **same optimal objective**. Matching PI does not replace the independent oracle.
3. **Bound tests:** Check the Proposition 4 formula exactly on hand-built prefixes and verify lower-bound validity against enumerated completions.
4. **Dominance tests:** Construct positive and negative examples for each condition of Propositions 5 and 6, including a Prop. 6 trigger at an interior pair (not just the final adjacent pair). Verify disable/enable toggles never change the optimum across the deterministic suite.
5. **Reference and override tests:** Assert baseline child order, deterministic tie handling, and override first child while still visiting all other required branches. Verify objective invariance across different legal orderings.
6. **Incumbent tests:** Validate complete witness/tool-switch objective, reject invalid supplied incumbents, verify pruning behavior with stronger/weaker valid incumbents and no false `PROVEN` from a timeout.
7. **Timeouts and cancellation:** Confirm correct status, bounded elapsed time and no corrupted state after cancellation.
8. **Integration regression:** All existing PI-related tests must pass unchanged. Run a small native CLI smoke test with objective+nodes output.
9. **Performance profiling:** Run **short, controlled** CPU-only PE vs brute-force/PI smoke cases. Profile KTNS, bound, dominance and state-copy hotspots. Optimize with bitmasks/preallocated buffers only when equivalence is validated. Avoid a long benchmark or training campaign.

## Outputs and report

- Implement in the existing native code layout, adding minimal focused tests under `tests/` and thin Python/CLI glue only if needed.
- Create `PE-B&B/results/pe_bb_implementation_v1/IMPLEMENTATION_REPORT.md` with implementation paths, Section 5 fidelity checklist, numerical optimum checks, tested family/size coverage, node convention, known deviations/assumptions, test commands/results, CPU profiling summary, and exact entrypoint(s).
- Produce a small machine-readable parity/smoke report (`.json` or `.csv`) with the oracle and PE results.
- State clearly whether the PE solver is **exact and validated**; if any core requirement fails, mark it a **BLOCKER for Task 2** rather than claiming it works.

## Codex final response

Summarize changed files, exactness validation, tests passed/failed and limitations; give one working short **smoke-test command**. **Do not start production label generation or automatically launch Task 2 or Task 3.**
