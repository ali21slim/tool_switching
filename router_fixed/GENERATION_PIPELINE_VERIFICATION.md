# Router generation pipeline verification

New campaigns now enable the existing enriched HGS by default and use `readiness_enriched_v2`. From the repository root, use `python -B router/run_router_readiness.py start --max-wall-hours 15`. The caps remain 10, 30 and 120 seconds per solver. The commands and observations below describe the earlier HGS-free verification.

This verification used the saved diagnostic `results/cbb_router_dataset_v1/e11_without_hgs_v2/REPORT.md` and its committed collection ledger. A separate file named `REPORT(6).md` was unavailable. The E11 audit was neither changed nor rerun. No benchmark generation or training was launched.

| Capability | Implementation | Verification |
| --- | --- | --- |
| Eligible originals and exclusions | `run_paired_labels.py` and `PI-B&B/scripts/run_pi_depth1_balanced_15h_v1.py` | The registry tests passed. The real dry run authenticated 465 frozen TRAIN originals, excluded 531 evaluation identities or aliases and found 734 without TRAIN approval. |
| Diagnostic preprocessing and independent PI/PE replay | `run_cbb.py`, `native/main.cpp`, `router_readiness_collection.py` | Synthetic native tests verified the HGS-free stage, proof short-circuit, snapshot replay, matching starting state and independent PI/PE execution. The production setting is one sequential Release worker. |
| Equal caps, escalation and label accounting | `router_readiness_collection.py`, `run_paired_labels.py`, `paired_metrics.py` | Tests verified the 10/30/120 progression, nullable double-timeout preference, independent proof verification, separate observed and charged times, and one preprocessing charge per hypothetical route. |
| Failure classification and attempt provenance | `run_cbb.py`, `router_readiness_collection.py` | Malformed complete native output and incomplete native proof attestation are treated as errors. The watchdog can censor a killed worker with a partial final line. Arm records identify the original, parent, snapshot, worker, compile mode and frozen specification. |
| Wall time and shutdown | `run_router_readiness.py`, `paired_journal.py` | Parsing covers 1, 3.5, 15 and 24 hours and rejects zero, negative, NaN and infinity. A shared monotonic clock controls preflight, dispatch and shutdown. The 15-hour dry run showed a 120-second reserve. |
| Journal durability and same-output lock | `paired_journal.py`, `PI-B&B/scripts/run_pi_depth1_dataset_a2_v1.py`, `PI-B&B/scripts/run_pi_depth1_targeted_11_13.py` | Native Windows sharing-violation retry, competing writers, committed-byte recovery, and uncommitted tail handling passed. The Router fallback watchdog uses the contained process-tree cleanup on both Windows and POSIX. |
| Compatible resume | `run_router_readiness.py`, `router_readiness_collection.py` | Frozen worker, roster, protocol, generator revision and sidecars are checked before spending an extension or repairing a tail. A synthetic interruption with a completed pair and one committed arm resumed only the missing arm. |
| Dry run and status | `run_router_readiness.py` | The actual dry run used the real parser, roster and Release-worker preflight, then left the proposed output absent. Live status reads committed offsets and never repairs them. Status was exercised on the saved `readiness_without_hgs_v2` archive. |

The modified implementation files are `run_router_readiness.py`, `router_readiness_collection.py`, `paired_journal.py` and `run_cbb.py`. New targeted tests are in `tests/test_router_finalization.py`. Other inspected files include `run_paired_labels.py`, `paired_metrics.py`, `native/cbb.hpp`, `native/main.cpp`, `tests/test_router.py`, `tests/test_paired_labels.py`, `tests/test_router_readiness.py`, the frozen split and registry references, and the previous diagnostic archive's configuration and ledger.

The current generator starts a fresh `readiness_without_hgs_v3` campaign. A previous archive remains readable with `status`. Resuming a campaign requires its original compatible generator and worker; source or binary mismatches fail before journal repair. No blocker was found for the fresh directory on this checkout.

## Verified tests

34 Python tests passed. The benchmark archive and saved E11 audit tests were excluded.

```powershell
@'
import sys, unittest
sys.path.insert(0, "router/tests")
from test_router_readiness import EscalationTests
loader = unittest.defaultTestLoader
suite = loader.loadTestsFromNames(["test_paired_labels", "test_router", "test_router_finalization"])
excluded = {"test_validation_threshold_uses_internal_validation_only", "test_export_features_and_labels_are_separate"}
suite.addTests(EscalationTests(name) for name in loader.getTestCaseNames(EscalationTests)
               if not name.startswith("test_saved_") and name not in excluded)
raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
'@ | python -B -
```

Both native CTest targets passed with the repository toolchain PATH helper.

```powershell
@'
import sys, subprocess
sys.path.insert(0, "router")
import run_cbb
run_cbb.targeted.a1.tools_env()
raise SystemExit(subprocess.call(["ctest", "--test-dir", "router/build", "-C", "Release", "--output-on-failure"]))
'@ | python -B -
```

## Commands from the repository root

Dry run exercised on the actual environment. The proposed output directory remained absent. The prior archive, report and frozen split retained their SHA-256 hashes.

```powershell
python -B router/run_router_readiness.py start --max-wall-hours 15 --caps 10 30 120 --pipeline-variant CBB_without_HGS --output-dir router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v3 --dry-run
```

```json
{
  "pipeline_variant": "CBB_without_HGS",
  "eligible_originals": 465,
  "workers": 1,
  "paired_caps_seconds": [10.0, 30.0, 120.0],
  "cumulative_wall_seconds": 54000.0,
  "shutdown_reserve_seconds": 120.0,
  "native_searches": 0,
  "campaign_written": false
}
```

The proposed first original was `Catanzaro__Tabela1__datB8`. Progress and recovery use `label_commit.json` in the same output directory.

Launch for 15 hours. Change only `15` for a different duration.

```powershell
python -B router/run_router_readiness.py start --max-wall-hours 15 --caps 10 30 120 --pipeline-variant CBB_without_HGS --output-dir router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v3
```

Resume with 15 additional wall hours. Omit `--max-wall-hours 15` to use only the original budget that remains.

```powershell
python -B router/run_router_readiness.py resume --max-wall-hours 15 --output-dir router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v3
```

Read status after the campaign creates its ledger.

```powershell
python -B router/run_router_readiness.py status --output-dir router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v3
```

```powershell
python -B router/run_router_readiness.py --help
```
