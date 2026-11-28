# PI-aligned balanced PE Depth-1 generation

Run from the repository root (PowerShell or Linux):

```powershell
python "PE-B&B/scripts/run_pe_depth1_balanced.py" --hours 15 --dry-run
python "PE-B&B/scripts/run_pe_depth1_balanced.py" --hours 15
```

Run the second command again for another invocation budget. A C++ Release worker is discovered/built automatically using the existing PI tool-discovery implementation. `--workers 4` specifies four evaluator workers, plus one discovery worker. Do not run another solver-generation campaign at the same time on this machine, particularly the runtime router.

The default output is `PE-B&B/results/pe_depth1_dataset_v1/online/balanced_v1/`. This is intentionally a **new** journal. `expanded_train_v1/` remains the original fixed-quota archive; its native binary and historic provenance are not rewritten. `run_pe_depth1_expanded.py` remains available for reproducing that historical methodology, but is not the new production command.

## Policy copied from original PI balanced generation

- Frozen E11 train only; no validation/test, historical holdout/quarantine, reserved or cross-size benchmark identities, including content aliases. Catalog must be training for the entire alias group; unseen, unassigned extensions must have at least 15 jobs. The supplied PI catalog has 902 eligible identities, exactly matching PI (305 frozen train, 597 train extensions). Of these 627 can enter the new generation campaign (30 frozen train + 597 extensions).
- Remaining jobs 10, 11, 12, 13 only. `n >= r + 2` (at least two prefix jobs). No impossible root quotas.
- Worker-time weights 15%, 40%, 25%, 20% respectively; controller charges discovery and evaluation including censored work, and prioritizes the least-served eligible depth relative to its weight. The allocation is a scheduling target, not a guarantee of exact measured shares.
- Vector caps 30, 45, 120, 180 seconds respectively, reduced if the parent or invocation budget is smaller. Per-parent worker-time cap 900 seconds across the new campaign, not reset on resume.
- Initial global waterline 1,000 complete vectors per available bucket, doubling dynamically. If a bucket has no remaining eligible work, it cannot block other buckets. No permanent two/three-sample per-parent cap. Bounded discovery queue, one discovery process and up to four evaluators. Rotating parent order; pending exact labels preferred over further discovery.
- The current PE native teacher and all 16 features, dominance/pruning, objective and exact vector labels are unchanged. No approximate/censored vector is accepted as exact. No training or additional experiments are started.
- PE resumes its published deterministic traversal by visit cursor, **not** by serializing the entire DFS stack as PI does. This may replay a prefix; discovery time counts toward the same parent cap. The initial discovery slice is five seconds, increasing after an incomplete traversal to allow it to progress.

## Historical data and safeguards

The supplied settled `expanded_train_v1` archive has 6,660 committed complete vectors. All remain intact in the full folder. For the new PI-restricted training union, 4,444 are eligible (2,216 are preserved but excluded by the stricter catalog-train/alias/holdout policy). Of the eligible labels, 226 meet the new generation-depth/prefix restrictions (r10:60, r11:58, r12:54, r13:54); only those seed the waterline. Other eligible historic labels remain separately identified in the union manifest. New labels have separate native-build provenance; historical IDs are not regenerated. The source files are checked against the old recorded hashes. A changed historical archive or incompatible new build requires review or a new output directory, not silently mixing data.

The training-union manifest pins the old archive's ledger and stream hashes and lists allowed state IDs. It separately lists new complete IDs. Read only those IDs from their committed JSONL streams; never indiscriminately train on every historical record. The older 72-state pilot remains available but is not silently added to this new union. The default output reports `PENDING_E11_REVIEW`; after a run you can independently check structural/provenance consistency with:

```powershell
python "PE-B&B/scripts/verify_pe_depth1_balanced.py"
```

This read-only verifier does not recompute all native teacher costs and does not replace the final E11 research audit. Reports: `summary.json`, `source_census.csv`, `parent_depth_coverage.csv`, `training_union_manifest.json`, `manifest.json` and the atomic `commit_ledger.json`. Preserve all committed JSONL files byte-for-byte; `.gitattributes` disables newline conversion. Native build directories and bytecode are not distributed and will be recreated locally. Avoid committing live build artifacts; preserve local results and checkpoints when installing updates.

`SOURCE_EXHAUSTED` remains possible if eligible published trajectories are genuinely exhausted or every parent has spent its cumulative cap. The scheduler does not claim that a finite source must supply 15 hours of labels. `TIME_BUDGET_REACHED` is normal. Deadline-censored labels remain separately recorded and can be retried when their original vector cap was shortened and sufficient computation remains.

## Installation on a repository with existing data

Back up PE-B&B first. Extract the archive to a temporary directory. Copy `PE-B&B/scripts/`, `PE-B&B/tests/`, `PE-B&B/src/`, and the root PE documentation/CMake files into the corresponding existing folders. Copy the supplied `results/` only if missing or if you have verified the destination matches the supplied historical archive; do not overwrite more recent local campaigns. Do not run from a folder named `PE-B&B_fixed`, since repository-relative imports expect `PE-B&B` and `PI-B&B` at the repository root.
