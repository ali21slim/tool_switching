#!/usr/bin/env bash
set -u
cd /mnt/c/Users/jawad/Desktop/Projects/tool_switching
out="$PWD/build/remediation"
for name in 'PI-B&B' 'PE-B&B' 'PE-B&B_fixed' 'PE-B&B_fixxed' router router_fixed router_fixxed; do
  target="$out/linux-$name"
  log="$out/linux-$name.log"
  if cmake -S "$name" -B "$target" -G 'Unix Makefiles' -DCMAKE_BUILD_TYPE=Release > "$log" 2>&1 &&
     cmake --build "$target" --parallel 4 >> "$log" 2>&1; then
    ctest --test-dir "$target" --output-on-failure >> "$log" 2>&1
    printf '%s ctest exit %s\n' "$name" "$?"
  else
    printf '%s build failed\n' "$name"
  fi
done
target="$out/linux-sanitizers"
log="$out/linux-sanitizers.log"
if cmake -S 'PI-B&B' -B "$target" -G 'Unix Makefiles' -DCMAKE_BUILD_TYPE=Debug \
    '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer -D_GLIBCXX_ASSERTIONS' > "$log" 2>&1 &&
   cmake --build "$target" --parallel 3 --target ssp_paper ssp_depth1_tests >> "$log" 2>&1; then
  ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir "$target" --output-on-failure -R '^ssp_depth1_tests$' >> "$log" 2>&1
  printf 'sanitized ctest exit %s\n' "$?"
  ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 SSP_REMEDIATION_PAPER="$target/ssp_paper" \
    python3 -B -m unittest discover -s 'PI-B&B/tests' -p 'test_solver_remediation.py' >> "$log" 2>&1
  printf 'sanitized CLI regression exit %s\n' "$?"
else
  printf 'sanitizer build failed\n'
fi
