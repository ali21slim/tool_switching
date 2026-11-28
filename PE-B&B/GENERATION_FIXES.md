# Expanded PE generation fixes

From repository root (PowerShell):

```powershell
python 'PE-B&B/scripts/run_pe_depth1_expanded.py' --hours 15
```

This launcher is inside the replacement folder. The old root-level launcher (`scripts/run_pe_depth1_expanded.py`) is outside the replacement folder and is not changed; use the folder-local command above. The new launcher retains the existing collection flags and supports `--max-wall-hours` as an alias. The default output is still `PE-B&B/results/pe_depth1_dataset_v1/online/expanded_train_v1`.

## Changes

- Call the original PI `a1.tools_env()` before compiler lookup or worker reuse; discover Python-installed CMake as in PI. Support CMake generator/platform overrides, automatic MinGW generator, and direct GCC fallback after an automatic CMake failure. Build diagnostics remain in `_build`.
- Default to at most four workers (with memory limits), allow explicit override, and print progress to stderr every 30 seconds by default.
- Auto-resume an existing compatible manifest and grant a new wall-time allowance per invocation while retaining cumulative charged time. Preserve original build provenance on unrelated Git changes; still reject real binary/source/configuration mismatches. Preserve frozen enrollment, reservation, quota, retry and archive validation safeguards.
- Leave PE solver, native teacher, features, sampling quotas, timeouts, discovery, transactional ledger and historical data unchanged. The pilot runner's original cumulative budget behavior remains unchanged.

## Validation

Linux: 9 expanded controller/unit tests passed (including automatic CMake Release build and reuse, discovery order, dry run, locking and budget behavior); both native fixture integration tests passed separately with a GCC Release binary (censor/retry, automatic resume, audit, recovery of flushed labels). Dry run: 465 training originals. Real 10.8-second campaign: exit 0, 39 complete labels, 4 censored labels, 17 originals with complete labels. No Windows-native or long-running campaign test was performed. No benchmark speedup is claimed.

Back up your existing PE folder before replacing it. Locally generated expanded archives are not included in the original uploaded ZIP; retain them, if any, and restore them at the same relative path without modifying committed files. Do not mix the old and new launchers in a running campaign.
