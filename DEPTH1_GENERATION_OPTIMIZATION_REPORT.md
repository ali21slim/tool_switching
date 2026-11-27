# Targeted Depth-1 data generation optimization

The targeted generator now has an opt-in **optimized CPU evaluator** for
states with 11–13 jobs remaining. On three archived benchmark states, the
combined time to evaluate the full candidate vectors dropped from **9.90 s
to 0.46 s**, a **21.3× speedup**. Both evaluators reproduced the archived
labels exactly. Legacy remains the default.

## What the generator computes

The generator discovers active states on the published PI branch-and-bound
trajectory. Each snapshot includes the ordered prefix and the incumbent
solution at that point in the search.

To label a snapshot, the evaluator forces each remaining job as the next
branching choice. For that candidate, it visits all insertion positions in
ascending order and runs the PI continuation, carrying any incumbent
improvement to the next insertion position. The `Q1` value is the number of
visited nodes, including the forced-choice root. The label includes the full
`Q1` vector, the chosen job, ties, and 31 features per candidate. A timed-out
vector is recorded as incomplete.

## What changed

| Change | Effect |
| --- | --- |
| Removed the per-candidate bounds cache in optimized rollouts | Later insertions preserve the relative order of placed jobs. Once two branches disagree on that order, their ordered prefixes cannot converge. The evaluator avoids storing these bounds. |
| Reused the prefix buffer during traversal | Moving the inserted job through the available positions avoids allocating a new prefix at every child. |
| Precomputed pairwise tool-union sizes and sorted MST edges | PI job selection and minimum spanning tree bounds reuse work across search nodes. The MST keeps the same edge ordering and tie-breaking. |
| Packed tool sets into 64-bit masks where possible | The insertion bound uses compact set operations for instances with up to 64 distinct used tools. Larger tool sets use the exact set-based calculation. |
| Stopped bound calculations once pruning was established | A node can be pruned as soon as any existing bound reaches the incumbent objective. |
| Made evaluator concurrency configurable | Legacy defaults to two workers and optimized defaults to up to four. The controller reserves memory across evaluators and the discovery worker. |

Both modes share the same discovery trajectory, incumbent rules, candidate order,
tie-breaking, and feature calculation. Under a wall-clock cap, the modes can
complete different sets of states because they reach deadlines at different
points in the search.

## Measured results

Three archived Yanasse snapshots were replayed with the same Windows Release
executable. One snapshot was tested at each remaining-job count. For every
snapshot, both modes matched the archive's full `Q1` vector, chosen job,
ties, and feature matrix.

| Benchmark state | Jobs remaining | Legacy | Optimized | Speedup |
| --- | ---: | ---: | ---: | ---: |
| Yanasse L1-7 | 11 | 0.1918 s | 0.0084 s | 22.8× |
| Yanasse L3-1 | 12 | 0.8326 s | 0.0116 s | 71.6× |
| Yanasse L2-1 | 13 | 8.8725 s | 0.4442 s | 20.0× |
| **Total** | | **9.8969 s** | **0.4643 s** | **21.3×** |

Six synthetic snapshots that completed in both modes also matched exactly.
Their combined evaluator time fell from 7.00 s to 0.26 s, about 27×.
Native tests compared candidate counts and final incumbent witnesses against
the existing solver and exercised the fallback for more than 64 used tools.
The Windows runner also generated and resumed the same synthetic label in
both modes.

These figures measure evaluator time. A separate live smoke test attempted
three new states under a 35-second invocation budget. It reached the work
cutoff at about 31.5 seconds and added zero complete labels. Full-campaign
throughput, including discovery and checkpointing, remains unmeasured.

## Follow-up review

- Optimized runs retain interrupted attempts in the audit trail and can
  retry their snapshots when resumed. Vector timeouts remain censored.
- The scheduler lets earlier workers return temporarily reserved time
  before dispatching a snapshot that would otherwise get a shortened
  per-parent cap.
- A prebuilt optimized worker must advertise the expected protocol before
  the runner dispatches discovery or evaluation. Explicit CMake toolchains
  have separate build caches, so switching generators or platforms does
  not invalidate an existing build tree.
- Pair-cost preparation checks the worker deadline and publishes its
  tables only after both are complete.

After these fixes, both evaluators again reproduced the three archived
labels exactly. Combined evaluator time in the follow-up run was 10.42 s
for legacy and 0.46 s for optimized.

## Second optimization pass

The optimized mode now uses reusable arrays to calculate the exact
tool-switch objective. It also uses early-pruning bounds for discovery nodes
outside the requested snapshot window. In-window snapshots retain the
complete diagnostic bounds and the same checkpoint format.

In the prototype comparison against the first optimized worker, the
objective change reduced total evaluation time from 12.21 s to 1.11 s across
nine distinct archived states completed by both versions. Two more prototype
evaluations completed in under a second when the first optimized worker hit
the 10-second cap. All completed vectors, choices, ties and saved features
matched their archives.

The discovery comparison used 17 fixed-node slices across nine instances,
spanning all three benchmark families. It visited 48,405 nodes and produced
28 matching snapshots, with exact agreement on the incumbent and frontier at
every checkpoint. Total subprocess wall time decreased from 31.15 s to
0.69 s. These stage measurements do not measure end-to-end label throughput.

## Running either mode

From the repository root, use the local Release binary built during
verification.

```powershell
python scripts/run_pi_depth1_targeted_11_13.py --engine optimized --workers 4 --worker-binary build/ssp_pi_depth1_targeted.exe
python scripts/run_pi_depth1_targeted_11_13.py --engine legacy --worker-binary build/ssp_pi_depth1_targeted.exe
```

The runner uses `data/catalog.csv` and the frozen E11 split assignments.
Add `--dry-run` to check the inputs and eligible training parents. Resume
with the same engine and output directory. You can adjust the worker count
between invocations. Each output directory has a `RUN_REVIEW.md` with
completion rates and labels per hour by remaining-job count.
[Runner and ARM64 build instructions](README.md#targeted-depth-1-label-generation)

## CPU and GPU

Both modes run on the CPU. The measured binary is x86-64 and ran through
Windows emulation on the Snapdragon X2 Elite Extreme. The runner can target
native ARM64 through CMake with the ARM64 C++ toolchain installed. Native
ARM64 performance was not measured.

The Adreno X2-90 is unused by the generator. A possible GPU experiment is
to batch lower-bound calculations across independent rollouts while keeping
the search and incumbent updates on the CPU. That backend has not been
implemented or benchmarked. Its comparison should measure exact complete
labels per hour against the optimized CPU mode, including batching overhead.
[Qualcomm GPU capabilities](https://www.qualcomm.com/laptops/products/snapdragon-x2-elite)
