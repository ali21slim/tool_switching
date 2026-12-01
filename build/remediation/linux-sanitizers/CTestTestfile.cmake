# CMake generated Testfile for 
# Source directory: /mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B
# Build directory: /mnt/c/Users/jawad/Desktop/Projects/tool_switching/build/remediation/linux-sanitizers
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test(ssp_tests "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/build/remediation/linux-sanitizers/ssp_tests")
set_tests_properties(ssp_tests PROPERTIES  _BACKTRACE_TRIPLES "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;45;add_test;/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_depth1_tests "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/build/remediation/linux-sanitizers/ssp_depth1_tests")
set_tests_properties(ssp_depth1_tests PROPERTIES  TIMEOUT "30" _BACKTRACE_TRIPLES "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;46;add_test;/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_pi_depth1_online_tests "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/build/remediation/linux-sanitizers/ssp_pi_depth1_online_tests")
set_tests_properties(ssp_pi_depth1_online_tests PROPERTIES  TIMEOUT "60" _BACKTRACE_TRIPLES "/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;48;add_test;/mnt/c/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
subdirs("pe")
