# Reproduce the Depth-1 student benchmark

Run from the repository root with Python 3.13.14 and a C++17 compiler available to CMake. The benchmark uses the exact existing E11 assignments and checks the normalized instance hashes.

The published Extra Trees model files use Git LFS. Run `git lfs pull` to retrieve the fitted Python and native artifacts after cloning.

```powershell
$studentPython = 'C:\Users\jawad\Desktop\Projects\tool_switching\.tools\students-venv\Scripts\python.exe'
& $studentPython -m pip install numpy==2.5.0 scipy==1.18.1 scikit-learn==1.9.1 joblib==1.6.0 xgboost==3.4.1
& $studentPython -m pip install torch==2.12.0+cpu --index-url https://download.pytorch.org/whl/cpu
& $studentPython -m pip install cmake ninja
$env:Path = (Split-Path $studentPython) + [IO.Path]::PathSeparator + $env:Path
$env:CMAKE_GENERATOR = 'Ninja'
& $studentPython -m zipfile -e results/e11_depth1_training_inputs.zip .
& $studentPython -B scripts/fetch_benchmarks.py
& $studentPython -B scripts/prepare_benchmarks.py
& $studentPython -B -u scripts/run_pi_depth1_students_v1.py train 2>&1 | Tee-Object -FilePath results/pi_depth1_students_v1/train_console.log
& $studentPython -B -u scripts/run_pi_depth1_students_v1.py benchmark 2>&1 | Tee-Object -FilePath results/pi_depth1_students_v1/benchmark_console.log
& $studentPython -B scripts/run_pi_depth1_students_v1.py report
& $studentPython -B -m unittest discover -s tests -p test_pi_depth1_students_v1.py -v
```

The benchmark builds the Release `ssp_paper` target, runs saved-state parity and small objective checks, and uses the exact original E11 test IDs with the default published PI per-solve settings. A same-configuration rerun resumes from saved rows. To collect independent timings, preserve the existing results and use a fresh copy of the result directory with its frozen model artifacts.

`ssp_paper` accepts a JSON line containing `mode="paper_pi"`, `instance`, and `branching_policy`. The default `pi` requires no artifact. The other four policies take `model_path` pointing to their native artifact.

## Portable model format

All integers and IEEE-754 floating values are little-endian. Each file begins with eight bytes `SSPSTU1\0`, a uint32 policy ID (1 SVMRank, 2 XGBoost, 3 Extra Trees, 4 MLP), and a uint32 dimension of 31. The 31 feature names follow as uint32 byte lengths plus ASCII bytes.

- SVMRank and MLP store 31 float64 means and 31 positive float64 scales. SVMRank then stores 31 float64 weights. MLP stores row-major float64 weights and output biases for each of the fixed 31→64→32→1 layers, with ReLU between layers.
- XGBoost stores a float32 base score, then the tree list. Extra Trees stores the tree list directly. The list begins with a uint32 tree count. Each tree begins with a uint32 node count and has 20-byte records of three int32 values (feature index, left child, right child) and a float64 split threshold or leaf value. The root has index zero and a feature of −1 marks a leaf.
- Tree feature inputs are rounded to float32, matching both frameworks. XGBoost uses strict less-than splits and sequential float32 accumulation. Extra Trees uses less-than-or-equal splits and the mean of its float64 leaf outputs.
- SVMRank and MLP maximize scores. The tree models minimize predicted log cost. Exact ties prefer the published PI job, then the smallest original job ID.
