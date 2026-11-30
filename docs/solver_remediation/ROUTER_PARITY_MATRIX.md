# Router parity

| Area | router | router_fixed | router_fixxed |
| --- | --- | --- | --- |
| CMake and native C-B&B | Shared PI core, PE feature header, learned-aware tests | Shared PI core, published policies | Same native sources as router_fixed before remediation |
| Native algorithms | Published PI, PE and PIH, HGS, plus PI and PE student callbacks | Published PI, PE and PIH, HGS | Published PI, PE and PIH, HGS |
| Python native wrapper | Verified snapshot, optional student artifact | Verified snapshot | Verified snapshot |
| Router policy comparison and training | Threshold and router XGBoost research tools | Same tool entry points | Same tool entry points |
| Build automation | Release builder exists | No automatic builder module | Same automatic builder source as router |
| Readiness | Frozen E11 TRAIN, early stop at preferred target | Finalization controls, historical entry point | Format 4 approved TRAIN extension, per-invocation auto budgets, optional stop at readiness |
| Additional tests | Native feature-path coverage and PI-style controls | Core and readiness tests | Expanded registry and PI-style tests |

Use the original router directory as canonical. Its native callbacks and student request interface are the existing deployment integration. Bring over the expanded readiness path and the associated specification, partition and collection checks as a unit. Keep the other directories and historical formats available for reproduction.

## Source comparison at the starting revision

| Paths | Difference relative to `router/` |
| --- | --- |
| `native/cbb.hpp`, `native/main.cpp`, `native/test_cbb.cpp`, `CMakeLists.txt` | Both alternatives omitted native model setup, routing-to-student callbacks, PE feature-header includes and learned-path tests |
| `native/learned_order.hpp` | Present in the original router only |
| `native/enriched_hgs.hpp`, `native/test_hgs.cpp` | Identical |
| `run_cbb.py` | Original `run_exact_from_snapshot` accepted a student artifact and forwarded policy/model fields |
| `router_generation_build.py`, `generation_migration.json` | Original and expanded had matching files. Fixed referenced both resources without shipping them |
| `run_router_readiness.py`, `router_readiness_collection.py` | Different controller defaults, worker setup, readiness predicates and invocation-budget handling |
| `router_readiness_data.py`, `router_e11_inputs.py`, `run_paired_labels.py`, `train_router_xgboost.py` | Expanded version handles approved training-extension identity, input validation, memory headroom and training ingestion |
| `paired_journal.py`, `paired_metrics.py`, `router_e11_metrics.py`, `router_e11_report.py`, `router_policy_comparison.py`, `run_router_e11.py` | Identical across the three variants |
| `feature_schema.json`, `router_example_schema.json` | Identical across the three variants |
| `test_router_finalization.py`, `test_router_pi_style.py`, `test_router_expanded_registry.py` | Expanded-specific tests cover auto setup, source identity, expanded registry and continuation after readiness |
| `test_paired_labels.py`, `test_router.py`, `test_router_e11.py`, `test_router_readiness.py` | Identical across the three variants |

## Reconciliation and compatibility

- Keep the original native PI/PE student loader, candidate feature order, diagnostics, native HGS and threshold-based algorithm routing. Learned algorithm selection and learned branching remain separate mechanisms.
- Use expanded format 4 for new expanded readiness invocations. Its enrollment uses the existing approved PI training registry and preserves the frozen split of extension rows through feature, label and training tables. Earlier formats keep their frozen roster rules.
- Preserve the latest stop-at-readiness option and continuation behavior, per-invocation auto budget, host campaign lock, journal resume and finalization.
- Include transitive PI/PE and local native sources, CMake files, compiler identity and build options in the worker stamp. Rebuild cleanly after source or cached toolchain changes. A changed compiler environment requires a new build directory for CMake configuration.
- Keep stricter frozen-worker and source comparisons. Use the recorded revision and environment for a historical campaign whose source lock differs. The archived manifests remain unchanged.
- Restore the fixed variant's missing build and migration dependencies so its Python test suite can collect.

The Windows and Ubuntu native builds verified all three configurations. The canonical Python suite tests readiness stop and continuation, validated snapshots, both exact arms, checkpoint resume and no-leakage registry enrollment. The isolated automatic worker build exercises ordinary reuse and PI/PE source invalidation. See [test results](TEST_RESULTS.md) for observed counts and remaining coverage.
