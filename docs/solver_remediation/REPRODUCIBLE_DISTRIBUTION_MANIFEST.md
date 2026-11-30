# N02 source distribution

`scripts/build_reproducible_source_zip.py` packages the working-tree source and tests under `tool_switching/`. It includes both catalog/input trees and the following frozen enrollment dependencies at their original paths.

| Required input | Consumers |
| --- | --- |
| `PI-B&B/results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv` | PI, PE and Router enrollment |
| `PI-B&B/results/pi_depth1_students_v1/solver_benchmark_manifest.json` | Original 100-instance holdout and split verification |
| `PI-B&B/results/pi_depth1_cross_size_2h_v1/benchmark_manifest.json`, `cohort.csv`, `cohort_extension.csv`, `solver_results.csv` | Frozen catalog identity and exclusions. The small cross-size results table is an enrollment input because it supplies excluded identities |
| `PI-B&B/results/pi_depth1_mlp_campaign_v1/split_manifest.json` | Historical validation/test and quarantine exclusions |
| `PI-B&B/data/catalog.csv` and normalized instances | Instance IDs, frozen hashes, dimensions and inputs |
| Optional reserved-parent and approved training-extension files at their recorded paths | Included when present |
| PE E11 Python source in each project variant | Explicitly required even though its established path is under `results/` |

The packager records the base revision, byte count and SHA-256 for every file in embedded `SOURCE_MANIFEST.json`. It checks the complete ZIP member list and every member digest after writing. Member order and ZIP timestamps are deterministic. Input bytes and original provenance paths are retained.

Large experiment outputs, compiled targets, caches and archived model weights are excluded. Historical replay and retraining may require the original committed label streams, source locks, selected cases, model artifacts and other result inputs. The distribution carries enough frozen material to reproduce registry eligibility and run self-contained correctness tests. Historical-artifact tests keep their existing provenance checks.

Full student training also needs generated dataset indexes and their corresponding label archives. For example, the balanced PE training-union manifest is about 41 MB and its compressed labels about 35 MB. These are separate archived inputs. The source ZIP keeps the code and enrollment contracts that verify them. An extracted copy reproduced 902 approved originals in both the PE roster and Router preflight. [Extracted distribution smoke test](evidence/extracted-distribution-smoke.log)

```powershell
python -B scripts/build_reproducible_source_zip.py build/followup/distribution/tool_switching_without_results.zip
python -B scripts/build_reproducible_source_zip.py build/followup/distribution/tool_switching_without_results.zip --verify
```

Lightweight raw evidence is stored under [evidence](evidence/). The verified completed-only PI dataset is stored separately under `artifacts/recovered_pi/` with its hash in [historical artifact hashes](evidence/historical_artifact_hashes.json). The original historical checkpoint remains preserved and non-resumable because four journals are unavailable.
