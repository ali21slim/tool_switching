# Router generation (PI-style launcher)

From the repository root, after merging this `router/` folder into the existing repository:

```powershell
python router/run_router_readiness.py --hours 15
```

Use the same command again to resume the default enriched-HGS campaign. Each shorthand invocation has a new 15-hour wall-clock budget (including automatic build/setup). The original `start`, `resume`, and `status` subcommands remain available; explicit `resume --max-wall-hours` extends the historical cumulative budget, as before. The default output directory remains `router/results/cbb_router_dataset_v1/online/readiness_enriched_v2/`.

```powershell
python router/run_router_readiness.py --hours 15 --dry-run
python router/run_router_readiness.py status
```

Dry-run can compile the worker if necessary, but does not write a campaign or launch native solver searches. The generator discovers Windows toolchain paths using the existing PI helper and automatically builds a CMake Release worker if needed; it reuses a compatible build. CMake and a working C++ compiler are still required for a new native build. Build logs: `router/build/build_logs/{configure,compile}/stdout.jsonl` and `stderr.txt`. Optional `--cmake-generator`, `--cmake-platform`, `--build-dir`, and `--worker` flags are available for nonstandard installations. Use a separate build directory for a different CMake toolchain.

Generation continues beyond the legacy readiness threshold (100 pairs, 50 identifiable preferences, diversity requirements), until available eligible work or the time budget is exhausted. Use `--stop-at-readiness` to restore the old stop condition. Progress statistics are reported approximately every 30 seconds at scheduler boundaries; long individual solver operations may delay a report. PI and PE arms remain sequential: do not run PI/PE dataset generation or other CPU-intensive jobs concurrently with router runtime collection.

## Data safety

- **Back up and preserve `router/results/` and `router/build/`** when installing. This source archive contains no local results or native executables. Merge/overwrite the source files; do not delete your local data or compatible worker. Preserve the original frozen worker for an existing runtime campaign.
- The old campaign spec and observation keys are retained for a known compatible pre-patch revision. The migration is restricted to the two original controller file hashes and the exact infrastructure patch. All other frozen checks (including worker binary, inputs, platform, Python version, source hashes and protocol files) remain in force. Incompatible historical archives remain untouched; use a new `--output-dir` or restore the original compatible environment. Do not edit ledgers or hashes to force resume.
- Existing committed labels and incomplete arm recovery still use the original paired journal. `.gitattributes` protects bytes in future Git checkouts under `router/results/`; it cannot repair previously converted files.
- The native solver, preprocessing/HGS, feature schema, E11 eligibility, candidate roster, paired-label math, caps, escalation, arm order, retry limits and validation logic are not modified. Source-only ZIP; the repository's PI-B&B source and Python dependencies remain prerequisites.
- A Git checkout is no longer required merely to identify a newly built solver: a native-source fingerprint is recorded when Git metadata is unavailable. Frozen runtime compatibility remains strict.
