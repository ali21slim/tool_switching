# Tool switching experiments

| Experiment | Report |
| --- | --- |
| PE E11 dataset audit | [Report](PE-B%26B/results/pe_depth1_dataset_v1/e11_balanced_v1/REPORT.md) |
| PE students | [Report](PE-B%26B/results/pe_depth1_students_v1/REPORT.md) |
| Retrained PI students | [Report](PI-B%26B/results/pi_depth1_students_expanded_v1/REPORT.md) |
| C-B&B with learned PI and PE | [Report](router/results/cbb_students_v1/REPORT.md) |
| C-B&B with learned PI only | [Report](router/results/cbb_pi_only_v1/REPORT.md) |

Each benchmark report links to the per-solve CSV and the frozen benchmark manifest. Use original instance IDs for paired comparisons and keep the cohorts and solver caps from each report. The model and data manifests pin the fitted artifacts, feature order, and training split.

## Reproducing training

Use Python 3.11 or newer with NumPy, SciPy, scikit-learn, joblib, PyTorch, XGBoost, and psutil. The run environments are recorded alongside the student reports. From the repository root, extract the archived PE completed-label streams before PE training. Extraction writes the two original streams, so use a checkout where those paths are empty or their hashes already match the E11 union.

```powershell
python -m zipfile -e 'PE-B&B/results/pe_depth1_dataset_v1/e11_balanced_v1/training_labels.zip' 'PE-B&B/results/pe_depth1_dataset_v1'
python -B scripts/run_ssp_students.py pe train
python -B scripts/run_ssp_students.py pi train
```

The compressed PE archive restores the byte ranges referenced by the audited training manifest. Repeating the full collection-provenance audit also requires the local PE campaign journals. The large PE Extra Trees artifacts can be regenerated with the PE training command.

## Running the native benchmarks

Build C++17 Release targets `ssp_paper` and `ssp_pe` from `PE-B&B` under `_student_build/pe`, and `ssp_router` from `router` under `_student_build/router`. For example, on Windows with MinGW on PATH:

```powershell
cmake -S 'PE-B&B' -B '_student_build/pe' -G 'MinGW Makefiles' -DCMAKE_BUILD_TYPE=Release
cmake --build '_student_build/pe' --target ssp_paper ssp_pe
cmake -S router -B '_student_build/router' -G 'MinGW Makefiles' -DCMAKE_BUILD_TYPE=Release
cmake --build '_student_build/router' --target ssp_router
```

The benchmark runners validate existing run manifests before resume. For new timings, use a separate checkout or move the corresponding saved result directory outside the runner's output path. The C-B&B PI-only analysis reuses the complete pair journals from the C-B&B benchmark. The committed CSVs and reports preserve the published measurements for analysis.
