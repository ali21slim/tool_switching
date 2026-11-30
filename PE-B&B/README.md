# PE-B&B

| Plan | Entry points | Tests and results |
| --- | --- | --- |
| 1. Published prefix-extension solver | [C++ API](src/pe_bb.hpp), [solver](src/pe_bb.cpp), [JSON CLI](src/pe_bb_main.cpp) | [Native tests](tests/test_pe_bb.cpp), [implementation report](results/pe_bb_implementation_v1/IMPLEMENTATION_REPORT.md) |
| 2. CPU-optimized Depth-1 collection | [Python controller](scripts/run_pe_depth1.py), [C++ worker](src/pe_depth1_main.cpp), [archive store](scripts/pe_depth1_store.py), [data validation](scripts/pe_depth1_data.py) | [Python tests](tests/test_pe_depth1.py), [pilot archives and report](results/pe_depth1_dataset_v1/online/optimized_v1/IMPLEMENTATION_REPORT.md) |
| 3. Read-only E11 audit | [Audit runner](results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py) | [Audit tests](results/pe_depth1_dataset_v1/e11_audit/test_pe_e11.py), [report and output links](results/pe_depth1_dataset_v1/e11_audit/REPORT.md) |
| 4. Expanded frozen E11 collection | [Expanded runner](scripts/run_pe_depth1_expanded.py) | [Windows, split, and resume tests](tests/test_pe_depth1_expanded.py) |

Run these commands from the repository root. The PE build uses the shared SSP instance and solver library in [PI-B&B](../PI-B%26B/CMakeLists.txt). The collector and audit also use the shared benchmark catalog, frozen PI E11 split, and archive utilities from that project.

```powershell
cmake -S 'PE-B&B' -B build/pe-depth1 -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/pe-depth1
ctest --test-dir build/pe-depth1 --output-on-failure
python -B 'PE-B&B/scripts/run_pe_depth1.py' dry-run
python -B 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py'
```

Install Pillow to regenerate the audit figures. Set `PE_DEPTH1_WORKER` to the built worker's absolute path before running the generator's native integration tests.

```powershell
$env:PE_DEPTH1_WORKER = (Resolve-Path 'build/pe-depth1/ssp_pe_depth1.exe').Path
python -B -m unittest discover -s 'PE-B&B/tests' -p 'test_pe_depth1.py'
python -B -m unittest discover -s 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit'
```

## Expanded training collection

From the repository root, launch the corrected folder-local controller. This replaces the old root-level `scripts/run_pe_depth1_expanded.py` (which is outside this folder). Choose a wall-clock allowance for **each invocation**; setup and shutdown count toward it.

```powershell
python 'PE-B&B/scripts/run_pe_depth1_expanded.py' --hours 15
```

Use `--dry-run` to verify the frozen roster without writing anything. The original `--max-wall-hours` spelling and collection flags remain supported. The default is up to four native workers, subject to the memory limit. `--workers N` overrides it; `--progress-seconds N` controls console progress (default 30 seconds, on stderr).

The launcher calls PI's `tools_env()` before checking CMake or g++, including when reusing an executable. It checks Python-installed CMake, supports `--cmake-generator` and `--cmake-platform`, and selects MinGW Makefiles on Windows when appropriate. If automatic CMake compilation fails and g++ is available, it tries direct GCC Release compilation unless an explicit CMake generator/platform was requested. Build logs are under `_build/`. Use `--worker` for an existing Release executable.

Rerun the same command to resume a compatible campaign automatically; `--resume` remains accepted. An exhausted earlier invocation does not prevent another run. Existing split, quota, reservation, fingerprint, binary and source hash safeguards are retained. An unrelated Git commit alone does not invalidate an otherwise identical worker; original build provenance is retained for the audit. A changed executable or solver source requires a new output directory. An archive with no manifest is not automatically adopted. To revisit censored vectors, add `--retry-censored` and raise the relevant cap. Every new attempt keeps previous attempts in the censor ledger. Back up locally generated results before replacing this folder; merge them back without overwriting committed streams or changing line endings.

The scheduler interleaves family and original-size bands. It discovers up to the applicable quotas in one native traversal for untouched depths in a band. Further discovery uses the committed visit cursor and starts with a one-second search window, doubling after a timed-out page. The replays themselves use the explicit whole-vector caps. The runner is deterministic and uses no random sampling.

| Output | Contents |
| --- | --- |
| `completed_labels.jsonl` | Versioned, verified state vectors. Each row carries the canonical replay ID, expanded state key, snapshot hash, parent and split provenance, incumbent and bounds, frozen order, candidate features and exact costs, all minimizers, gain, and native timing. |
| `censored_labels.jsonl` | Incomplete attempts and available candidate diagnostics. |
| `snapshots.jsonl`, `operations.jsonl`, `invocations.jsonl` | Captures, dispatch history, durable scheduler checkpoints, timing, and attempt provenance. |
| `quarantine.jsonl` | Conflict, duplicate, and validation events. A conflict quarantines every observation of the state key. |
| `commit_ledger.json`, `manifest.json`, `budget.json` | Durable stream byte offsets, frozen input and build provenance, configuration, and cumulative wall charge. |
| `RUN_REVIEW.md`, `source_census.csv`, `parent_depth_coverage.csv`, `summary.json`, `feature_dictionary.md` | Roster decisions, quota outcomes, coverage, timing, and the audited feature definitions. |

Use the verified E11 training union to consume labels across campaigns. The audit reads committed boundaries, checks quarantine decisions, and deduplicates matching payloads across the expanded and pilot archives.

```powershell
python 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py' --expanded-train 'PE-B&B/results/pe_depth1_dataset_v1/online/expanded_train_v1' --output-dir 'PE-B&B/results/pe_depth1_dataset_v1/e11_expanded_train_v1'
```

## Production balanced generation

See [BALANCED_GENERATION.md](BALANCED_GENERATION.md). Run `python "PE-B&B/scripts/run_pe_depth1_balanced.py" --hours 15` from the repository root.
