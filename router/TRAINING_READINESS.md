# Router E11 training-readiness campaign

## Why the first pilot yielded no preferences

The previous audit and `pilot_v1` ledger agree. The launch explicitly selected sizes 8, 10 and 15, capped preprocessing attempts at six and pairs at four, and used a 0.5-second exact cap. The stop reason was `ORIGINAL_LIMIT`. It spent 11.31 of its 120 wall seconds with 290 selectable catalog rows. The scheduler never exhausted its candidate roster.

Four originals reached equal verified UB and certified LB after enriched HGS, including all three 10-job originals attempted. Preprocessing therefore correctly stopped before exact routing. Catanzaro `datB10` and Crama `s2n005` reached routing with published gaps 3 and 6. All four exact subprocesses reached the external watchdog on the shared 0.5-second cap. The saved arms preserve the known starting witnesses and bounds and leave missing nodes and proof times blank. The legacy `run` CLI also inherited the small pilot's defaults when no options were supplied.

The exact backend accepts independently restored, validated snapshots. Each arm checks the original identity, complete snapshot hash and starting witness, UB and LB. The Task 1 enriched HGS is integrated and verified at the published-algorithm level with documented implementation conventions. Author-executable parity remains unverified. The expanded archive uses `CBB_independent_enriched_HGS`; it is separate from the earlier pilot and from any HGS-free diagnostic data.

## Expanded protocol

- Census the full eligible frozen E11 TRAIN roster, with the existing explicit exclusions and alias closure. Rotate across family and original job-count bands, favoring the larger original within each band. The detailed candidate plan and the exact development partition are stored before the first native dispatch.
- Use one Release worker sequentially. Freeze its SHA-256, repository base commit, source digests, per-worker memory limit and preprocessing settings. Preprocess each original once, apart from one recorded retry on an infrastructure failure before a verified snapshot exists. Each exact tier uses fresh independent runs from the same immutable snapshot, in alternating policy order.
- Use common caps of 10, 30 and 120 seconds. Two timeouts permit a promotion. Keep each attempt in the journal and commit only a terminal pair to the paired stream. When the budget leaves a promotion pending, the audit uses the last independently verified complete common tier as a provisional observation. That row still counts only once, and a double timeout adds no preference.
- Reuse committed snapshots and arms on resume. A solver infrastructure failure permits one retry at the same cap. External cutoffs are distinct from native timeouts and observed process exits. Each keeps the available telemetry. The campaign reserves time for shutdown and never dispatches a new tier when it cannot reserve both remaining arms at the common cap.
- Partition frozen TRAIN by original fingerprint using seed 42 and a target 80/20 internal split, stratified by family and size band. Model-selection summaries use the internal training subset. Original E11 validation, test, cross-size and explicit reservations remain excluded.

## Artifacts and commands

The versioned archive is `router/results/cbb_router_dataset_v1/online/readiness_enriched_v1/`. It contains `label_commit.json`, the full attempt history, the terminal pair stream, `candidate_originals.csv`, `training_provenance.json`, and `development_partition.json`. The separate audit path is `router/results/cbb_router_dataset_v1/e11_readiness_v1/`.

Feature CSVs contain the snapshot-time feature dictionary plus original ID, fingerprint and model split for joins. Blank feature values are missing. Wall/CPU and charge fields are seconds. Label CSVs contain nullable observed proof runtimes, censoring, proof and policy indicators, capped charges and published/oracle choices, with end-to-end charges including preprocessing once. The raw native diagnostics and snapshot stay in the archive. Match feature and label tables by fingerprint and use only columns named in `training_schema.json` as predictors.

```powershell
python -B router/run_router_readiness.py start --budget-seconds 480
python -B router/run_router_readiness.py resume --extend-budget-seconds 480
python -B router/run_router_e11.py --archive router/results/cbb_router_dataset_v1/online/readiness_enriched_v1 --output-dir router/results/cbb_router_dataset_v1/e11_readiness_v1
python -B router/train_router_xgboost.py --audit-dir router/results/cbb_router_dataset_v1/e11_readiness_v1 --output-dir router/results/cbb_router_dataset_v1/models/xgboost_v1
```

Resume adds an explicitly bounded amount of cumulative wall time. A rerun of the audit can use a fresh output directory to retain successive reports. The XGBoost command requires NumPy and XGBoost in the training environment, both preference classes in the development TRAIN split, a nonempty internal validation set and at least the project fallback counts. It leaves reserved external cohorts untouched.

## Observed result

**Below the prototype minimum.** The expanded run screened 465 eligible originals across Catanzaro, Crama and Yanasse. The eligible roster had 179 eight-job, 175 nine-job, 69 ten-job and 42 fifteen-job originals. The internal manifest assigns 372 originals to development training and 93 to internal validation.

The campaign spent 452.19 seconds of its 480-second limit. Neither the next complete fresh pair nor the pending longer escalation fit within the remaining dispatch budget. The campaign did not exhaust the roster. It preprocessed 31 originals, proved 13 during preprocessing and obtained 18 independently validated pairs. Of these, 17 identify a solver preference, including 14 in development training and 3 in internal validation. One 10-second pair timed out on both arms and remains provisional pending escalation. One Crama original timed out on both arms at both 10 and 30 seconds, then PI proved at 120 seconds while PE timed out. The audit found no quarantined or unusable pairs.

The 10-second cohort has 17 originals and 16 identifiable comparisons. The published threshold agreed on 13 of 16, and the retrospective capped oracle reduced charged end-to-end time from 77.823 to 72.734 seconds, a descriptive 6.54% difference on this cohort. The 120-second cohort is one original and shows no charged improvement over the published route. Neither cohort supports the 30-original bootstrap minimum. The collected data cover both published route sides and all three families across two job-count bands, but fall below both 100/50 and 50/30 pair/preference targets.
