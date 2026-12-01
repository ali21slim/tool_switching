# PE-B&B implementation report

## Pre-implementation checklist

- Section 5 DFS and fixed reference order belong in the independent native PE engine in `PE-B&B/src/pe_bb.cpp`. Freeze the initial incumbent order, with the input order as the default witness and reference.
- KTNS belongs in reusable scratch storage in the PE engine. Break equal next-use priorities by lower tool ID, as in the existing repository evaluator.
- Proposition 4 belongs in the PE node evaluator, with a separate empty-root bound and exact leaf evaluation.
- Propositions 5 and 6 belong in the PE node evaluator, using the current prefix's canonical KTNS magazines. Traverse all eligible adjacent pairs for Proposition 6.
- Incumbent validation, cancellation, metrics, snapshots, and replay belong in `pe_bb.hpp` and its implementation. The JSON entrypoint will use the existing SSP1 loader and diagnostic JSON parser.
- Exhaustive permutation and magazine-DP checks, existing exact PI cross-checks, and bounded CPU smoke runs belong in `PE-B&B/tests/test_pe_bb.cpp`.

## Result

The independent `published_PE` solver is exact and validated on the cases below. The broader legacy Python regression gate is blocked by missing checkout artifacts and a pinned Python dependency. The three existing native CTest targets and the self-contained PI Python checks passed. Task 2 and Task 3 were left untouched.

## Fidelity and interfaces

| Section 5 component | Implementation and convention |
| --- | --- |
| Positional extension and DFS | `paper_ssp::pe::Solver` uses append-only depth-first search. The initial validated incumbent fixes the reference order for the entire run. The default incumbent and reference are the input order. A strict improvement changes the witness and upper bound. Equal objectives keep the current witness. |
| KTNS | Free initial loading follows first use and then ascending tool ID. Eviction selects farthest next use and then the largest tool ID. Ties therefore preserve earlier tool IDs consistently. Both rules depend on magazine coverage for tools needed within the prefix. Future-only tools have lower priority than those tools. Bitmask schedules are rebuilt for the current prefix. When every prefix tool fits, a single configuration represents all positions and equals the canonical KTNS schedule. |
| Proposition 4 | The empty root uses the union of all required tools minus capacity, floored at zero. Every nonempty internal node uses the published signed L4 expression. `evaluate_prefix` also exposes the raw expression at a complete prefix, which can fall below the exact leaf objective when tools fit with free slots. Search compares a leaf's exact KTNS objective directly to the incumbent. |
| Proposition 5 | Compares the last two zero-based jobs and their respective KTNS magazines for the published descending-ID rule. |
| Proposition 6 | A reverse suffix-union pass examines all right positions, corresponding to paper indices 2 through the prefix length. It checks the preceding job's requirements against both the right magazine and right-inclusive suffix. Rule 5 receives the prune count when both rules apply at the same visit. |
| Fathoming | Internal nodes with `L4 >= incumbent.objective` cannot strictly improve the incumbent. A dominance swap strictly decreases the lexicographic sequence while preserving or reducing completion cost. The fixed visit order can put that representative either before or after the pruned prefix. |
| Order hook | `Options::child_order` receives an immutable pre-branch snapshot and must return a permutation of all remaining IDs. A malformed order yields `ERROR`. The observer and order hook are optional, and baseline search makes no snapshots. |
| Capture and replay | `Options::capture_if` and `on_snapshot` select and deliver an owning snapshot before the first child visit. It carries the original model and fingerprint, prefix, ordered remaining jobs, incumbent witness and objective, frozen order, dominance flags, prefix cost, L4, and visit index. The original requirements and prefix can reproduce the full canonical magazine schedule with `evaluate_prefix`. `Solver::resume` uses the stored upper bound, re-enters the parent, applies the supplied order at that parent, and uses the frozen order below. `SUBTREE_COMPLETE` reports exhaustion under the published pruning rules. A dominance swap can point outside an interior replay subtree, so replay provides no proof of the constrained or global optimum. |
| Limits | The solver checks steady-clock time and the optional cancellation predicate at node entry and before returning a proof. The native node budget caps evaluated visits. The initial witness is validated or constructed before the first stop check so it is available on a zero-budget run. Instance loading and immutable model construction precede the solver timer. Stop checks are cooperative at node boundaries. |
| Existing integration | The standalone target `ssp_pe` is the new Section 5 entrypoint. The existing `ssp_paper` modes and C-B&B preprocessing retain their existing code and protocols. |

Source [Locatelli, Côté, and Coelho, Section 5 and Propositions 4–6](https://arxiv.org/html/2609.03219#S5).

### Files and node convention

- `PE-B&B/src/pe_bb.hpp` defines the native solve, evaluation, capture, replay and instrumentation API.
- `PE-B&B/src/pe_bb.cpp` implements search and its CPU workspace. The model is shared and immutable. Every solve or replay has its own mutable workspace.
- `PE-B&B/src/pe_bb_main.cpp` wraps the solver with the repository's one-line JSON protocol and SSP1 loader.
- `PE-B&B/tests/test_pe_bb.cpp` runs the independent oracle, replay and limits checks, and timed parity smoke cases.

`search_nodes` increments when a search visit begins after stop and node-budget checks. It includes the root, each reached child, all pruned nodes and complete leaves. A replay counts its captured parent as visit 1. A completed run partitions visits into branched nodes, leaves, bound prunes, and the two dominance prune counts. Initialization does not count as a visit. Jobs and tools are zero-based throughout the interfaces.

## Verification

- 33 deterministic cases with 1 and 3–8 jobs matched independent exhaustive sequence enumeration with a full-magazine TRP dynamic program. Cases cover empty requirements, unused tools, ties, identical and disjoint tool sets, near-full magazines, varying overlap, and repeated groups. The test independently checked witnesses and passed all four dominance settings. Alternate child orders, every warm-start permutation for cases up to five jobs, and multiword masks with up to 70 jobs or 131 tools also passed.
- 288,840 ordered prefixes matched the independent TRP objective and the exact signed L4 formula. Every L4 was at most the best completion of its ordered prefix. The tests checked magazine capacity and coverage and recomputed switches from consecutive magazines. A separate direct-scan KTNS also checked exact magazine tie behavior on all prefixes up to six jobs and a deterministic sample of larger cases.
- The existing exact PI implementation matched the oracle on all 33 small cases. PE and PI also both proved the original catalog instances Catanzaro `datA1` (10 jobs, objective 10), Crama `s1n001` (10 jobs, objective 7), and Yanasse `L2-1` (15 jobs, objective 5).
- Native tests checked positive and negative cases for each dominance condition, including an interior Proposition 6 trigger with different magazines. They also checked fixed reference order across incumbent updates, root and interior replay, invalid overrides and warm starts, strong-vs-weak warm starts, zero and active timeouts, node caps, cancellation, and reuse after cancellation.
- Release `ctest --test-dir build/pe-task1 --output-on-failure` passed all four targets. Focused Python regression ran 16 cases with 14 passes and two skips for optional artifacts. It included `test_paper_ssp`, `test_pi_mlp`, `test_pi_depth1_online`, and the two self-contained `test_pi_depth1` methods. Full `python -m unittest discover -s 'PI-B&B/tests' -p 'test_*.py'` ran 149 cases with 125 passes, 8 skips, 15 errors and 1 failure. The incomplete cases required historical Phase 1/2 and A1 data, initializer selections or an archived incumbent, the Graph Campaign's pinned source layout, or unavailable `psutil==7.2.2`. The package install had no matching distribution in the configured environment. The missing archived incumbent caused the MLSB CLI's exit 4.
- The standalone CLI smoke checked `PROVEN` with a valid witness, `TIME_LIMIT` and `NODE_LIMIT` with no proof, and `ERROR` for invalid JSON fields or incumbent cost. Catanzaro `datA1` returned objective 10 in 14,826 visits, with 11,781 L4, 144 Proposition 5, and 55 Proposition 6 prunes.

## Initial CPU profile

Release C++17, GCC 16.2 x64 on Windows on a Snapdragon X2 Elite Extreme machine. Runs were CPU-only and capped. `parity_smoke.csv` includes current timing and node counts. The PE timings below include per-stage timing overhead. PI uses its existing node convention and includes its setup in these measurements.

| Case | Objective | PE visits | PE wall | Brute-force wall | PI wall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Overlap, 8 jobs | 6 | 1,593 | 1.04 ms | 7.95 ms | 20.93 ms |
| Catanzaro, 10 jobs | 10 | 14,826 | 10.17 ms | | 186.82 ms |
| Crama, 10 jobs | 7 | 2,562 | 1.71 ms | | 223.78 ms |
| Yanasse, 15 jobs | 5 | 3,701 | 2.96 ms | | 163.85 ms |

Across the three profiled catalog runs, KTNS was the largest measured stage. On Catanzaro it took 2.06 ms, L4 took 0.67 ms, dominance took 0.18 ms, and in-place state updates took 1.34 ms. Timing calls and traversal explain part of the unassigned wall time. Copying all 818 eligible branch snapshots on Yanasse accounted for 0.17 ms of the 3.24 ms capture run and preserved the witness and visit count.

The CPU path uses multiword bitmasks, incremental required-tool counters, sparse next-use links, bulk victim selection for multiple misses, and preallocated traversal and magazine storage. Snapshot copies occur on demand. Thirteen alternating unprofiled measurements compared the initial bitmask implementation with the final shared-magazine path and single-eviction scan. Median times went from 3.308 to 3.276 ms on Catanzaro, 0.596 to 0.555 ms on Crama, and 1.281 to 1.266 ms on Yanasse. All non-time JSON fields matched. These are smoke measurements on three fixed instances.

## Run

Configure and build from the repository root using an installed CMake and compiler. For Windows MinGW, use an appropriate generator such as Ninja.

```powershell
cmake -S 'PE-B&B' -B build/pe-task1 -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/pe-task1
ctest --test-dir build/pe-task1 --output-on-failure
'{"policy":"published_PE","instance":"PI-B&B/data/normalized/Catanzaro/Tabela1/datA1.ssp","seconds":2}' | & ./build/pe-task1/ssp_pe.exe
```

Optional JSON keys are `incumbent` with `sequence` and `objective`, `seconds`, `node_limit`, `dominance5`, `dominance6`, and `profile`. Use Ctrl+C to request cancellation in a console. The executable returns 0 for a complete proof, 2 for limits or cancellation, and 4 for errors. Capture and replay are native C++ APIs.

To reproduce the CSV, run `ssp_pe_tests` directly and capture stdout. The file uses an empty oracle field for catalog cases checked against exact PI.

## Follow-up correctness and CPU audit

- Independently checked the Proposition 5 predicate and every qualifying Proposition 6 pair at all 288,840 evaluated prefixes. For each of the 400,478 qualifying rule applications, the oracle independently verified that the swapped prefix's best completion was no worse. The CSV records the counts in `dominance_swaps_checked`.
- Compared the optimized schedule with the sparse fallback, repository KTNS objective, and a direct-scan canonical KTNS at the 63-, 64-, and 65-job boundaries. Also checked filtered snapshot capture, exact replay node budgets, invalid incumbent rejection and CLI proof/limit statuses.
- The new KTNS path uses an incrementally maintained 64-bit position mask per tool for instances of at most 64 jobs. It uses the first set bit after the current position for eviction priority, preserving the existing tool-ID ties. The general sparse implementation handles larger instances. The console stop flag uses lock-free atomic storage.

A bounded before/after profile used the prior Release binary and the updated Release binary. Each wall median used 17 alternating pairs without instrumentation. Each KTNS median used five alternating profiled pairs. Every unprofiled non-time JSON field, including the incumbent witness and all prune and visit counters, matched on each run.

| Catalog case | PE visits | Prior wall | Updated wall | Prior KTNS | Updated KTNS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Catanzaro `datA1` | 14,826 | 12.641 ms | 11.577 ms | 8.235 ms | 7.470 ms |
| Crama `s1n001` | 2,562 | 2.258 ms | 1.809 ms | 1.426 ms | 1.238 ms |
| Yanasse `L2-1` | 3,701 | 4.943 ms | 5.114 ms | 4.208 ms | 3.625 ms |
| Catanzaro `Tabela4/datB1` | 7,492 | 14.130 ms | 12.381 ms | 11.433 ms | 10.272 ms |

KTNS time fell on all four cases. Wall time fell on three cases and increased by 0.171 ms on Yanasse in this run. These samples establish decision parity and quantify the small-run tradeoff. The checkout prerequisites for the full legacy Python regression are still missing.
