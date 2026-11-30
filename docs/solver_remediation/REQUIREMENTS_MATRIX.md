# Requirements matrix

The first-round matrix below is historical. The follow-up verified C05 live recovery during both a preprocessing operation and an exact PI arm. H02 now has real two-worker admission and aggregate termination evidence on Windows and Ubuntu. H03, H04 and H05 retain the partial coverage described in the [follow-up report](REMEDIATION_REPORT.md) and [interface matrix](INTERFACE_VALIDATION_MATRIX.md). N01 through N04 have preserved evidence and a verified source distribution.

| Issue | Acceptance criterion | Implementation and regression evidence | Status |
| --- | --- | --- | --- |
| C01 | Reject unverified optimization bounds and bad permutations | `paper_ssp/main.cpp`, `core.hpp`, router native handlers. `test_verified_global_incumbents_and_cutoffs`, `test_forged_snapshot_and_resource_limits`. | Verified |
| C01 | Global proof carries a valid incumbent | Independent magazine DP in `PE-B&B/tests/test_pe_bb.cpp`; public CLI tests. | Verified |
| C01 | Preserve arbitrary fixed teacher cutoffs | `frozen_dfs`, teacher comparisons and cutoff regression. | Verified |
| C02 | Separate residual and global completion | `test_residual_witness_scope` covers full and improving residual states and outside witness. | Verified |
| C02 | Resource interruption and cutoff semantics | `test_malformed_state_and_limits`, `test_verified_global_incumbents_and_cutoffs`. | Verified |
| C02 | Update proof consumers | Fresh parent certification consumes `global_optimality_proven`; frozen teacher comparisons use completion. | Verified for active paths |
| C03 | Recover imports and CLI entry points | Local E11 sources in the tracked results subdirectories. Verified by imports, help and pytest. | Verified |
| C03 | Miniature generation, validation and report | `test_pe_depth1_expanded.py`, `test_pe_e11.py`. | Verified |
| C03 | Legacy archive can replay under recorded sources | Current-source test rejects the different fingerprint. Isolated verification with six exact source files from the recorded revision passed on 6,660 rows. | Verified under pinned sources |
| C04 | Preserve and attest historical evidence | `verify_pi_checkpoint.py`, original Git blob SHA, report and verified completed-only copy. | Verified |
| C04 | Detect corruption and interruption | `CheckpointTests`, `test_resume_rejects_hash_mismatch_before_truncating_any_tail`, atomic replacement and restart tests. | Verified |
| C04 | Resume without duplicate labeling | Existing targeted restart and durable replacement tests. Historical campaign missing four journals. | Verified for recoverable campaigns |
| C05 | Preserve native published and learned arms | `router/native/main.cpp`, `learned_order.hpp`, router and oracle tests. | Verified |
| C05 | Readiness controls and compatible data ingestion | Canonical readiness collector, expanded registry and trainer split tests. | Verified |
| C05 | Worker build and cache invalidation | `router_generation_build.py`, source/toolchain fingerprint test, scratch rebuild. | Verified |
| C05 | Full separate native campaign with real process interruption and resume | Native paired fixture plus simulated controller interruption and replay. | Partial |
| H01 | Preserve deterministic, feasible magazine representations | `MagazineUniverse`, independent magazine DP and full-universe PE schedule tests. | Verified |
| H01 | Teacher/deployment parity and dominance | Router feature comparisons and exhaustive optimized PE dominance swaps. | Verified for tested states |
| H02 | Stop unchecked memo, labels and bounds growth | Shared PI Engine caps and disabled-cache oracle runs. | Verified |
| H02 | Safe memory interruption and censored labels | Paper PI, router PI/PE memory tests and targeted vector outcome tests. | Verified |
| H02 | Complete cross-platform resource accounting | Windows process containment and native POSIX address-space support exist. Uniform aggregate worker measurements unavailable. | Partial |
| H03 | Shared deadlines and interruption safety | C-B&B and router stage deadline tests, paper PI/PE time limits and targeted vector censoring. | Verified for tested paths |
| H03 | End-to-end timings for every phase and feature | Legacy timing retained, full per-phase accounting and model interruption remain open. | Partial |
| H04 | Reject malformed prefixes and residual state before access | `validate_jobs`, remaining partition and restored frontier checks. Malformed state regressions. | Verified for tested paths |
| H04 | Targeted sanitizer execution | Ubuntu ASan/UBSan test runs specified in `TEST_RESULTS.md`. | See test results |
| H05 | Reject malformed/non-finite times and document zero | `parse_seconds`, `wall_seconds`, native CLI regression and Python budget tests. | Verified for tested APIs |
| H05 | Audit every legacy config and conversion | Older campaigns and lesser-used CLIs have partial coverage. | Partial |
| H06 | Validate learned choices and preserve complete partitions | Shared candidate/scorer validation, PI membership checks, PE order checks, oracle alternative ordering. | Verified |
| H06 | Strict failure, safe fallback and diagnostics | `test_missing_model_strict_vs_explicit_fallback`, `test_published_learned_and_nonfinite_scores`. | Verified |
| Cross-cutting | Fresh native configurations and independent oracle | Windows and Ubuntu Release, Debug and targeted sanitizer results. 350 seeded instances and independent bound/dominance checks. | See test results |
| Cross-cutting | Historical artifact preservation | Original SHA-256 checks and tracked diff review. | Verified for named artifacts and tracked files |
