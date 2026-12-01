# Deployment-aware PI V1 chat handoff

Start with the [updated checkpoint report](results/deployment_aware_pi_v1/REPORT_AT_CONTINUATION_STOP.md) and the [approved master specification](Deployment_Aware_PI_V1_Codex_Master_Prompt_Updated.md). The benchmark and its Windows wake lease have been stopped at the user's request. Restart timed work only if the user explicitly asks.

The checkpoint covers 170 primary test originals, 35 native parity tests, 10 qualified timing corrections and **860 of 912** additional repeat executions. The **52 outstanding repeats are all on the fresh holdout**. The trained seed-43 and seed-44 models are included. Their solver replays, final pooled repeat analysis, figures, and final Phase 7 report were still pending when execution stopped.

## Where to look

| Archive path | Contents |
| --- | --- |
| `results/deployment_aware_pi_v1/REPORT_AT_CONTINUATION_STOP.md` | Detailed phase status, corrected primary results, validation limitations, remaining cases, and restart instructions. |
| `results/deployment_aware_pi_v1/evaluation/` | Frozen choices, original and corrected primary records, raw solver evidence, repeat plans and committed repetitions. |
| `results/deployment_aware_pi_v1/tables/` | Corrected cohort sweeps and the validation generalization analysis. |
| `results/deployment_aware_pi_v1/verification/` | Readiness evidence, timing investigation, interrupted attempt records under evaluation, and regression test logs. |
| `results/deployment_aware_pi_v1/models/` | Six deployment-aware fits and native exports. Historical exports have their repository-relative paths. |
| `results/deployment_aware_pi_v1/dataset/` | Readable dataset manifests, quotas and split summaries. The bulk records are in the nested bundle. |
| `PI-B&B/`, `PE-B&B/`, `router/`, `scripts/`, `data/` | Canonical source and supporting input files. |
| `BULK_RESEARCH_DATA.tar.gz` | Full experiment datasets, including preserved collection attempts and verified training input, plus the historical PI data tree. Extract this bundle into the outer archive's root to restore its repository-relative paths. |
| `approved-request/` | The user's continuation and execution-optimization instructions. |
| `ARCHIVE_MANIFEST.json` | File hashes for the review archive and the nested data bundle. |

The archive is for review and handoff. Resuming on the original Windows workstation uses its local Python environment, MSYS2 runtime and compiled build directories. Those machine-specific environments and build caches are excluded. Preserved proof and timing evidence can be inspected without them.

## Suggested message for the next chat

> Read CHAT_HANDOFF.md, the approved Updated master specification, and REPORT_AT_CONTINUATION_STOP.md. Audit the corrected results and identify what remains. The underlying benchmark was stopped at my request. Do not restart it or change the frozen rosters, thresholds, solver budgets, or historical controls without my instruction. Keep corrected primary findings, completed-repeat sensitivity, and pending seed results clearly distinguished.
