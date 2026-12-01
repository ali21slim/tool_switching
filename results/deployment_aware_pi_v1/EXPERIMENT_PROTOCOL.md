# Experiment protocol

The adopted specification is `Deployment_Aware_PI_V1_Codex_Master_Prompt_Updated.md`. Its SHA-256 is `e60c04b01306f8eb80aee1b0b171e9c28eb40b846356efd6fdcfc5acd4a0361e`. The audited source, models, and input identities are in `manifests/audit-v1.json`. The immutable rosters and historical role exclusions are in `manifests/rosters-v1.json`.

Preprocessing uses the recorded short stage cap of 1 ms and HGS seed 42. The preprocessing watchdog allows at most 60 seconds. The final evaluation caps are 60, 180, 300 and 600 seconds at the prescribed size boundaries. The memo limit is 10,000,000 entries. Benchmark process memory is 8 GiB, managed by the existing Windows Job Object watchdog. Sampled RSS measurements may miss brief peaks. The cache-entry limit and process-memory ceiling are independent.

The existing low-r teacher caps are 30 seconds at r=2–8 and 60 seconds at r=9. The high-r caps are 30, 45, 120, and 180 seconds at r=10–13. A cap applies to an entire vector. An earlier parent or campaign deadline can censor it. Candidate progress is preserved in the raw JSONL and stays outside the complete-vector manifests.

Pilot outputs live under `verification/`. These outputs are excluded from the training data and primary evaluation. The full-scale collector requires `verification/readiness.json` with status `pass` and a matching frozen numerical budget. The trainer requires an audited dataset manifest with exact training quotas. The evaluation code also requires the resulting seed-42 artifacts and a validation-derived test gate.

## Commands

Run these commands from the repository root using PowerShell.

```powershell
$study = 'results/deployment_aware_pi_v1'
$bin = (Resolve-Path '.tools/students-venv/Scripts').Path
$env:PATH = "$bin;C:\msys64\ucrt64\bin;$env:PATH"
$py = "$bin/python.exe"
& $py -B "$study/audit.py"

& "$bin/cmake.exe" -S 'PI-B&B' -B "$study/verification/build-pi" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe "-DCMAKE_MAKE_PROGRAM=$bin/ninja.exe"
& "$bin/cmake.exe" --build "$study/verification/build-pi" --parallel 4 --target ssp_tests ssp_depth1_tests ssp_pi_depth1_online_tests ssp_paper ssp_pi_depth1_targeted ssp_pi_depth1_online ssp_pe
& "$bin/ctest.exe" --test-dir "$study/verification/build-pi" --output-on-failure -R '^ssp_(tests|depth1_tests|pi_depth1_online_tests)$'

foreach ($entry in @(@('router','router'), @('collector',"$study/native"))) {
    & "$bin/cmake.exe" -S $entry[1] -B "$study/verification/build-$($entry[0])" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe "-DCMAKE_MAKE_PROGRAM=$bin/ninja.exe"
    & "$bin/cmake.exe" --build "$study/verification/build-$($entry[0])" --parallel 4
}
& "$bin/ctest.exe" --test-dir "$study/verification/build-router" --output-on-failure

& $py -B "$study/collection.py" pilot --count 24 --name pilot-v2
& $py -B "$study/verify_pilot.py" pilot-v2
& $py -B "$study/verify_recovery.py" discovery
& $py -B "$study/verify_recovery.py" teacher
& $py -B "$study/pipeline.py" --optimized --from-phase 3
```

Run only one pipeline at a time. `pipeline.py` requires a passed readiness report and verifies the committed outputs of each completed operation before skipping it. Its run ledger links to the active command log. Per-phase commands remain available to diagnose a gate failure. The repository's production timing entrypoint is `router/run_cbb.py` and the native executable handles each preprocessing or solver operation. Native end-to-end parity, repeat timings, and robustness evaluation remain acceptance requirements before primary results.

For the resumed campaign, use `& $py -u -B "$study/pipeline.py" --optimized --from-phase 6` after setting the same environment shown above. The ledger skips completed operations after verifying their registered hashes. Incomplete operations resume from committed arm-level records. The [timing investigation](verification/continuation-timing/INVESTIGATION.md) describes the isolated new measurements, the correction overlay, and the preserved historical results. Run the analysis-gate and timing regressions with `& $py -B -m unittest discover -s $study -p test_continuation.py -v`.

The user-authorized optimized replay uses the frozen configuration in `configs/collection-optimized-frozen.json` and uses the historical optimized continuation implementation proven against 24 complete vectors across all 12 buckets. It deterministically rotates parents within each bucket, fills available slots up to eight workers, and uses a separate 2 GiB limit per teacher process. It prioritizes r=13, 12, 11 and 10, followed by r=2 through 9. Candidate ordering, output vector definition, vector caps, parent budgets, original training wall deadline, and total worker budget are preserved. Earlier worker time is charged toward the original budget. Changes in replay speed can affect which vectors complete within their cap. All selected training and validation labels use the same optimized replay build.

