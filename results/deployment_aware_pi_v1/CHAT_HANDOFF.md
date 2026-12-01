# Deployment-aware PI V1 research handoff

**Read first.** This is the state of the experiment after the user stopped it on 1 December 2026. The approved study specification is [Deployment_Aware_PI_V1_Codex_Master_Prompt_Updated.md](Deployment_Aware_PI_V1_Codex_Master_Prompt_Updated.md). The execution record and measured results are in [REPORT_AT_STOP.md](results/deployment_aware_pi_v1/REPORT_AT_STOP.md). The benchmark is stopped. This packet is for review and handoff.

## Research question and comparisons

The experiment tests whether training learned branch selection on verified states reached by PI after C-B&B preprocessing improves end-to-end time and proof performance. It evaluates MLP and XGBoost using the canonical router, published PE, and the same one-at-a-time timing protocol.

| Arm | Solver or policy |
| --- | --- |
| C0 | Published PI |
| C1 | Historical standalone MLP |
| C2 | Historical standalone XGBoost |
| C3 | Deployment-aware MLP |
| C4 | Deployment-aware XGBoost |
| PE | Published PE |

The user confirmed that the Updated specification governs. The historically trained MLP and XGBoost are replayed on the same snapshots as the new models. Training new standalone controls is outside the approved scope. The primary deployment-aware models use seed 42. Seeds 43 and 44 were fitted separately for robustness.

## What was executed

| Phase | State | Evidence |
| --- | --- | --- |
| 0 · Audit | Complete | Canonical sources and historic model artifacts identified. Protected roles and cohort identities frozen in the corrected roster. |
| 1 · Implementation | Complete for the work executed | Isolated collector, trainer, evaluator, and checkpoint workflow built. Canonical and integration checks passed. Phase 7's full entry point remains unexecuted. |
| 2 · Pilot and readiness | Passed | Validated deployment initialization, teacher and feature parity, interruption recovery, and resource limits. |
| 3 · Dataset | Complete with a validation shortfall | Exactly 41,000 training vectors and 3,635 of 4,200 target validation vectors. The frozen validation roster was retained. |
| 4 · Fitting and export | Complete | Six verified fits across two architectures and three seeds. |
| 5 · Routing selection | Complete | All 102 validation originals measured. C0, C2, C3, and C4 selected threshold 1. C1 selected Always PI. |
| 6 · Test and robustness | Stopped during repeats | All 170 primary originals across four cohorts and 35 native parity comparisons complete. Timing repeats were partially complete. Seed benchmark replays were pending. |
| 7 · Analysis | Partial | The stop report computes paired primary comparisons. The official combined report, figures, and analysis of completed robustness checks remain pending. |

The optimized collector used up to eight teacher workers with 2 GiB each and matched all 24 complete reference vectors across r=2–13. The initial collection outputs were preserved. Timed solver evaluation remained isolated with frozen size-dependent caps. The [protocol](results/deployment_aware_pi_v1/EXPERIMENT_PROTOCOL.md) and [decisions](results/deployment_aware_pi_v1/DECISIONS.md) explain the changes and the report gives the validation quotas by bucket.

## Reading the results

- The test cohorts contain 100 frozen E11, 14 cross-size, 16 historical holdout, and 40 fresh holdout originals.
- The stop report distinguishes comparisons at the published threshold of 4, comparisons with each policy's validation-chosen threshold, and comparisons against the matched historical controls. It gives charged times, paired 95% bootstrap intervals, and exclusive proof gains and losses.
- On E11 at threshold 4, deployment-aware MLP reduced recorded charged time by **18.12%**, with **99 proofs in both arms**. The paired interval for the reduction was **3.24% to 39.31%**.
- On E11 at threshold 4, deployment-aware XGBoost was **4.69% slower** by charged time and had **98 proofs versus 99** for published PI. The paired interval included zero.
- Treat results for cross-size, historical holdout, and fresh holdout as provisional. The stop audit found nine primary-stage elapsed measurements more than one second beyond their watchdog caps. Three cross-size preprocessing records dominate charged totals for that cohort. The raw values and the affected originals are documented in the stop report. The cause is unconfirmed.

## Exact checkpoint and unresolved issues

- **Stopped at the user's request.** The [run ledger](results/deployment_aware_pi_v1/run_ledger.json) marks timing repeats as `stopped_by_user`. The partial in-flight attempt stays outside committed repeat counts.
- **818 repeat solver runs committed.** There are 94 remaining. Ten are on the last historical holdout case, `Yanasse__Tabela4__L22-9`. The other 84 are twelve runs apiece on seven flagged fresh holdouts. Full case names and flag reasons are in the stop report.
- **Seed robustness benchmarks pending.** Seeds 43 and 44 are trained and exported. They still require isolated evaluation on all 100 E11 originals and the frozen 12-original fresh subset, with no threshold reselection. The roster is in [frozen-test-gate.json](results/deployment_aware_pi_v1/evaluation/validation/frozen-test-gate.json).
- **Timing audit pending.** Preserve the original data, investigate the nine watchdog anomalies, and document how any corrected reruns or sensitivity analyses would be used before drawing final timing conclusions.
- **Analysis entry-point mismatch.** `analysis.py` checks for `test_readiness`, while the frozen gate produced by `qualify_test.py` saves the pass value as `status`. This was found by inspection. The stop report verified the actual gate and called the paired statistic directly. The full pipeline check remains to be aligned and verified.
- **Superseded pilot.** The first roster audit missed older protected roles. The affected pilot was excluded from decisions and from training and test data. Use the corrected `rosters-v1.json`.

## Packet contents and limits

| Location | Contents |
| --- | --- |
| `results/deployment_aware_pi_v1/` | Study-specific Python and native code, including the isolated collector, trainer, evaluator, and analysis and verification scripts. |
| `router/`, `PI-B&B/`, `PE-B&B/`, `scripts/` | Canonical source dependencies, relevant tests, and benchmark tooling. |
| `results/deployment_aware_pi_v1/manifests/`, `configs/` | Frozen rosters, original and optimized configurations, and source and artifact audit. |
| `results/deployment_aware_pi_v1/evaluation/` | Validation choices, completed primary records, parity evidence, repeat plans and committed measurements. |
| `results/deployment_aware_pi_v1/models/` | Verified deployment-aware model artifacts and fit records. Historical exports remain under the canonical PI results path. |
| `results/deployment_aware_pi_v1/dataset/deployment_aware_optimized/` | Frozen dataset manifest and split-level summaries. |

The packet is sized for ChatGPT review. It omits the bulk per-state teacher data, full raw process logs, input instance corpora, compiled executables, and the local virtual environment. The omissions mean the archive alone cannot resume or reproduce the full experiment. The original workspace retains those materials and all committed records. Model and dataset identities remain pinned by their manifests.

## Suggested message for the next chat

> Read CHAT_HANDOFF.md, the approved Updated master prompt, and REPORT_AT_STOP.md first. Review the code and recorded evidence against the approved phases. Identify the remaining work and any issues, especially the watchdog timing anomalies and the analysis gate mismatch. The benchmark was stopped at my request. Ask me before restarting timed work or changing the protocol, and keep any preliminary findings clearly labeled.
