# PE-B&B

| Plan | Entry points | Tests and results |
| --- | --- | --- |
| 1. Published prefix-extension solver | [C++ API](src/pe_bb.hpp), [solver](src/pe_bb.cpp), [JSON CLI](src/pe_bb_main.cpp) | [Native tests](tests/test_pe_bb.cpp), [implementation report](results/pe_bb_implementation_v1/IMPLEMENTATION_REPORT.md) |
| 2. CPU-optimized Depth-1 collection | [Python controller](scripts/run_pe_depth1.py), [C++ worker](src/pe_depth1_main.cpp), [archive store](scripts/pe_depth1_store.py), [data validation](scripts/pe_depth1_data.py) | [Python tests](tests/test_pe_depth1.py), [pilot archives and report](results/pe_depth1_dataset_v1/online/optimized_v1/IMPLEMENTATION_REPORT.md) |
| 3. Read-only E11 audit | [Audit runner](results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py) | [Audit tests](results/pe_depth1_dataset_v1/e11_audit/test_pe_e11.py), [report and output links](results/pe_depth1_dataset_v1/e11_audit/REPORT.md) |

Run these commands from the repository root. The PE build uses the shared SSP instance and solver library in [PI-B&B](../PI-B%26B/CMakeLists.txt). The collector and audit also use the shared benchmark catalog, frozen PI E11 split, and archive utilities from that project.

```powershell
cmake -S 'PE-B&B' -B build/pe-depth1 -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/pe-depth1
ctest --test-dir build/pe-depth1 --output-on-failure
python -B 'PE-B&B/scripts/run_pe_depth1.py' dry-run
python -B 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py'
```

Install Pillow to regenerate the audit figures. Set `PE_DEPTH1_WORKER` to the built worker's absolute path before running the generator's native integration tests.

```powershell
$env:PE_DEPTH1_WORKER = (Resolve-Path 'build/pe-depth1/ssp_pe_depth1.exe').Path
python -B -m unittest discover -s 'PE-B&B/tests' -p 'test_pe_depth1.py'
python -B -m unittest discover -s 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit'
```
