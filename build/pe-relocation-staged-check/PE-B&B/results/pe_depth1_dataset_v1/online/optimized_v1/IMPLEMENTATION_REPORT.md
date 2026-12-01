# PE Depth-1 implementation report

## Result

The Release worker collected 48 distinct branching states from four frozen E11 training originals, with original sizes 10 and 15 and remaining sizes 4 through 7. All 48 full vectors completed. The 264 candidate replays matched cold PE on exact node counts, proof status, final objective and incumbent witness. Running the same sample with one worker produced the same state keys, costs, minimizer sets, teachers and final witnesses. A separate four-vector timeout smoke produced four censored records and zero complete records.

The saved cost is the number of visited nodes in the captured parent's full continuation, including the parent. The forced choice changes only the first child at that parent. Other siblings and all descendants use the fixed PE reference order. The collector initializes the reference with ascending original job IDs and keeps it fixed as the feasible incumbent improves. A candidate starts from the exact saved incumbent and can improve it during its own replay. The teacher prefers the baseline among exact minimizers and otherwise uses the lowest minimizing job ID.

The proof status is `SUBTREE_COMPLETE` under the Task 1 PE dominance rules. Interior replay retains cross-subtree dominance from the original global PE search. For an unrestricted interior optimum, the native tests also exhaustively enumerate feasible completions with dominance disabled. The official labels keep both published rules enabled.

| Original | Remaining r | Candidate job → nodes | Saved UB → final UB across candidates | Baseline | Exact minimizers | Teacher |
|---|---:|---|---|---:|---|---:|
| Catanzaro datB2, prefix 0–10 | 4 | 11→14, 12→14, 13→22, 14→19 | 38→36 | 11 | 11, 12 | 11 |
| Catanzaro datB2, prefix 0–9 | 5 | 10→19, 11→19, 12→23, 13→32, 14→26 | 38→36 | 10 | 10, 11 | 10 |
| Catanzaro datB2, prefix 0–8 then 13 | 5 | 9→24, 10→24, 11→24, 12→24, 14→20 | 36→35 | 9 | 14 | 14 |

## CPU and controller measurements

The hot path reuses Task 1's immutable bit masks, tool-use lists and preallocated KTNS buffers. Each vector builds its parent prefix and reference ranks once. Candidate replays replace their incumbent and counters, reuse the restored prefix bookkeeping and skip repeated KTNS, L4 and dominance evaluation at the already verified parent. The parent still contributes one visit and one branch. Each descendant recomputes its pruning decisions against that replay's current incumbent. The small-instance hot path polls time and cancellation every 16 visits and checks again before returning a proof. An interrupted workspace is discarded.

Each native evaluation process batches states from one original and reuses its immutable model. The Python controller reuses the optimized PI process containment, memory checks, committed readers and atomic-replace retry. Native workers run in private process trees. The controller yields while workers run, gives available slots to smaller remaining sizes and adjusts per-vector caps using recent observations within a configured ceiling. The production CLI requires an explicit global wall budget.

| Same 48 states | One worker | Two workers |
|---|---:|---:|
| Charged wall time, including setup and reporting | 2.101 s | 1.602 s |
| Complete vectors per charged hour on this sample | 82,241 | 107,841 |
| Cold native replay wall | 14.160 ms | 6.018 ms |
| Prepared native replay wall | 11.397 ms | 4.630 ms |
| Cold / prepared native replay wall | 1.24× | 1.30× |
| Native candidate search wall | 11.126 ms | 4.517 ms |
| Native feature extraction wall | 0.276 ms | 0.107 ms |
| Collection search wall | 1.679 ms | 0.815 ms |
| Snapshot copying wall | 0.102 ms | 0.048 ms |
| Collection serialization wall | 10.967 ms | 3.565 ms |
| Controller setup wall | 1.443 s | 1.373 s |
| Dispatch wall, including launches | 146.7 ms | 91.8 ms |
| Python record validation wall | 14.4 ms | 5.3 ms |
| Archive checkpoints, including invocation checkpoint | 105.0 ms | 64.8 ms |
| Report generation wall | 6.1 ms | 3.0 ms |

The charged-hour rate was 1.31× higher with two workers in this pair of short runs. Setup dominated both timings. The Windows process CPU counter returned 15.625 ms across the one-worker native search samples and zero across the two-worker samples because the bursts were shorter than its accounting interval. Kernel wall measurements are finer-grained. Worker, queue and section timings overlap. The timeout smoke charged 1.751 seconds including setup, launch, cancellation bookkeeping and report generation. [Two-worker summary](summary.json) · [One-worker summary](pilot_one_worker/summary.json) · [Timeout smoke summary](pilot_censor/summary.json)

The two-worker pilot supplied six complete vectors for each original-size and remaining-size pair. For `r=7`, p50/p75/p90/p95 native vector wall times were 94/145/208/238 µs for `n=10` and 331/502/619/659 µs for `n=15`. The run review gives all percentiles and censor rates. These measurements cover only the four selected originals and `r=4–7`. [Calibration](RUN_REVIEW.md)

## Dataset and recovery

- `completed_labels.jsonl` contains one ordered candidate row per legal job, with `Q_PE`, proof status, final objective and witness, features, the baseline job, exact minimizers and the teacher. The validator independently reproduces KTNS and feature values before commit. `censored_labels.jsonl` retains timeout reasons and diagnostic partial results.
- `snapshots.jsonl`, `parent_manifest.json`, `operations.jsonl` and `invocations.jsonl` retain the original IDs and aliases, dimensions, fingerprints, split evidence hashes, visit indices, exact pre-branch incumbent witnesses, reference order, rule and convention identifiers, run and trajectory IDs, seed, worker hash, caps, dispatch and timing. The seed controls the original selection order. Each trajectory samples its first eligible states by remaining size, so the archive records the position and configuration needed to assess early-traversal bias.
- The `pe:` canonical SHA-256 identity binds ordered requirements and dimensions through their content fingerprint and binds the full prefix, remaining order, reference permutation, incumbent value and witness, rules, policy, objective and counting conventions. Trajectory IDs and visit indices are provenance. One exact state can contribute at most one complete vector per archive. The one-worker subdirectory is a repeated verification run.
- `pe_state_candidate_v1` contains 16 raw integer features in reference-order candidate rows. The schema covers original dimensions, prefix length and remaining count, tool cardinality and overlap, the prefix-only KTNS magazine, reference rank, remaining tool use and current PE bounds and incumbent. Live feature extraction uses the saved state and needs no teacher rollout. [Feature schema](feature_schema.json)
- The ledger atomically commits flushed JSONL byte offsets. Recovery reads only committed bytes, truncates uncommitted tails and harvests complete worker events from interrupted operations. Windows writes use unique temporary files and retry transient WinError 5, 32 and 33. Job Objects contain worker trees. After an abrupt controller death, a prepaid wall-time lease can charge up to 12 seconds beyond observed use, bounded by the original campaign cap. Graceful exits return the unused lease.
- Enrollment verifies the 472/102/100 original E11 partition, the catalog and cross-size benchmark evidence. It closes exclusions through aliases and all known content fingerprints. It also applies catalog holdouts and the historical validation/test/quarantine evidence. The checkout supplied no approved train-extension or future-reservation manifest at the default locations. This pilot used only frozen E11 training originals. An explicit `--train-extension` accepts the balanced PI JSON format or CSV with `original_instance_id,fingerprint,split`. An explicit `--reserved-manifest` accepts JSON with `original_instances` and `fingerprints`. These inputs are verified and frozen before native search starts.

## Commands and verification

Windows ARM64 host, 18 available CPUs, GNU 16.2.0 MinGW Release worker built with `-O3 -DNDEBUG -march=native`. Worker SHA-256 `be21ed03db29ffc618f5fbd8cc6085908a330bd4bee74a3c8d17532fcd67efa7`. The historical commands below ran from the checkout root before the PE implementation moved. The no-overlap check found no other solver campaign during the verification launches. See the [PE-B&B README](../../../../README.md) for the current build and test commands.

```powershell
& .tools/students-venv/Scripts/cmake.exe -S 'PI-B&B' -B 'build/pe-cmake' -G Ninja '-DCMAKE_BUILD_TYPE=Release' '-DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe' '-DCMAKE_MAKE_PROGRAM=C:/Users/jawad/Desktop/Projects/tool_switching/.tools/students-venv/Scripts/ninja.exe' '-DCMAKE_CXX_FLAGS_RELEASE=-O3 -DNDEBUG -march=native'
& .tools/students-venv/Scripts/cmake.exe --build build/pe-cmake -j 4
& .tools/students-venv/Scripts/ctest.exe --test-dir build/pe-cmake --output-on-failure
$env:PE_DEPTH1_WORKER = (Resolve-Path 'build/pe-cmake/ssp_pe_depth1.exe').Path
python -B -m unittest discover -s 'PI-B&B/tests' -p 'test_pe_depth1.py' -v
$env:SSP_TARGETED_TEST_WORKER = (Resolve-Path 'build/pe-cmake/ssp_pi_depth1_targeted.exe').Path
python -B -m unittest discover -s 'PI-B&B/tests' -p 'test_pi_depth1_targeted_11_13.py'
python -B 'PI-B&B/scripts/run_pe_depth1.py' dry-run
python -B 'PI-B&B/scripts/run_pe_depth1.py' pilot --worker 'build/pe-cmake/ssp_pe_depth1.exe' --global-wall-cap 30 --workers 2 --stop-after 48 --max-parents 4 --per-r 3 --original-sizes 10,15 --remaining-sizes 4,5,6,7 --parity
python -B 'PI-B&B/scripts/run_pe_depth1.py' pilot --output-dir 'results/pe_depth1_dataset_v1/online/optimized_v1/pilot_one_worker' --worker 'build/pe-cmake/ssp_pe_depth1.exe' --global-wall-cap 30 --workers 1 --stop-after 48 --max-parents 4 --per-r 3 --original-sizes 10,15 --remaining-sizes 4,5,6,7 --parity
python -B 'PI-B&B/scripts/run_pe_depth1.py' smoke --output-dir 'results/pe_depth1_dataset_v1/online/optimized_v1/pilot_censor' --worker 'build/pe-cmake/ssp_pe_depth1.exe' --global-wall-cap 15 --workers 1 --stop-after 4 --max-parents 2 --per-r 2 --original-sizes 10,15 --remaining-sizes 7 --cap-by-r '7=0.000001'
python -B 'PI-B&B/scripts/run_pe_depth1.py' report
```

The native Release suite passed 4/4, including the Task 1 PE and existing PI tests. The PE Python suite passed 13/13. The targeted PI Python suite passed 22, with one historical source-archive test skipped. The PE tests cover baseline trace equality, forced-order isolation, oracle objectives and witness feasibility, feature parity, split and alias exclusions, process death on both sides of a ledger commit, transient Windows replace errors, process-tree cancellation, duplicate commits, resume and the global cutoff. The native worker accepts one JSON request on stdin. Use `mode=collect` with `instance`, `remaining_sizes`, `per_r` and `seconds`, or `mode=evaluate` with `instance`, `candidate_seconds` and `states` rows containing `state_id`, `snapshot` and `seconds`. The worker emits JSONL events. The saved worker requests provide concrete examples.

The reported campaigns were short. The initial pilot covered `r=4–7`. The PI archives and splits were unchanged.

## Follow-up audit

The evaluator now extracts candidate features from the verified restore workspace. Tool-mask intersections and existing remaining-tool counts replace duplicate KTNS reconstruction and per-state tool arrays. Snapshot fields are checked directly, and the worker writes JSONL with a reusable buffer. Enrollment verifies the hash and parses the matrix from the same read, and train-extension screening follows transitive aliases of every frozen original.

The scheduler releases unused batch reservations and retries an unstarted vector once in the same invocation. It records a pending retry if the worker still fails to start it. Controller interruptions stay distinct from native vector time limits. The parent search cap is separate from worker startup allowance. A cold parity timeout is recorded separately from a genuine mismatch between two completed proofs and is excluded from the speedup calculation.

The previous and reviewed Release workers replayed the same 48 saved states, 64 times each, in three alternating A/B rounds. The 3,072 vectors per build in each round matched the archived candidate costs, proof statuses, objectives, witnesses, features, minimizers and teacher choices. Median worker-process wall time fell from 0.747 s to 0.592 s, a 20.8% reduction. Summed feature time fell from 5.875 ms to 1.254 ms. Native search wall time was nearly unchanged at 304 ms versus 298 ms. These are replay measurements on saved states. [A/B benchmark](REVIEW_BENCHMARK.json)

A separate bounded pilot completed 24 of 24 vectors at `r=8–9` in 0.658 charged seconds, with six vectors for each `(n,r)` pair and zero censors. The 204 candidate replays matched the cold implementation. Prepared native replay took 40.8 ms versus 57.4 ms cold for the full sample. Production throughput, `r≥10`, approved real extension cohorts and host power-loss recovery remain unmeasured. [Pilot calibration](review_r8_r9/RUN_REVIEW.md)

The CLI defaults to the worker under `build/pe-depth1`. Existing runs retain the worker hash recorded in their manifests. The audit can read the saved pilot with any build layout. Resuming a saved campaign requires a worker whose hash matches its original manifest. The local workers built during the relocation checks differ from the archived worker hash. No production generation was started during the audit.
