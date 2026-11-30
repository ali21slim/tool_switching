# Remediation changelog

## Follow-up

- Add live Router collection interruption and restart verification, per-stream committed digests and a frozen approved-original subset.
- Add controller and worker-tree RSS accounting, worker admission and constrained parallel resource tests.
- Make the worker timeout fixture synchronize on both complete and partial output. Check the actual process identities after termination.
- Record native timing components, share the PE teacher invocation deadline and verify the external watchdog during a blocked native model open.
- Reject trailing overflowing SSP1 fields and tighten duration, size and resume-lease checking on additional interfaces.
- Preserve historical evidence outside build directories. Package frozen metadata, PE E11 executable sources and lightweight verification evidence with per-entry digests.

## First round

- Require verified feasible witnesses for exact optimization. Separate incumbent objectives, fixed teacher bounds, residual proofs and cutoff results.
- Reject malformed diagnostic prefixes and numeric durations. Check incoming remaining jobs, teacher snapshots and restored PI frontiers.
- Bound native PI search caches and retained labels. Share invocation deadlines with standalone C-B&B stages and check expensive lower-bound loops.
- Validate learned scores and candidate choices. Keep strict learned experiment behavior and report opt-in published fallback.
- Make KTNS tool universes explicit and verify PE feature parity at the router boundary.
- Repair imports around the tracked PE E11 modules and validate PE budget lease metadata.
- Hash committed PI journal prefixes and add read-only recovery and standalone dataset verification.
- Consolidate active router readiness controls, restore missing compatibility helpers and fingerprint worker sources and toolchains. Build native Windows Ninja router targets via response files.
- Add independent oracle, malformed-request, checkpoint recovery, resource interruption and learned-policy regression cases.

## Source and test file inventory

### Repository root

- `.gitattributes`

### PE-B&B

- `PE-B&B/scripts/pe_depth1_data.py`
- `PE-B&B/scripts/pe_depth1_store.py`
- `PE-B&B/scripts/pe_expanded_report.py`
- `PE-B&B/scripts/run_pe_depth1_expanded.py`
- `PE-B&B/src/pe_bb.cpp`
- `PE-B&B/src/pe_bb.hpp`
- `PE-B&B/src/pe_bb_main.cpp`
- `PE-B&B/tests/test_pe_bb.cpp`

### PE-B&B_fixed

- `PE-B&B_fixed/scripts/pe_depth1_data.py`
- `PE-B&B_fixed/scripts/pe_depth1_store.py`
- `PE-B&B_fixed/scripts/pe_expanded_report.py`

### PE-B&B_fixxed

- `PE-B&B_fixxed/scripts/pe_depth1_data.py`
- `PE-B&B_fixxed/scripts/pe_depth1_store.py`
- `PE-B&B_fixxed/scripts/pe_expanded_report.py`
- `PE-B&B_fixxed/scripts/run_pe_depth1_expanded.py`

### PI-B&B

- `PI-B&B/scripts/run_pi_depth1_dataset_a1_v1.py`
- `PI-B&B/scripts/run_pi_depth1_online_data_v1.py`
- `PI-B&B/scripts/run_pi_depth1_targeted_11_13.py`
- `PI-B&B/scripts/verify_pi_checkpoint.py` (added)
- `PI-B&B/src/diagnostic_json.hpp`
- `PI-B&B/src/lookahead_probe_main.cpp`
- `PI-B&B/src/paper_ssp/core.hpp`
- `PI-B&B/src/paper_ssp/depth1.hpp`
- `PI-B&B/src/paper_ssp/depth1_main.cpp`
- `PI-B&B/src/paper_ssp/hgs_cbb.hpp`
- `PI-B&B/src/paper_ssp/main.cpp`
- `PI-B&B/src/paper_ssp/mlp.hpp`
- `PI-B&B/src/paper_ssp/mlp_main.cpp`
- `PI-B&B/src/paper_ssp/online_depth1_main.cpp`
- `PI-B&B/src/paper_ssp/students.hpp`
- `PI-B&B/src/paper_ssp/targeted_depth1_main.cpp`
- `PI-B&B/tests/test_pi_depth1_targeted_11_13.py`
- `PI-B&B/tests/test_solver_remediation.py` (added)

### router

- `router/CMakeLists.txt`
- `router/native/cbb.hpp`
- `router/native/learned_order.hpp`
- `router/native/main.cpp`
- `router/native/test_cbb.cpp`
- `router/router_e11_inputs.py`
- `router/router_generation_build.py`
- `router/router_readiness_collection.py`
- `router/router_readiness_data.py`
- `router/run_paired_labels.py`
- `router/run_router_readiness.py`
- `router/tests/test_router_expanded_registry.py` (added)
- `router/tests/test_router_finalization.py`
- `router/tests/test_router_pi_style.py`
- `router/train_router_xgboost.py`

### router_fixed

- `router_fixed/CMakeLists.txt`
- `router_fixed/generation_migration.json` (added)
- `router_fixed/native/cbb.hpp`
- `router_fixed/native/main.cpp`
- `router_fixed/native/test_cbb.cpp`
- `router_fixed/router_generation_build.py` (added)

### router_fixxed

- `router_fixxed/CMakeLists.txt`
- `router_fixxed/native/cbb.hpp`
- `router_fixxed/native/main.cpp`
- `router_fixxed/native/test_cbb.cpp`
