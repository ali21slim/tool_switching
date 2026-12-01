#!/usr/bin/env bash
set -u
cd /mnt/c/Users/jawad/Desktop/Projects/tool_switching || exit
py="build/followup/linux-venv/bin/python"
logs="docs/solver_remediation/evidence"
export SSP_REMEDIATION_PAPER="$PWD/build/followup/linux-PI-B&B/ssp_paper"
export SSP_REMEDIATION_ROUTER="$PWD/build/followup/linux-router/ssp_router"
export SSP_TARGETED_TEST_WORKER="$PWD/build/followup/linux-PI-B&B/ssp_pi_depth1_targeted"
export PE_DEPTH1_WORKER="$PWD/build/followup/linux-PE-B&B/ssp_pe_depth1"
"$py" -B -m pytest -q -p no:cacheprovider 'PI-B&B/tests/test_campaign_resources.py' 'PI-B&B/tests/test_solver_remediation.py' 'PI-B&B/tests/test_pi_depth1_targeted_11_13.py' > "$logs/python-linux-targeted.log" 2>&1
printf 'PI and watchdog exit %s\n' "$?"
"$py" -B -m pytest -q -p no:cacheprovider 'PE-B&B/tests' 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/test_pe_e11.py' > "$logs/python-linux-pe.log" 2>&1
printf 'PE exit %s\n' "$?"
watchdog="$logs/linux-watchdog-repetitions.log"
: > "$watchdog"
for _ in {1..10}; do
  "$py" -B -m pytest -q -p no:cacheprovider 'PE-B&B/tests/test_pe_depth1.py::Native::test_contained_worker_timeout_stops_process_tree' >> "$watchdog" 2>&1 || exit
done
"$PE_DEPTH1_WORKER" </dev/null > /dev/null 2>&1 || true
build/followup/linux-PE-B\&B/ssp_pe_tests > "$logs/oracle-linux.csv"
printf 'Oracle exit %s\n' "$?"
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 SSP_REMEDIATION_PAPER="$PWD/build/followup/linux-sanitized/ssp_paper" "$py" -B -m unittest discover -s 'PI-B&B/tests' -p test_solver_remediation.py > "$logs/linux-sanitized-interfaces.log" 2>&1
printf 'Sanitized interfaces exit %s\n' "$?"
