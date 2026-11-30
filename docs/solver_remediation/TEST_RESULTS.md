# Verification results

## Follow-up evidence

Each maintained native Release configuration passed again on Windows and Ubuntu, with 13 CTest entries per platform. Fresh Ubuntu ASan/UBSan builds targeted the native Depth-1 suite and the standalone public solver contract. The independent oracle rerun agreed on all 350 samples on both platforms. It checked 273,474 PE prefixes, 352,885 eligible dominance swaps and 125 PE teacher/deployment feature matrices on each platform.

| Follow-up check | Evidence |
| --- | --- |
| Windows targeted PI, resource and contract suite | 36 passed, 2 skipped. One skip is the Linux-only FIFO check. [Log](evidence/python-windows-targeted.log) |
| Ubuntu targeted PI, resource and contract suite | 37 passed, 1 skipped. Includes blocking native model open and real aggregate worker pressure. [Log](evidence/python-linux-targeted.log) |
| Latest Ubuntu contract rerun | 38 passed, 1 skipped after rebuilding the last paper and PE teacher changes. The standalone sanitizer and Release router CLI regression invocation passed all 10 tests. [Release](evidence/python-linux-final-contract.log) · [Sanitizer](evidence/linux-sanitized-interfaces.log) |
| Canonical PE Python and E11 tests | 47 passed on Windows and on Ubuntu. [Windows](evidence/python-windows-pe.log) · [Ubuntu](evidence/python-linux-pe.log) |
| Canonical Router Python suite | 55 passed, 3 skipped. Includes corruption rejection before journal repair. [Log](evidence/python-windows-router.log) |
| Timeout regression repeated ten times per platform | All 20 repetitions passed. [Windows](evidence/windows-watchdog-repetitions.log) · [Ubuntu](evidence/linux-watchdog-repetitions.log) |
| Live interruption and resume | Both actual interruption runs recovered five paired proofs. [Preprocessing](evidence/live-router-resume.json) · [Exact PI arm](evidence/live-router-exact-resume.json) |
| Extracted source ZIP preflight | PE roster and Router dry run each reproduced 902 eligible originals. Frozen originals remained 472 train, 102 validation and 100 test. [Log](evidence/extracted-distribution-smoke.log) |

The first-round logs below remain available under `evidence/prior/`. The follow-up did not recreate missing historical experiment fixtures or relax their source locks.

## Environment and commands

Starting revision `9b0d589432cb02e12d0d9f0d652c57b66c42feae`. Windows on ARM used Python 3.13, MSYS2 UCRT64 GCC 16.2.0, CMake 4.4.5 and Ninja. The Python test environment used pytest 9.2.0, psutil 7.2.2 and Pillow 13.0.0. Ubuntu WSL on aarch64 used GCC 15.2.0, CMake 4.2.3, Unix Makefiles and Python 3.14.4.

Windows Release steps from the repository root. The configuration loop ran against `PI-B&B`, the three PE directories and the three router directories, with independent build destinations.

```powershell
$bin = (Resolve-Path .tools/students-venv/Scripts).Path
$env:Path = "$bin;$env:Path"
cmake -S $project -B $dest -G Ninja "-DCMAKE_MAKE_PROGRAM=$bin/ninja.exe" -DCMAKE_CXX_COMPILER=g++ -DCMAKE_BUILD_TYPE=Release
cmake --build $dest --parallel 3
ctest --test-dir $dest --output-on-failure
```

Linux Release equivalents.

```bash
cmake -S "$project" -B "$dest" -G 'Unix Makefiles' -DCMAKE_BUILD_TYPE=Release
cmake --build "$dest" --parallel 4
ctest --test-dir "$dest" --output-on-failure
```

Release used the generated `-O3 -DNDEBUG` settings. Existing core targets add `-Wall -Wextra -Wpedantic`. The Windows Debug build used `-DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_FLAGS=-D_GLIBCXX_ASSERTIONS` for `ssp_paper`, `ssp_depth1_tests` and `ssp_pe_tests`.

The targeted Linux sanitizer check used the following commands. The worker paths for unsanitized CLI tests were set to their separate Linux Release binaries.

```bash
cmake -S 'PI-B&B' -B "$target" -G 'Unix Makefiles' -DCMAKE_BUILD_TYPE=Debug \
  '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer -D_GLIBCXX_ASSERTIONS'
cmake --build "$target" --parallel 3 --target ssp_paper ssp_depth1_tests
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 \
  ctest --test-dir "$target" --output-on-failure -R '^ssp_depth1_tests$'
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 SSP_REMEDIATION_PAPER="$target/ssp_paper" \
  python3 -B -m unittest discover -s 'PI-B&B/tests' -p test_solver_remediation.py
```

Python collected each project separately because the historical variants reuse module and test filenames.

```powershell
python -B -m pytest -p no:cacheprovider -q 'PI-B&B/tests'
python -B -m pytest -p no:cacheprovider -q 'PI-B&B/tests/test_solver_remediation.py' 'PI-B&B/tests/test_pi_depth1_targeted_11_13.py'
python -B -m pytest -p no:cacheprovider -q "$project/tests" "$project/results/pe_depth1_dataset_v1/e11_audit/test_pe_e11.py"
python -B -m pytest -p no:cacheprovider -q "$project/tests"
```

`SSP_REMEDIATION_PAPER`, `SSP_REMEDIATION_ROUTER`, `SSP_TARGETED_TEST_WORKER` and `PE_DEPTH1_WORKER` pointed to the corresponding fresh Release binaries. The legacy PI and router tests also used the binaries in the executable locations they expect. PE help invocations used `python -B <entrypoint> --help` for collectors, balanced/expanded generation, verification and E11 audit wherever shipped. Source syntax verification used Python `compile()` on the tree without writing bytecode.

## Native results

| Configuration | Windows Release | Ubuntu Release |
| --- | ---: | ---: |
| PI with integrated PE | 4/4 | 4/4 |
| Optimized PE standalone | 1/1 | 1/1 |
| PE fixed standalone | 1/1 | 1/1 |
| PE fixxed standalone | 1/1 | 1/1 |
| Canonical router | 2/2 | 2/2 |
| Router fixed | 2/2 | 2/2 |
| Router fixxed | 2/2 | 2/2 |

The first Windows Ninja router build failed to link because `cmd.exe` interpreted the ampersand in the PI object path. Ninja response-file linking fixed the failure. A preliminary test with a literal 1 ms cap was timing-sensitive on Windows. The regression now checks the incumbent against its declared cap and separately checks expiration using an already-expired parent origin.

Windows Debug passed two targeted native suites and six CLI or checkpoint tests. The MinGW sanitizer probe could not link `libasan` and `libubsan`. Ubuntu ASan/UBSan passed the native Depth-1 suite and six standalone/checkpoint regressions. The two router CLI tests were skipped in the sanitizer invocation and passed in the Ubuntu Release invocation, which passed all eight tests.

## Python results

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| PI full suite | 151 | 14 | 8 |
| PI contract, checkpoint and targeted worker subset | 32 | 0 | 1 |
| PE canonical and archived E11 unit tests | 47 | 0 | 0 |
| PE fixed and archived E11 unit tests | 46 | 0 | 0 |
| PE fixxed and archived E11 unit tests | 51 | 1 | 0 |
| Router canonical | 54 | 0 | 3 |
| Router fixed | 45 | 0 | 3 |
| Router fixxed | 52 | 0 | 3 |

The PI failures depend on unavailable experiment selections, historical incumbent files, phase-1/phase-2 artifacts, the A1 manifest and nonmemoized checks, or pinned graph source locks. The PE fixxed failing test checks a historical expanded PE archive against native source hashes. All six expected source digests match CRLF bytes from the starting Git revision, including the three changed native or shared files. A separate read-only verification used those exact source files in an isolated directory and passed on 6,660 original rows, with 4,444 eligible rows and 226 target rows. The current-source failure and original-source verification both preserve the provenance gate.

## Independent correctness and miniature workflows

- In 350 seeded randomized instances, the full-magazine-state DP agreed with optimized PE, paper PI, paper C-B&B and both native router exact arms. Returned witnesses were checked independently. The legacy native suite also ran its separate 100 exhaustive solver comparisons and 300 seeded KTNS cases.
- The optimized PE oracle checked 273,474 prefixes and 352,885 eligible dominance swaps on the randomized instances. Sampled PI L1, L2, L3 and combined bounds were checked against the best permutation containing each sampled prefix as a subsequence. The 125 sampled active PE feature matrices agreed between optimized PE teacher state and router deployment state.
- A fixture with declared but unused tools returned zero switches with the paper tool set `{2,4,5}`. Its full-universe schedule fills the same free position with tool 0. The regression suite checks objective agreement and full-universe schedule agreement across sampled prefixes.
- The fabricated `U=0` request for three disjoint jobs originally returned a proven objective of zero. It now returns `INVALID`. A full PI prefix with objective 2 and global optimum 1 originally returned `proven_optimal=true`. It now carries `SUBTREE_OPTIMAL` with global proof false.
- The PI fixture ran discovery, checkpoint resume and exact legacy/optimized candidate-vector parity. Immediate timeout and zero entry budget yielded only censored results. Tests exercised worker cleanup, incomplete append recovery and failed atomic commit recovery.
- The PE fixture ran native collection, evaluation, independent verification and report generation. All 12 applicable PE help invocations exited successfully.
- Standalone learned PI and optimized PE both matched independent Python feature matrices and linear predictions. Both native solvers scored decisions and returned witnesses with DP-verified objective 2.
- Canonical router tests ran validated native preprocessing and exact replays, published and learned PI/PE, explicit fallback on overflowing model inference, readiness stop and continuation, approved training extension checks and simulated controller interruption/resume. The automatic builder reused an unchanged worker and rebuilt after separate PI and PE header changes in a disposable source copy. The real registry dry run found 902 selectable originals and exited without creating the requested campaign directory.
- The PI history verifier independently checked 858 complete rows and emitted normalized, Git-attested data. It reported the four missing journals and left the original campaign unusable for resume.

Raw evidence is under `build/remediation/`, including `acceptance-*.log`, `linux-*.log`, `python-*-acceptance*.log`, `oracle.csv`, `worker-invalidation.log`, `forged-fixed.json` and the residual and checkpoint JSON reports. The [requirements matrix](REQUIREMENTS_MATRIX.md) separates verified coverage from open work.
