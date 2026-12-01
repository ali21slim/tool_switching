#!/usr/bin/env bash
set -u
cd /mnt/c/Users/jawad/Desktop/Projects/tool_switching || exit
for p in router 'PI-B&B' 'PE-B&B' 'PE-B&B_fixed' 'PE-B&B_fixxed' router_fixed router_fixxed; do
  d="build/followup/linux-$p"
  log="docs/solver_remediation/evidence/linux-$p.log"
  cmake -S "$p" -B "$d" -DCMAKE_BUILD_TYPE=Release > "$log" 2>&1 &&
    cmake --build "$d" --parallel 4 >> "$log" 2>&1 &&
    ctest --test-dir "$d" --output-on-failure >> "$log" 2>&1
  printf '%s exit %s\n' "$p" "$?"
done
d="build/followup/linux-sanitized"
log="docs/solver_remediation/evidence/linux-sanitized.log"
cmake -S 'PI-B&B' -B "$d" -DCMAKE_BUILD_TYPE=Debug '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer -D_GLIBCXX_ASSERTIONS' > "$log" 2>&1 &&
  cmake --build "$d" --parallel 3 --target ssp_paper ssp_depth1_tests >> "$log" 2>&1 &&
  ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir "$d" -R '^ssp_depth1_tests$' --output-on-failure >> "$log" 2>&1 &&
  ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 SSP_REMEDIATION_PAPER="$PWD/$d/ssp_paper" python3 -B -m unittest discover -s 'PI-B&B/tests' -p test_solver_remediation.py >> "$log" 2>&1
printf 'sanitizers exit %s\n' "$?"
