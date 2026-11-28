# Router archive reconciliation and expansion

## Prior 17/18 accounting

`REPORT(5).md` was absent from the workspace. The saved `e11_readiness_v1/REPORT.md` matches the reported census and percentages. The reconciliation uses `readiness_enriched_v1/label_commit.json` and reads only its committed byte prefixes. The old report and archive remain intact.

| Common cap | Protocol prefix | Terminal committed | Provisional complete tier | Unique audited originals | Identifiable preferences |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10 s | `d03099102709` | 16 | 1 | 17 | 16 |
| 30 s | Escalation history | 0 | 0 | 0 | 0 |
| 120 s | `bcc8f1a83b46` | 1 | 0 | 1 | 1 |
| Total | Separate cap cohorts | 17 | 1 | 18 | 17 |

- `Catanzaro__Tabela2__datB6` completed both 10-second arms as timeouts. The campaign ended before a 30-second common tier could start. Its verified 10-second history supports a provisional censored observation with no preference. The source-census missing-terminal-pair count refers to this original.
- `Crama__Tabela1__s2n008` timed out on both arms at 10 and 30 seconds. At the terminal 120-second tier PI proved and PE timed out. Only the 120-second result counted as a pair.
- The 18 audited rows have 18 distinct original fingerprints. The single 120-second original never contributes to the 10-second summary. Neither earlier tiers nor retries create separate originals.
- Committed offsets were 214,356 bytes for preprocessing, 52,513 for exact attempts, 84,844 for terminal pairs and 2,324 for status records. The ledger contains 31 preprocessing attempts, 18 route-eligible originals and 40 exact attempts. These counts reconcile without any duplicate pair.

## Remaining limitations

The prior campaign spent 452.19 of 480 wall seconds and stopped when the remaining budget could not fit another complete paired dispatch. One original's two escalations absorbed over half the measured campaign wall. All 465 selectable originals were in four job sizes: 179 at 8 jobs, 175 at 9, 69 at 10, and 42 at 15. No larger original is eligible under the existing frozen TRAIN exclusions. The prior collection reached sizes 10 and 15 because its sampling design preferred larger originals within broad bands, and the bounded budget ended before it reached 8 or 9.

The prior data used the independent enriched-HGS variant. The expanded campaign explicitly uses `CBB_without_HGS`, which stops after PE-short and PI-H-short on the same genuine certified state. Its observations measure the published threshold applied to a diagnostic state. They supply no evidence of author-executable parity with the full published pipeline. The two pipelines have separate archive and audit outputs.

The expanded sampler rotates across exact job size, family and structural tool-sharing strata. It allocates exact runs using observed post-preprocessing gap buckets with a preference for gaps 3–5. Complete in-progress tiers take priority. Promotions remain eligible after two timeouts and are paced to preserve initial coverage, with a shared monotonic budget. The published preprocessing stages, threshold and exact PI/PE implementations are unchanged.

## Reproduction and model commands

The default diagnostic output is `router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v2`. Use a different `--output-dir` for a separate campaign. `--max-wall-hours` sets the initial budget with `start` and adds a bounded extension with `resume`. The reserve is 5% of the current cumulative budget, capped at two minutes. With the Release worker built, run the following from the repository root.

```powershell
python -B router/run_router_readiness.py start --max-wall-hours 3 --output-dir router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v3
python -B router/run_router_readiness.py resume --max-wall-hours 3
python -B router/run_router_e11.py --archive router/results/cbb_router_dataset_v1/online/readiness_without_hgs_v2 --output-dir router/results/cbb_router_dataset_v1/e11_without_hgs_v2
```

For a later audit, use a fresh output directory to preserve the previous reports. For model experiments, install NumPy and XGBoost in the training environment, plus scikit-learn for the MLP. Each fit takes one common cap and one timing protocol. The validation report compares the published threshold, the threshold selected in internal validation, its leave-one-original-out diagnostic, the fitted policy, and the capped oracle. In-sample validation tuning is explicitly descriptive.

```powershell
python -B router/train_router_xgboost.py --model binary --cap-seconds 10 --audit-dir router/results/cbb_router_dataset_v1/e11_without_hgs_v2 --output-dir router/results/cbb_router_dataset_v1/models/diagnostic_xgboost_binary_v2
python -B router/train_router_xgboost.py --model cost-sensitive --cap-seconds 10 --audit-dir router/results/cbb_router_dataset_v1/e11_without_hgs_v2 --output-dir router/results/cbb_router_dataset_v1/models/diagnostic_xgboost_cost_v2
python -B router/train_router_xgboost.py --model runtime --cap-seconds 10 --audit-dir router/results/cbb_router_dataset_v1/e11_without_hgs_v2 --output-dir router/results/cbb_router_dataset_v1/models/diagnostic_xgboost_runtime_v2
python -B router/train_router_xgboost.py --model mlp --cap-seconds 10 --audit-dir router/results/cbb_router_dataset_v1/e11_without_hgs_v2 --output-dir router/results/cbb_router_dataset_v1/models/diagnostic_mlp_v2
```

The binary classifier and MLP use only identifiable preferences. The cost-sensitive classifier weights each identifiable preference by its charged runtime difference. Runtime models predict charged cost separately for PI and PE at the selected cap. A censored arm contributes its known capped charge and never supplies an observed proof runtime. None of these models is fitted by collection or audit.

## Expanded campaign result

The diagnostic campaign was launched with `--max-wall-hours 0.20`. It spent 665.30 seconds of its 720-second allowance. The remaining usable time, after the shutdown reserve, could not fit another same-cap dispatch. It did not exhaust the eligible roster. Of 40 originals preprocessed, one proved immediately and 39 reached routing. There were 35 valid unique pairs, consisting of 27 terminal pairs with identifiable preferences and eight provisional double timeouts. Four more originals had a route-eligible snapshot and no full common tier. There were no quarantined or unusable pairs. No 120-second tier could be booked before the cutoff.

| Common cap | Terminal | Provisional | Identifiable | Published agreement | Descriptive capped-oracle end-to-end reduction |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 s | 23 | 5 | 23 | 11/23 | 29.29% |
| 30 s | 4 | 3 | 4 | 2/4 | 9.24% |

The output has 30 training pairs (23 identifiable) and 5 internal validation pairs (4 identifiable). All three families, all four eligible job sizes, and both sides of the published threshold are represented. Neither timing cohort reaches 30 independent originals for bootstrap intervals. The data are below the 100-pair/50-preference target. Continue collection by resuming this diagnostic archive rather than combining it with enriched-HGS data.

Internal validation selected Δ=10 among the three 10-second observations, recovering 99.4% of the observed oracle gap in sample and 98.4% in the leave-one-original-out diagnostic. It selected Δ=4 among the two 30-second observations, recovering none of that cohort's observed oracle gap. These are very small, conditional samples and cannot establish that a different threshold or an ML model will generalize. No model was trained.
