# Codex Task: Verify and Finalize the Router Data-Generation Pipeline

## Objective

The Router E11 audit and current diagnostic collection are documented in `REPORT(6).md`.

Your task is limited to **finalizing the reusable PI/PE router data-generation pipeline**, testing it, performing a dry run, and returning exact launch and resume commands.

Do not expand the research scope.

### Explicit scope

Do these three things:

1. Verify that the reusable router generation pipeline is implemented and can run beyond the previous diagnostic campaign.
2. Run the relevant automated tests and a genuine no-generation dry run; fix any pipeline defects that prevent a reliable campaign.
3. Return the exact, verified one-line command to launch generation for a user-selected number of hours, plus the exact resume command.

**Do not**:
- Re-run or redesign the Router E11 audit.
- Reconcile or reinterpret the E11 statistical results unless a specific pipeline defect makes a source artifact unusable.
- Launch real data generation, even for a short pilot.
- Train XGBoost, MLP, or any other model.
- Build model-training pipelines.
- Tune the routing threshold or change the PI/PE routing methodology.
- Change the frozen E11 split, reserved cohorts, existing archives, or solver algorithms.
- Start another broad research or benchmark campaign.

---

## 1. Inspect the existing implementation

Read `REPORT(6).md` for the current collection protocol and provenance. Then inspect the actual repository implementation, including:

- The latest router paired-runtime generator and its command-line parser.
- The preprocessing and route-eligibility stage.
- Post-preprocessing snapshot serialization and restoration.
- PI and PE solver launchers and timeout handling.
- Paired-run scheduling and common-cap escalation.
- The archive, manifest, commit ledger, and resume logic.
- Existing tests and dry-run support.
- The latest output directory and campaign configuration.

Do not assume that a feature exists merely because it is described in a report. Verify it in code and exercise it.

Produce a concise checklist showing each required capability, the implementation location, and its verification result.

---

## 2. Required generation-pipeline behavior

The pipeline must support the existing diagnostic protocol without changing its semantics.

### 2.1 Eligible source instances

- Use eligible frozen E11 TRAIN originals only by default.
- Frozen E11 TRAIN assignments take precedence over generic catalog validation/test labels.
- Exclude frozen E11 VALIDATION and TEST originals.
- Exclude explicit holdouts, reserved parents, cross-size cohorts, and their aliases.
- Deduplicate at the original/parent level.
- Preserve frozen split files and all previous archives.
- Record eligibility and exclusion provenance.
- Do not silently enroll an excluded original to increase the sample count.

Do not alter the eligibility policy already implemented and agreed for Task 2. Verify that the generator actually applies it.

### 2.2 Preprocessing and paired PI/PE execution

For every selected original:

1. Run the existing diagnostic preprocessing pipeline.
2. If preprocessing proves optimality, record that result and do not create a routing pair.
3. Otherwise, save an immutable post-preprocessing state containing the incumbent, UB, valid LB, gap, and all solver-relevant state.
4. Restore that exact state independently for PI and PE.
5. Verify snapshot hashes and critical fields before each arm.
6. Ensure mutable solver state is not shared between arms.
7. Run paired arms sequentially by default to avoid CPU contention.
8. Use the same common timeout cap for both arms.
9. Record solver order and all relevant configuration/provenance.

Do not change PI-B&B or PE-B&B logic, pruning, exactness, or solver parameters except where required to correct an implementation bug in the existing launcher.

### 2.3 Timeout and escalation behavior

Verify the existing agreed paired-cap protocol:

- Initial common cap: 10 seconds per solver.
- If both arms time out, escalate to 30 seconds per solver.
- If both arms time out again, escalate to 120 seconds per solver, subject to the user's wall-clock campaign budget.
- If a pair becomes identifiable, stop escalation.
- If both arms time out at the maximum cap, retain it as doubly censored with no invented winner.

If the repository's current protocol contains a different explicitly approved configuration, preserve that configuration and explain the difference; do not silently overwrite established campaign settings.

If safe solver checkpoints are unavailable, rerun both arms from the same immutable post-preprocessing snapshot at the larger common cap. Keep earlier attempts as escalation history, not independent originals.

Distinguish a solver timeout from a crash, watchdog kill, invalid output, and proof-verification failure.

### 2.4 Runtime and label integrity

For every arm, persist at least:

- Original ID and canonical parent ID.
- Snapshot hash.
- Pipeline variant (`CBB_without_HGS`).
- Solver identity/build/commit and configuration.
- Common cap.
- Actual observed wall time.
- Timeout/censoring indicator.
- Proof status and independently verified objective when proved.
- Explored nodes and available final telemetry.
- Exit code and termination reason.
- Whether the run was resumed or restarted.

Keep observed runtime separate from charged runtime. A timeout's charged time may equal the cap, but its actual proof time remains unknown.

A double timeout must never receive an invented PI/PE preference.

Include preprocessing exactly once in each hypothetical end-to-end route cost.

### 2.5 Campaign duration

The runner must expose a user-configurable wall-clock duration, preferably:

`--max-wall-hours FLOAT`

It must accept fractional and whole hours, for example:

- `--max-wall-hours 1`
- `--max-wall-hours 3.5`
- `--max-wall-hours 15`
- `--max-wall-hours 24`

Requirements:

- Reject zero, negative, NaN, and infinite values.
- Use a monotonic clock for deadline enforcement.
- Treat the budget as total campaign wall time, including setup, preprocessing, solver execution, commits, and shutdown.
- Reserve the final two minutes for graceful shutdown/checkpointing, or a smaller sensible reserve for short campaigns.
- Stop scheduling new originals when the shutdown reserve begins.
- Safely finish or cancel active work, commit completed records, and write the final manifest.
- Return a clear termination reason such as `TIME_BUDGET_REACHED`, `SOURCE_EXHAUSTED`, or `QUOTAS_MET`.

If the current runner already exposes an equivalent duration option, retain its established spelling and document it. Do not add a duplicate flag unnecessarily.

### 2.6 Checkpointing, resume, and Windows safety

Verify and, only if necessary, fix:

- Durable append/commit behavior.
- Atomic manifest/checkpoint updates.
- Unique temporary filenames.
- Serialized manifest/ledger writes or an explicit lock.
- Windows-safe file replacement.
- A campaign lock preventing concurrent writers to the same output directory.
- Idempotent commits.
- Duplicate-pair prevention.
- Recovery from an interrupted process.
- Resume from committed offsets without repeating completed pairs.
- Preservation of queue position, source cursor, escalation history, and relevant scheduler state.

Do not overwrite the existing pilot archives or frozen split files.

---

## 3. Fix only defects that block reliable generation

If a required capability is missing or broken, implement the smallest targeted correction.

Examples include:

- The command-line duration flag is absent or not enforced.
- The campaign scheduler stops after a pilot-sized number of originals unintentionally.
- The generator cannot enumerate the eligible TRAIN roster.
- Paired arms do not restore the same immutable state.
- Escalation does not apply the same cap to both arms.
- A double timeout is incorrectly assigned a preference.
- Resume repeats already committed pairs.
- A concurrent writer can corrupt the ledger or manifest.
- Windows atomic replacement fails.
- Graceful shutdown loses completed records.
- The runner's dry-run mode starts real solver work.

Do not change the research protocol to work around an engineering defect. Do not weaken exclusions, proof checks, or paired comparability.

---

## 4. Tests to run

Run the relevant existing test suite and add targeted tests only where coverage is missing.

At minimum, verify:

1. Frozen E11 TRAIN eligibility precedence and exclusions.
2. Alias/parent deduplication.
3. Preprocessing-proof versus route-eligible handling.
4. Snapshot serialization and exact restoration.
5. PI/PE state isolation.
6. Common-cap paired execution.
7. 10/30/120-second escalation, or the repository's already-approved cap configuration.
8. Correct double-timeout handling with nullable preference.
9. Crash/watchdog versus solver-timeout classification.
10. Correct observed and charged runtime fields.
11. Preprocessing counted exactly once in end-to-end charges.
12. Durable commits and Windows-safe atomic replacement.
13. Resume without duplicate completed pairs.
14. Wall-hour parsing, monotonic deadline, and shutdown reserve.
15. Campaign lock and protection against concurrent writers.

Use synthetic fixtures and mocks for timeout, crash, escalation, and resume behavior. Do not consume real benchmark instances just to test bookkeeping.

Report the exact test commands and pass/fail results.

---

## 5. Perform a genuine dry run

After tests pass, run the actual generation command in its no-generation/dry-run mode.

The dry run must:

- Parse the same arguments as a real campaign.
- Load and enumerate the eligible TRAIN source roster.
- Apply frozen split, holdout, reserved-parent, cross-size, and alias exclusions.
- Show the selected output directory and pipeline variant.
- Show worker count and timeout/escalation configuration.
- Show the requested wall-clock budget and shutdown reserve.
- Show how many originals are eligible and how scheduling would begin.
- Validate that the output directory can be initialized without overwriting existing archives.
- Confirm the resume/checkpoint paths.
- Exit without launching preprocessing, PI, PE, or any other expensive solver execution.
- Not write fake completed pairs or labels.

If the current `--dry-run` implementation does not guarantee these properties, fix it before using it.

Include the exact dry-run command and a short excerpt of its output in the final report.

---

## 6. Return exact launch and resume commands

The final response must contain copy-pasteable commands verified against the implemented parser. Do not guess filenames or flag spellings.

### Launch command

Provide one command that:

- Uses the eligible frozen E11 TRAIN split.
- Uses the approved diagnostic `CBB_without_HGS` pipeline.
- Uses the intended versioned output directory, separate from prior pilot archives.
- Uses the approved paired timeout/escalation settings.
- Exposes the wall-clock budget through `--max-wall-hours`.
- Uses a documented worker setting.
- Is executable from the repository root.

Use 15 hours as the example duration, but make clear that I can change only the numeric value to choose another duration.

### Resume command

Provide a second command that:

- Points to the same campaign/output directory.
- Resumes from committed state.
- Does not duplicate completed pairs.
- Accepts a new wall-clock budget for the resumed session, if supported.
- Preserves the same split, protocol, pipeline variant, and solver configuration.

### Other useful commands

Also provide:
- The exact `--help` command.
- The exact dry-run command.
- The exact command to inspect campaign status/progress, if the implementation supports one.

Do not run the real launch or resume command.

---

## 7. Deliverables

Return:

1. A capability checklist: implemented, fixed, tested, or blocked.
2. The exact source files inspected and modified.
3. A concise list of targeted fixes made.
4. Test commands and results.
5. The exact dry-run command and output summary.
6. The exact one-line production launch command with `--max-wall-hours 15`.
7. The exact resume command.
8. The exact status/progress command, if available.
9. Any remaining genuine blocker that prevents a safe generation run.

Do not produce another broad research report. Do not train models. Do not launch data generation.

**Success criterion:** The reusable Router PI/PE data-generation pipeline is verified, its tests pass, its dry run proves that it will select the correct eligible training sources without running solvers, and I receive exact launch/resume commands so I can start a campaign for any duration I choose.
