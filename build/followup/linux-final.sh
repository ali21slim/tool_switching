#!/usr/bin/env bash
set -eu
cd /mnt/c/Users/jawad/Desktop/Projects/tool_switching
logs=docs/solver_remediation/evidence
py=build/followup/linux-venv/bin/python
pi="$PWD/build/followup/linux-PI-B&B"
pe="$PWD/build/followup/linux-PE-B&B"
asan="$PWD/build/followup/linux-sanitized"
cmake --build "$pi" --parallel 3 --target ssp_paper >> "$logs/linux-PI-B&B.log" 2>&1
ctest --test-dir "$pi" --output-on-failure >> "$logs/linux-PI-B&B.log" 2>&1
cmake --build "$pe" --parallel 3 --target ssp_pe_depth1 >> "$logs/linux-PE-B&B.log" 2>&1
cmake --build "$asan" --parallel 3 --target ssp_paper >> "$logs/linux-sanitized.log" 2>&1
export SSP_REMEDIATION_ROUTER="$PWD/build/followup/linux-router/ssp_router"
export SSP_REMEDIATION_PAPER="$pi/ssp_paper"
export SSP_TARGETED_TEST_WORKER="$pi/ssp_pi_depth1_targeted"
export PE_DEPTH1_WORKER="$pe/ssp_pe_depth1"
"$py" -B -m pytest -q -p no:cacheprovider 'PI-B&B/tests/test_campaign_resources.py' 'PI-B&B/tests/test_solver_remediation.py' 'PI-B&B/tests/test_pi_depth1_targeted_11_13.py' 'PE-B&B/tests/test_pe_depth1.py::Native::test_native_timeouts_and_invalid_snapshot' > "$logs/python-linux-final-contract.log" 2>&1
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 SSP_REMEDIATION_PAPER="$asan/ssp_paper" "$py" -B -m unittest discover -s 'PI-B&B/tests' -p test_solver_remediation.py > "$logs/linux-sanitized-interfaces.log" 2>&1
cat "$logs/python-linux-final-contract.log" "$logs/linux-sanitized-interfaces.log"
