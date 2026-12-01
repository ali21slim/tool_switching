# CMake generated Testfile for 
# Source directory: C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B
# Build directory: C:/Users/jawad/Desktop/Projects/tool_switching/results/deployment_aware_pi_v1/verification/build-pi
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test(ssp_tests "C:/Users/jawad/Desktop/Projects/tool_switching/results/deployment_aware_pi_v1/verification/build-pi/ssp_tests.exe")
set_tests_properties(ssp_tests PROPERTIES  _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;45;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_depth1_tests "C:/Users/jawad/Desktop/Projects/tool_switching/results/deployment_aware_pi_v1/verification/build-pi/ssp_depth1_tests.exe")
set_tests_properties(ssp_depth1_tests PROPERTIES  TIMEOUT "30" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;46;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_pi_depth1_online_tests "C:/Users/jawad/Desktop/Projects/tool_switching/results/deployment_aware_pi_v1/verification/build-pi/ssp_pi_depth1_online_tests.exe")
set_tests_properties(ssp_pi_depth1_online_tests PROPERTIES  TIMEOUT "60" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;48;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
subdirs("pe")
