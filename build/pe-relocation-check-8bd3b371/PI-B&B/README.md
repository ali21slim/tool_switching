# Exact single-machine SSP, stage 1

Experiment A adds completion ablations and deterministic multistart controls.
Its contract is `CODEX_SSP_EXPERIMENT_A_GRAPH_VS_MULTISTART_ABLATIONS.md`.
With Python 3.11+, CMake and the C++17 compiler on PATH, run
`python scripts/run_initializer_experiment_A.py` for audit, checks, the fixed
48-by-11 initializer-only campaign, reporting and safe resume. New artifacts
are in `results/initializer_experiment_A/`. Prior V1 artifacts remain untouched.

The initializer-only comparison is specified in
`Codex_Magazine_Aware_Shortest_Path_Plan.md`. Build `ssp_initializer` with the
commands below, then run `python scripts/run_initializer_campaign.py` using
Python 3.11+. The runner verifies the fixed 48 training inputs, runs checks,
and sequentially measures baseline, Dijkstra, A*, and hybrid initializers.
It never invokes the exact solver on campaign instances. Results and the
detailed report are saved in `results/initializer_campaign_v1/`; repeating
the command resumes matching saved attempts. The searches are bounded
heuristics with no optimality guarantee. On equal candidate cost, the first
discovery and its source are retained. Terminal selections are deduplicated
without replacing overlapping prefixes, so fewer than eight may be evaluated.

C++17 implements deterministic PI-style insertion branch-and-bound with `baseline`,
`tsb`, and `mlsb` job selection. Python 3.11+ standard-library scripts acquire,
normalize, catalog, and audit the classical SSP benchmarks. No ML training or
training-label generation is included.

## Objective and algorithms

Minimize tool insertions **after the initial free magazine loading**. The initial
magazine can contain up to `c` tools for free; retained tools and tool removals
have zero cost. Every job's required tools must fit in the magazine. Empty
requirements and repeated jobs are preserved. Job/tool IDs are zero-based.

KTNS uses future-use eviction, deterministic tool-ID ties, and supports full
permutations or distinct-job subsequences. Initial loading selects the `c` tools
with earliest first use. Each later missing required tool costs one insertion;
eviction never removes a tool required by the current job.

The common incumbent appends the job minimizing the partial KTNS cost, then
accepts at most three first-improving relocations. Each DFS decision chooses one
remaining job and explores **every** insertion position in ascending order.
The only pruning bound is
`max(KTNS(partial_order), max(0, distinct_required_tools - c))`; its proof is in
`src/bounds.cpp`. This implements the specified exact insertion baseline and
does not reproduce Locatelli–Côté–Coelho's complete C-B&B algorithm.

- `baseline`: largest requirement cardinality, then smallest job ID.
- `tsb`: the specified multiway self-similar tree recurrence, evaluated using
  log-space dynamic programming. Artificial gains of at least one affect only
  this branching score. This is an adaptation of tree-model principles, not
  SCIP's binary SVTS formula.
- `mlsb`: rank all first-level jobs by TSB; retain exactly the first `min(3,r)`;
  choose second-level jobs by TSB; minimize the specified live depth-two count,
  residual-gap sum, live depth-one count, first-level TSB score, and job ID tuple.
  Complete permutations are terminal in lookahead. This is the specified
  selective two-level policy, not SCIP's complete MIP lookahead implementation.

Both experts freeze the incumbent during each decision. Ordered-state bounds
are reused within that decision, including overlap between tentative paths;
there is no cross-decision/search cache or subset-state memoization. Actual
child-bound evaluations alone count as expert probes. A single remaining job
requires no expert simulation. All modes share the same incumbent construction,
KTNS evaluator, admissible bounds, pruning rule, and insertion children.

## Build and tests

Requirements: a C++17 compiler, CMake 3.16+, git, and Python 3.11+. No external
C++ libraries or Python packages are required.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
ctest --test-dir build --output-on-failure
python3 -m unittest discover -s tests -p 'test_*.py'
```

For a multi-configuration CMake generator, build/test with `--config Release`
and `-C Release`, and use its `build/Release/ssp_solver` executable path.

The Windows verification here used GCC 14.2.0, CMake 3.29.5, and Python 3.12.14,
with the `MinGW Makefiles` generator. In this workstation's PowerShell session:

```powershell
$env:Path = 'C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin;C:\msys64\ucrt64\bin;' + $env:Path
$sspPython = 'C:\Users\aliab\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
cmake -S . -B build -G 'MinGW Makefiles' -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
ctest --test-dir build --output-on-failure
& $sspPython -m unittest discover -s tests -p 'test_*.py'
```

`ssp_tests` uses throwing checks, so checks remain active in Release builds:

- 300 seeded random KTNS cases, plus random subsequences, compared against an
  independent exhaustive magazine-state DP (`m <= 6`).
- At least 100 seeded valid instances (`n <= 7`, `m <= 6`), enumerating every
  complete permutation with the independent DP and checking all three solvers.
- 500 partial-order bound checks against all order-preserving completions.
- Exactly `n!` unique leaves with pruning disabled for every `n=1..6` and policy.
- 100 independent integer-recurrence comparisons of expert decisions, MLSB
  tuples, local bound reuse, and unique expert-probe counts.
- Required fixed fixtures and edge cases; malformed input; feasible incumbents
  on time/node limits; root optimality with all DFS counters zero; disjoint
  leaf/prune/decision accounting. RNG seed: `20261030`.

Python's nine tests cover canonical round trips and invalid inputs, raw header
and matrix orientation, deterministic splits, collisions, checkout integrity,
locked-commit restoration, CLI JSON/error codes, and full data coverage. The
full dataset test runs fetch/prepare/audit **twice** and verifies hashes and
timestamps are unchanged. Dataset and CLI integration tests explicitly skip
when their acquired data or built executable is absent; both ran here without
skips. Acquire data before running the complete acceptance suite.

## Benchmark acquisition and provenance

```sh
python3 scripts/fetch_benchmarks.py
python3 scripts/prepare_benchmarks.py
python3 scripts/audit_benchmarks.py
```

The scripts locate our repository from their own file paths. On the workstation
above, replace `python3` with `& $sspPython` in PowerShell. They never edit README.

Source: <https://github.com/jordanamecler/HGS-SSP.git>, `Instances/` only.
The acquisition used for the results below is:

```json
{
  "upstream_url": "https://github.com/jordanamecler/HGS-SSP.git",
  "commit": "075705c5463c26a48a8f812153aad747fe15ce6b",
  "retrieved_utc": "2026-10-30T19:48:29.807072+00:00"
}
```

This metadata is stored in generated `data/source.lock.json`. Preserve it to
reproduce this revision: if the raw checkout is absent and this lock exists,
fetch restores exactly the locked commit. With neither checkout nor lock,
the first invocation shallow-clones upstream and records the acquired revision.
To reproduce these results in a fresh project checkout, restore the lock above
at `data/source.lock.json` before acquisition.

Every invocation checks HEAD, the exact origin URL, and tracked, staged,
untracked, and ignored changes under `Instances/`. It rejects discrepancies
without resetting, cleaning, overwriting user edits, or silently changing the
pin. Changes outside `Instances/` do not invalidate the data. Network/git
failures exit nonzero with the failed command and its error.

Parsing follows `Parameters.cpp`, `Parameters::readFile()`, and `Parameters.h`
from that revision: Yanasse's first line is `n m c`; the other three families
put these values on three lines. In every family the next `m` raw rows are tools,
each with `n` job entries (`lines[i][j]` in the upstream reader). Normalization
preserves index order and writes `n` job rows with `m` tool columns.

The only metadata exclusion is
`data/raw/hgs_ssp/Instances/Crama/LINK.txt`. It is directory documentation
containing only the original source URL
`http://www.econ.kuleuven.ac.be/public/NDBAE03/instancesIJFMS.htm`, not a matrix.
Upstream `getFiles()` selects instance prefixes within the chosen directory;
its README example uses `Instances/Crama/Tabela1` and prefix `s1n001`.
The exact exclusion is reported and its link contents verified on each run.
No failed instance parse is skipped.

| Family | Instance records |
| --- | ---: |
| Yanasse | 1,350 |
| Crama | 160 |
| Catanzaro | 160 |
| Mecler | 60 |
| Total | 1,730 |

These are discovered counts, not hard-coded expectations. All 1,730 are in
`data/catalog.csv`. The split counts are train **1,204**, validation **162**,
test **364**. There are six duplicate canonical-content groups, each containing
two source records; all records are preserved and each group stays in one split.

Normalized files use `SSP1`, a line `n m c`, and exactly `n` binary rows of width
`m`, with LF line endings and a final newline. Raw and canonical SHA-256 hashes
are cataloged. Splits use the first 16 hex digits of the canonical hash modulo
10: 0–6 train, 7 validation, 8–9 test. Catalog paths are repository-relative
POSIX paths. Instance IDs use the family plus the extension-free path relative
to the family directory, replacing separators with `__`. Path/ID collisions
fail explicitly. Audit verifies full source coverage, every normalized file,
source and canonical hashes, dimensions, feasibility, mappings, and splits.

The frozen catalog, normalized instances and published experiment inputs are tracked.
Git ignores the upstream checkout, local provenance lock, builds and new results.
No upstream solver code is linked or vendored into our solver, and its heuristic is
never used as an optimality oracle.

## Run the solver

Three verified catalog paths and policies:

```sh
./build/ssp_solver --instance data/normalized/Yanasse/Tabela1/L1-1.ssp --policy baseline --time-limit-s 60 --node-limit 0
./build/ssp_solver --instance data/normalized/Crama/Tabela1/s1n001.ssp --policy tsb --time-limit-s 60 --node-limit 0
./build/ssp_solver --instance data/normalized/Catanzaro/Tabela1/datA1.ssp --policy mlsb --time-limit-s 60 --node-limit 0
```

`--help` prints usage. Normal solver invocations write exactly one JSON object
to stdout. Success/limit records contain, in order: `instance`, `policy`,
`status`, `objective`, `permutation`, `search_nodes`, `search_leaves`,
`bound_prunes`, `expert_probe_nodes`, `branch_decisions`, `elapsed_ms`.
Errors emit `status`, `error`, and `instance`.

| Status | Exit code | Meaning |
| --- | ---: | --- |
| OPTIMAL | 0 | Exact proof completed, including an immediate root-bound proof |
| TIME_LIMIT | 2 | Feasible incumbent; optimality uncertified |
| NODE_LIMIT | 3 | Feasible incumbent; optimality uncertified |
| INVALID_INPUT | 4 | Invalid instance or command-line input |
| ERROR | 5 | Other execution error |

Default time limit is 60 seconds; default node limit is zero. Zero means
unlimited for either limit. At DFS entry, time is checked first, then the node
limit, before incrementing `search_nodes`. A limit of `N` permits at most `N`
entered DFS states. Complete permutations are evaluated and counted as leaves
before any bound pruning, never as bound prunes. Nonterminal entered states
either prune or make a branching decision. Expert probes are separate from DFS
nodes and do not consume the node budget. An initial root-bound proof returns
with all DFS/probe counters zero. `elapsed_ms` includes incumbent construction
and expert overhead, measured with a steady clock.

## Smoke results

For each family, sort its catalog records by
`(n_jobs, n_tools, capacity, normalized_path)` and select the first. This selected:

| Family | Representative | n | m | c |
| --- | --- | ---: | ---: | ---: |
| Yanasse | `data/normalized/Yanasse/Tabela1/L1-1.ssp` | 8 | 15 | 5 |
| Crama | `data/normalized/Crama/Tabela1/s1n001.ssp` | 10 | 10 | 4 |
| Catanzaro | `data/normalized/Catanzaro/Tabela1/datA1.ssp` | 10 | 10 | 4 |
| Mecler | `data/normalized/Mecler/Tabela1/F1001.ssp` | 50 | 75 | 25 |

Each policy ran independently with a 60-second limit and no node limit. The
complete JSON objects, including incumbent permutations, are saved locally as
`results/<family>_<policy>.json`.

| Family | Policy | Objective | Status | DFS nodes | Expert probes | Elapsed ms |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| Yanasse | baseline | 13 | OPTIMAL | 822 | 0 | 2.7099 |
| Yanasse | tsb | 13 | OPTIMAL | 2,672 | 6,134 | 17.4002 |
| Yanasse | mlsb | 13 | OPTIMAL | 2,422 | 23,578 | 42.7779 |
| Crama | baseline | 7 | OPTIMAL | 840 | 0 | 1.7207 |
| Crama | tsb | 7 | OPTIMAL | 6,012 | 20,084 | 33.1706 |
| Crama | mlsb | 7 | OPTIMAL | 2,762 | 64,968 | 87.8340 |
| Catanzaro | baseline | 10 | OPTIMAL | 17,846 | 0 | 31.5906 |
| Catanzaro | tsb | 10 | OPTIMAL | 36,654 | 89,416 | 175.4485 |
| Catanzaro | mlsb | 10 | OPTIMAL | 11,858 | 239,828 | 353.7403 |
| Mecler | baseline | 299 | TIME_LIMIT | 336,356 | 0 | 60000.1541 |
| Mecler | tsb | 299 | TIME_LIMIT | 33,563 | 618,230 | 60052.0922 |
| Mecler | mlsb | 299 | TIME_LIMIT | 32 | 904,112 | 63231.0389 |

For each of the first three families, all policies proved the same objective.
Mecler's objective 299 is a feasible upper bound with no optimality certificate.
Times and finite-budget node counts are machine-dependent observations from
one smoke run per configuration, not a general performance benchmark.

The solver has factorial worst-case search, deliberately simple bounds, and
expensive expert decisions. Limits are checked at DFS entries; incumbent
construction and an in-progress expert decision run to completion. Therefore
wall time can exceed the nominal limit, as in the Mecler MLSB run. These tests
do not establish an overall expert speedup or suitability as a labeling policy.

Implementation and acceptance checks completed: canonical reader/fixtures,
independently verified KTNS, exact baseline, both experts, provenance-aware
fetch/normalization/catalog/audit, CTest, nine Python tests without skips,
and all 12 saved smoke runs. Source acquisition has no outstanding blocker.

## Larger branching campaign

With the build tools and Python 3.11+ on PATH, run from the repository root:

```sh
python scripts/run_branching_campaign.py
```

This runs the fixed 80-instance / 240-run training-only campaign sequentially,
with a 30-second solver limit and 90-second watchdog. Repeating the command
verifies provenance and resumes only missing attempts. See
[the measured campaign report](results/branching_campaign_v1/REPORT.md) after
completion; selection, manifest, flat CSV, and raw wrappers are saved beside it.

## Initializer research V2

With the documented Python 3.11+, CMake and compiler setup, run
`python scripts/run_initializer_research_v2.py all` (no arguments also means
`all`). This executes the frozen 2688-slot training screen, train-only winner
freeze, 144-slot validation confirmation and 252 warm-started baseline/MLSB
B&B slots. New artifacts are under `results/initializer_research_v2/`.
Subcommands: `screen`, `confirm`, `bb`, `report`, `status`. Repeating the
command verifies fingerprints and resumes missing slots; existing attempts
are immutable. `ssp_solver --initial-order-file FILE` accepts a validated
full job permutation; omitting it preserves the original solver behavior.

Gap-aware MLSB scoring uses `mlsb_linear`, `mlsb_quadratic`, and `mlsb_balanced` with the historical top-three, depth-two lookahead. `python3 scripts/run_mlsb_gap_scoring_v1.py prepare` authenticates the 21-instance historical selection and references, builds Release, runs tiny correctness tests, freezes hashes, and stops with zero benchmark runs. The user later invokes `python3 scripts/run_mlsb_gap_scoring_v1.py run` to execute or resume exactly 63 new slots using the existing ms40 orders; it never reruns historical policies or generates a report. No arguments shows safe help; `status` reads saved progress. A later explicit `report` reads saved evidence only. Preparation and future results are under `results/mlsb_gap_scoring_v1/`.

## Targeted Depth-1 label generation

The targeted runner uses the normalized benchmark catalog in `data/catalog.csv`
and the frozen E11 `split_assignments.csv`. The default split location is
`results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv`. Use `--split-file`
if the split is elsewhere. Add `--dry-run` to check the available inputs and
eligible training parents before launching workers.

```powershell
python scripts/run_pi_depth1_targeted_11_13.py --engine legacy
python scripts/run_pi_depth1_targeted_11_13.py --engine optimized --workers 4
```

Legacy is the default and uses two evaluation workers. Optimized defaults to
up to four evaluation workers and writes to a separate
`results/pi_depth1_dataset_v1/online/target_11_13_optimized_v1/` directory.
Resume with the same engine and output directory. You can adjust `--workers`
on resume. Optimized runs can retry snapshots interrupted by the invocation
deadline or a stopped controller. Check `RUN_REVIEW.md` for complete labels
per hour and completion rates by remaining-job count.

Both modes use the published PI traversal and the same exact `Q1` definition,
insertion order, tie-breaking and features. The optimized mode accelerates
discovery with early pruning outside the snapshot window. It also reuses
arrays for tool-switch costs and avoids a per-candidate bounds cache in
rollouts. Under a wall-clock cap, the set of states that finish can differ.

Select an ARM64 Release build on Windows with CMake and the Visual Studio 2022
ARM64 C++ tools installed.

```powershell
python scripts/run_pi_depth1_targeted_11_13.py --engine optimized --cmake-generator "Visual Studio 17 2022" --cmake-platform ARM64
```

Use `--worker-binary PATH` to run with an existing
`ssp_pi_depth1_targeted` executable built from this checkout.

### Balanced 15-hour Depth-1 training expansion

The balanced runner uses the optimized targeted worker and collects snapshots along published PI's
evolving-incumbent trajectory. Independent whole-vector probes use caps of 30, 45, 120 and 180 seconds
for 10, 11, 12 and 13 remaining jobs, respectively. The cumulative waterline starts at 1,000
distinct complete labels per bucket and doubles when all four buckets reach it. Dispatch uses
charged worker time, including censored probes and discovery, with initial weights of 15%, 40%,
25% and 20% across those four buckets. By default it runs up to four evaluation workers and
one bounded discovery worker.

The runner builds the existing native target with CMake and requires a C++17 toolchain on the host.
On Windows, it uses MinGW when available or CMake's default generator.
The same `--workers`, `--worker-binary`, `--cmake-generator` and `--cmake-platform` options are
available. A prebuilt worker must advertise selective snapshot quotas. Use `--vector-cap-10`,
`--vector-cap-11`, `--vector-cap-12` or `--vector-cap-13` to override a whole-vector cap.

Run these commands from the repository root after cloning or pulling. The normalized instances,
frozen exclusions and committed labels are tracked in `data/` and `results/`. The runner reads
the larger E11 label file as ordered JSONL parts.

```powershell
python -m pip install -r requirements.txt
python -B -u scripts/run_pi_depth1_balanced_15h_v1.py --max-wall-seconds 54000 --split-file results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv --output-dir results/pi_depth1_dataset_v1/online/balanced_15h_v1
```

Add `--dry-run` to check the frozen E11 assignments, committed labels and benchmark exclusions and print
eligible parent counts, cumulative coverage and the initial budget shares. The extension
enrolls eligible unassigned catalog originals with at least 15 jobs. The frozen 100-instance
benchmark, cross-size cohorts and explicitly held-out originals and their input aliases are
excluded from sampling and from the expanded training manifest.

An invocation without `--dry-run` has a 54,000-second total monotonic budget and reserves 60 seconds
for shutdown and reporting. Deliberate reinvocation starts a fresh budget and resumes from the
committed byte offsets in `label_commit.json`. Training consumers can use the canonical keys and
committed source prefixes in `training_union_manifest.json` to select the expanded training rows.
The output directory also contains the frozen extension and eligibility manifests, the source
inventory, attempt and scheduler ledgers, and per-invocation reports and budget records.
