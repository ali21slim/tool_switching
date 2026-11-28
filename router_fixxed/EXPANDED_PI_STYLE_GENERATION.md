# Expanded PI-style router collection (v3)

## Install and launch

Stop any PI, PE or router generation before installing. Back up your existing `router/` directory, especially `results/` and `build/`. Extract the archive at the repository root so the files are under `router/` (not `router/router/`). Overwrite source files together; keep any locally newer results and existing build files. The supplied historical v2 campaign is a byte-for-byte copy from the uploaded router archive. The ZIP intentionally excludes machine-specific builds, caches, lock files and the stale nested `router_fixed` copy. The repository must still contain the original `PI-B&B` source, catalog and frozen E11/benchmark evidence.

From the repository root:

```powershell
python router/run_router_readiness.py --hours 15 --dry-run
python router/run_router_readiness.py --hours 15
```

Run the same second command again for a further 15 hours, while eligible work remains. The controller discovers/reuses/builds a Release worker automatically, and uses one solver process at a time. Do not run other solver campaigns concurrently on the same machine.

New results: `router/results/cbb_router_dataset_v1/online/readiness_enriched_v3/`. The earlier `readiness_enriched_v2/` campaign (311 pairs) remains a separate historical archive. v3 remeasures its full eligible roster, rather than treating old measurements as interchangeable: v2 used a more permissive catalog precedence rule, a different partition and a different outer preprocessing timeout. Do not concatenate v2 and v3 training tables; audit each campaign independently.

```powershell
python router/run_router_readiness.py status
python router/run_router_e11.py --archive router/results/cbb_router_dataset_v1/online/readiness_enriched_v3 --output-dir router/results/cbb_router_dataset_v1/e11_v3
```

## Enrollment and scheduling

Campaign format 4 calls exactly the original PI balanced `scan_inputs` policy (no E11 catalog precedence override). It includes verified frozen training originals and the safe `train_extension` records, excluding all reserved evaluation identities, aliases and fingerprints. Extensions must have at least 15 jobs. There is no PI-specific remaining-job or prefix restriction for router observations, which occur once per original after preprocessing. Development train/validation partition is frozen at the original level, retaining the actual `train` / `train_extension` provenance. The audit and the existing baseline loader accept these two verified categories.

Verified on the supplied catalog: 902 selectable, 305 frozen training, 597 extensions; 627 originals with at least 15 jobs (320 above 15). Larger size strata come first within the existing stratified round-robin schedule; family, structural sharing and gap balancing, paired ordering and escalation remain intact. Solver caps are still 10/30/120 seconds per arm. The readiness target is not a default stopping condition. `SOURCE_EXHAUSTED` is a legitimate terminal outcome if all eligible originals have been processed; a full 15 hours is an upper bound, not a guaranteed duration.

The outer preprocessing watchdog defaults to 60 seconds (previously 6). This is a conservative configurable initial choice, not a calibrated optimum. To change it for a fresh campaign, specify `--preprocess-cap-seconds 120 --output-dir <new-directory>`; the cap is frozen once the campaign starts. Published preliminary search limits and HGS configuration remain unchanged. Some 70-job cases did not find a verified initial incumbent under the published preliminary search limits in Linux testing; these are recorded as errors, not training labels. Other larger instances may time out. No fallback heuristic was introduced because it would change the baseline protocol.

v3 freezes a per-worker memory allowance with headroom below the available-memory estimate to prevent small OS fluctuations from unnecessarily blocking resume; a machine that cannot support the frozen allowance is still rejected. Runtime labels are not silently mixed across incompatible native builds, hardware/configurations or different development partitions.

## Validation

- Release native build succeeded on Linux; native C++ sources unchanged.
- 55 regression tests: 51 passed, four skipped (platform/historical fixtures unavailable). Legacy migration regression now expects incompatible source revisions to be rejected.
- Production-default dry run: 902 originals, no native search.
- Reduced-cap native smoke: 10 valid pairs initially, 19 after automatic continuation, zero unusable pairs; read-only E11 audit reconciled all 19. This intentionally used 0.2-second preprocessing and 0.1/0.2/0.4-second exact caps; it is not a production throughput measurement and smoke data is not packaged.
- Original uploaded v2 archive files and native source files preserved byte-for-byte. No full-duration Windows test performed.
