# Independent enriched HGS and C-B&B Router

**FULL_PUBLISHED_CBB: YES at the published-algorithm level.** Task 1 is complete under the documented choices for unspecified details. The project uses the approved raw IGA matrix for 0-blocks, a project stopping rule, and a verified first candidate evaluated inside the short PE budget. Author-executable, node-by-node and runtime parity remain unverified. Task 1 did not produce any paired training labels.

## Implementation

- `native/enriched_hgs.hpp` implements the independent HGS. `native/cbb.hpp` and `native/main.cpp` orchestrate the two exact solvers, PI-H, enriched HGS and the preprocessing boundary. `run_cbb.py` builds the worker for the synthetic smoke test, enforces the outer wall deadline, authenticates training originals and exposes the snapshot and forced-route APIs.
- The only PI code change is an optional trace output on `PI-B&B/src/paper_ssp/core.hpp::Model::iga`. Existing scalar calls, branching, models and datasets retain their behavior. The trace is moved out of the IGA calculation while its unused slots remain empty. HGS evaluates every new permutation with IGA and uses the exact scalar for the primary objective. It computes the secondary score from bounded zero runs in that same raw trace, summing square roots by run length. Independent KTNS checks apply to tests and the HGS boundary witnesses. [Mecler et al., Section 3](https://arxiv.org/html/1910.10021#S3) · [Qiu et al., IGA and ToFullMag](https://pubsonline.informs.org/doi/10.1287/ijoc.2023.0474)
- HGS starts with the verified PI-H incumbent and 19 independently shuffled, locally educated permutations. It uses seeded binary tournaments, circular OX, and sequential randomized first-improvement 2-opt, relocate and swap. Each neighborhood is exhausted on its own exit. A later neighborhood can reopen improving moves in an earlier one.
- Defaults are seed 42, population 20, offspring batch 40, 10 protected quality elites and 3 nearest neighbors. The stopping rule is 20n consecutive offspring without lexicographic improvement. Each value is configurable through the CLI. OX scans cyclically after the second cut. Diversity counts undirected adjacent broken pairs, treating reversals as the same edge signature. Quality ties use permutation then insertion serial, diversity ties use quality order, and fitness ties prefer quality. Each surviving batch shrinks from 60 to 20, preferring deletion of a worse clone among non-elites. The global best is kept independently. `std::mt19937` reproduces decisions under the same toolchain, seed and completed work budget. [Mecler et al., Sections 3.2–3.3 and 4.2](https://arxiv.org/html/1910.10021)
- CPU work is reduced by memoizing up to 50,000 permutation scores, looking up precomputed square roots, maintaining a pairwise distance matrix across survivor removals, and using integer fitness comparisons. The release build uses GCC 14.2.0 with `-O3` on this Windows Intel Core i7-1255U host.
- Algorithm 2 starts with `L3(empty)` and an infinite UB. PE and PI-H get the same configured short cap of 0.001 s by default. After a PI-H timeout, HGS receives the best verified preprocessing witness and may only lower UB. Equal primary scores preserve the existing incumbent. The controller alone can close the gap by comparing that UB to an existing certified LB. Stage checks are cooperative and one bound calculation can outlast a 1 ms interval. The final stage additionally has an external process cap. The CLI's 60 s total default includes imports, input authentication, native startup, staging and reporting. The final phase default is 1 s. The synthetic smoke test has a separate 8 s execution budget after compilation. [Locatelli et al., Algorithm 2 and Section 8](https://arxiv.org/html/2609.03219#S7)

## Correctness checks

| Check | Result |
| --- | --- |
| CMake Release and CTest | Two native targets passed. Coverage includes 864 IGA/KTNS fixed-sequence comparisons, coverage/capacity of every raw IGA column, independent full magazine transitions, hand-computed 0-blocks, OX, all three move operators, clone handling, elite preservation, full survivor batch, and fixed-seed HGS reproducibility. |
| `python -B -m unittest discover -s router/tests -p test_router.py -v` | Nine Router tests passed. Both forced exact routes agreed with the independent permutation and magazine-state oracle on every replay fixture. Reversing their order preserved each route's result and node count. The suite also covers strict projection, eligibility, threshold boundaries, timed PE provenance, cap handling and forbidden replay of a preprocessing proof. |
| Existing `test_paper_ssp.py` and `test_pi_depth1_students_v1.py` | Twelve tests passed with Python 3.11 and a fresh Release build of the standalone paper CLI. This included 30 pre-existing standalone PI/PE objective fixtures and frozen student interfaces. |
| Synthetic smoke | PE proved objective 2 during preprocessing. The seeded HGS test improved its verified UB from 6 to 3 with all 20 population members initialized. |
| Windows CLI snapshot round-trip | The initial Catanzaro diagnostic wrote a valid `ROUTE_ELIGIBLE` snapshot. A separate forced PE process retained its input witness and hash, then timed out with LB 21 and UB 26. The snapshot file stayed byte-for-byte identical. |

## Published settings and Windows validation

Section 7 specifies IGA evaluation and insertion of the incumbent from PI-H into the initial HGS population. It leaves the auxiliary matrix convention, HGS stopping count and seed unspecified. This implementation retains the raw IGA matrix for the original 0-block formula, stops after `20n` consecutive non-improving offspring, and freezes seed 42 with the original HGS population parameters `20/40/10/3`. [C-B&B Section 7](https://arxiv.org/html/2609.03219#S7) · [Original HGS Sections 3 and 4.2](https://arxiv.org/html/1910.10021)

Section 8 specifies 1 ms for each preliminary stage in the reported calibration. That value stays in effect. Section 5 supplies input order when PE has no incumbent. The convention is to evaluate the full input-order permutation as PE's first feasible candidate after entering the timed stage with infinite UB. It is accepted only if IGA finishes before the cutoff, then independently checked by KTNS. This adds no bound. PI-H receives the best PE witness, and any improved PI-H witness becomes the HGS seed. The stage timer remains cooperative at node and bound-entry checks. [C-B&B Sections 5, 7 and 8](https://arxiv.org/html/2609.03219)

| Original ID | PE first candidate ms | HGS seed UB | Routed UB | Certified LB | Exact route and outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Catanzaro__Tabela1__datB2 | 0.0856 | 38 | 26 | 21 | PI, timeout |
| Crama__Tabela1__s2n001 | 0.0790 | 32 | 22 | 15 | PI, timeout |
| Yanasse__Tabela3__L1-2 | 0.0608 | 24 | 15 | 10 | PI, timeout |

Both short stages used `t_max=0.001` and timed out on all three cases. HGS completed on all three with the incumbent available from PI-H and did not contribute a lower bound. The final diagnostic cap was 0.75 s per case. The intervals in the table are the retained certified bounds and feasible incumbents, rather than proof objectives.

The refreshed Release CTest run passed both native targets. Nine Router tests passed. The calibrated synthetic smoke passed with the paper-parameter gate enabled, and a 5 ms override was rejected by that gate. Results report `published_fidelity=true` for the calibrated spec and `author_parity_verified=false` separately. Replays use schema v2 so earlier snapshot provenance cannot be mistaken for the calibrated reproduction.

The native stage test exercises a safely exhausted PI-H proof, the Section 6.3 non-exact example and the rule against promoting its LB. An HGS proof-boundary fixture checks strictly improving and tied incumbents with unchanged LB.

## Initial short training-only pilot

The read-only registry authenticated 305 eligible E11 TRAIN originals. I selected the first canonical 15-job ID from each of Catanzaro, Crama and Yanasse among these originals. On this host neither default 1 ms stage returned a feasible sequence for these three inputs. All three returned `NO_VERIFIED_PREPROCESS_INCUMBENT`, so HGS had no seed and no route was emitted. Repeating at 5 ms yielded a verified starting witness in each case. The HGS-only pilot then reused the same witness across seeds 42 and 43, with up to 4 seconds per native invocation. No reserved data or router labels were used.

| Original ID | Seed | Initial UB | Best UB | Improvement | HGS wall s | Offspring | IGA calls | Local evaluations | Best 0-block score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Catanzaro__Tabela1__datB2 | 42 | 35 | 26 | 9 | 1.660 | 300 | 46,841 | 176,297 | 22.528364 |
| Catanzaro__Tabela1__datB2 | 43 | 35 | 26 | 9 | 1.932 | 300 | 50,857 | 180,782 | 22.528364 |
| Crama__Tabela1__s2n001 | 42 | 30 | 22 | 8 | 2.572 | 300 | 74,461 | 185,932 | 14.745413 |
| Crama__Tabela1__s2n001 | 43 | 30 | 22 | 8 | 2.851 | 317 | 86,217 | 198,941 | 14.745413 |
| Yanasse__Tabela3__L1-2 | 42 | 22 | 15 | 7 | 3.516 | 319 | 146,719 | 206,154 | 9.417609 |
| Yanasse__Tabela3__L1-2 | 43 | 22 | 15 | 7 | 3.153 | 329 | 131,909 | 213,940 | 9.417609 |

All six generated a full batch of 60 and reduced it to 20. Across the runs, single-thread component wall measurements were 14.33 s IGA, 0.52 s 0-blocks, 15.54 s local search inclusive, 0.0017 s crossover, 0.10 s diversity and 0.040 s survivor selection inclusive. The inclusive measures overlap their component timers. IGA represented approximately 91% of the measured 15.68 s HGS wall total.

With the 5 ms caps in the integrated pipeline, HGS received the actual PI-H incumbent on all three cases. The selector routed all three to PI. The 0.75 s exact phase timed out in all three, preserving each interval below. The opposite forced PE replay also timed out at 0.25 s with the same input witness. Total times below begin after loading the shared immutable registry for the three-case pilot.

| Original ID | Preprocessing s | Total s | Certified LB | Best UB | Route | Exact status |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Catanzaro__Tabela1__datB2 | 1.656 | 2.406 | 21 | 26 | PI | TIME_LIMIT |
| Crama__Tabela1__s2n001 | 2.281 | 3.047 | 15 | 22 | PI | TIME_LIMIT |
| Yanasse__Tabela3__L1-2 | 3.422 | 4.187 | 10 | 15 | PI | TIME_LIMIT |

The corresponding shapes in the original HGS paper have aggregate objective and CPU results of 20.50 and 0.88 s for Catanzaro datB, 20.60 and 0.93 s for Crama C2, and 16.60 and 0.71 s for Yanasse C. These are subgroup averages over multiple instances and runs. The local table reports individual solutions under two fixed seeds, the enriched initialization, a raw IGA auxiliary objective and a different stopping criterion and CPU. C-B&B Section 8.3 separately reports ten exact proofs for the Yanasse (15,15,5) group, including nine `PI` and one `PE` final routes. Our single capped Yanasse sample yielded a feasible incumbent only. Per-instance published parity, speed ratios and route-distribution parity cannot be inferred from these observations. [Mecler et al., Tables 12, 15 and 16](https://arxiv.org/html/1910.10021#S4) · [Locatelli et al., Table 2](https://arxiv.org/html/2609.03219#S8.SS3)

The snapshot structure and the exact fresh-process replay contract are in [POST_PREPROCESS_SCHEMA.md](POST_PREPROCESS_SCHEMA.md). The initial component audit and final gate are in [PAPER_FIDELITY_MATRIX.md](PAPER_FIDELITY_MATRIX.md). The smoke test builds from the repository root with Python, psutil, CMake and a C++17 toolchain available.

```powershell
python -B router/run_cbb.py smoke --require-published-fidelity
```

# Task 2 — Paired exact-runtime labels

`run_paired_labels.py` audits original eligibility before native work, preprocesses each original once and alternates PI-first and PE-first order across preprocessing priorities. Both exact arms use independent one-thread processes and the same snapshot, witness, UB, valid LB, memory limit and wall cap. `paired_metrics.py` computes 51 snapshot-only features and censoring-aware targets. `paired_journal.py` commits preprocessing and exact arms individually. The second arm and the completed pair share one commit. `feature_schema.json` and `router_example_schema.json` describe the feature projection and the versioned pair record. The native worker reports per-thread CPU and initial witness and bound metadata.

## Commands and evidence

On a fresh checkout, install dependencies with `python -m pip install -r 'PI-B&B/requirements.txt'`. With a C++17 compiler available, `python -B router/run_cbb.py smoke --require-published-fidelity` builds and checks the default Release worker. The paired pilot reuses that worker or a native executable selected with `--worker`.

```powershell
cmake --build router/build --config Release --parallel 2
ctest --test-dir router/build -C Release --output-on-failure
python -B -m unittest discover -s router/tests -p 'test_*.py' -v
python -B router/run_paired_labels.py dry-run --global-budget-seconds 60 --sizes 8 10 15
python -B router/run_paired_labels.py pilot --global-budget-seconds 120 --preprocess-cap-seconds 6 --solver-cap-seconds 0.5 --max-originals 6 --max-pairs 4 --sizes 8 10 15 --workers 1
python -B router/run_paired_labels.py report --output-dir router/results/cbb_router_dataset_v1/online/pilot_v1
python -B router/run_paired_labels.py resume --output-dir router/results/cbb_router_dataset_v1/online/pilot_v1
```

The run used the Windows AMD64 Release worker, GCC 14.2.0, Python 3.8.10, 8 GiB worker memory, one worker, seed 42, the published 1 ms short-stage limit and Δ=4. The published-specification fidelity gate passed. Author-executable parity remains unverified. The native worker SHA-256 was `656203c77fcc55806eb41456a6976f1a0343f54030b8776e01d94c66c45a4072`. The specification SHA-256 was `b7a800d66fb746c11836c941e964caa6d2ee525b941a0e4c2566fefd9ceae82e`. The full source and frozen registry hashes are in the run's `training_provenance.json`.

The dry run found 290 selectable originals for 8, 10 and 15 jobs without native search. It excluded 531 evaluation originals or aliases, logged 734 without TRAIN approval and filtered 175 by size. A frozen E11 TRAIN original retains its assignment when only the generic catalog split disagrees. Explicit holds, frozen E11 validation and test, and cross-size reservations take precedence across aliases. No approved extension was supplied for this pilot. The audit preserves family, size and normalized parser provenance and logs deterministic sampling priority in `candidate_originals.csv`. It cannot forecast routes or gap buckets from catalog metadata alone.

## Pilot results

| Original | Jobs | Published gap | Preprocessing outcome | Published route | PI / PE |
| --- | ---: | ---: | --- | --- | --- |
| Catanzaro__Tabela2__datB10 | 15 | 3 | UB 15, LB 12 | PE | TIME_LIMIT / TIME_LIMIT |
| Crama__Tabela1__s2n005 | 15 | 6 | UB 20, LB 14 | PI | TIME_LIMIT / TIME_LIMIT |
| Yanasse__Tabela3__L2-10 | 15 | 0 | Proven at HGS, objective 5 | — | — |
| Catanzaro__Tabela4__datA9 | 10 | 0 | Proven at HGS, objective 3 | — | — |
| Crama__Tabela2__s1n001 | 10 | 0 | Proven at HGS, objective 5 | — | — |
| Yanasse__Tabela5__L3-2 | 10 | 0 | Proven at HGS, objective 4 | — | — |

Preprocessing proved four of six originals against certified bounds. Both exact arms timed out on each of the other two, for two valid double-censored observations and zero usable solver preferences. There were zero unusable pairs. All four arms reached the external watchdog without native partial search telemetry. Their observed watchdog wall times ranged from 0.502 to 0.513 s with OS polling and shutdown, and each charge was 0.500 s. All four `T` fields were null. The two observed cap regrets were zero because both arms took the full cap.

The campaign stopped at the six-original limit after 11.310 s against a cumulative 120 s budget. The two pairs averaged 3.018 s of collection service time including one preprocessing call and two exact subprocesses. The sequential campaign reported 636.6 complete observations per hour and zero both-proven pairs per hour. This short pilot includes censored work and startup. Its observed rate does not forecast scaled generation. The preprocessor took 7.277 s, exact arms 2.025 s, features 0.001 s, and the remaining setup and scheduling time was 2.007 s. Output is under `router/results/cbb_router_dataset_v1/online/pilot_v1/`.

## Validation and operating notes

- Both CTest targets and 21 Router Python tests passed. These covered true Windows sharing violations and retry exhaustion, writer contention, failures around append and ledger replacement, discarded partial lines, resumed budget, an exact arm resumed without replaying the committed arm or preprocessing, and proof equality in both execution orders against an independent oracle.
- An additional 27 PI/PE and registry tests passed using `test_paper_ssp` with `router/build/pi-regression/ssp_paper.exe`, `test_pi_depth1_students_v1`, `test_pi_depth1_cross_size_2h_v1` and `test_pi_depth1_balanced_15h_v1.BalancedTests`. The cross-size suite exercised external watchdog cleanup of a child and its descendant. Both native pilot pairs validated against JSON Schema Draft 2020-12. `report` and a completed `resume` preserved all data and report hashes.
- After integrating GitHub's PE-B&B commit, `ctest --test-dir router/build/pi-regression -C Release --output-on-failure` passed all four PI and PE CTest targets, including the new `ssp_pe_tests`.
- For a proof, `T` is the measured subprocess wall time through exit observation, including request writing, launch and native execution. A timeout stores null `T`, the observed watchdog or native termination timing, and a charge of `C`. The native guard aims to leave up to 20 ms within the shared watchdog cap for result publication. Short-cap comparisons use that same guard for each arm. Timings from a single run include scheduling and machine noise. A double timeout has an unknown winner. An error or a disagreement in proved objectives makes a pair unusable. End-to-end charges add preprocessing for each hypothetical route, and collection cost counts preprocessing once.
- Wall budget includes audit, failed attempts, teardown and report generation. `label_commit.json` is authoritative for committed offsets and cumulative budget. An interrupted invocation conservatively debits the last outstanding reservation. Offline downtime is excluded. `budget.json` is written just before the final ledger commit. Multiple-worker timing is diagnostic because of shared hardware contention. V1 allows one observation per original fingerprint and specification. Repeated timing needs a separate versioned protocol.
- `--approved-train-extension FILE` accepts an authentic frozen evidence map and an `originals` or `train_extension` array using the PI registry's `manifest_parent` format. An explicit reservation manifest takes `original_ids` and `fingerprints` arrays and may be supplied more than once. The controller writes only to a dedicated Router output directory.
- The bounded pilot establishes behavior for censored and preprocessing-proven cases on real inputs. Proof preferences and ordering were exercised by tests. Production allocation and timing protocol remain pending the Router oracle audit. No model was trained.
