# CMake generated Testfile for 
# Source directory: C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B
# Build directory: C:/Users/jawad/Desktop/Projects/tool_switching/build/pe-depth1
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test(ssp_tests "C:/Users/jawad/Desktop/Projects/tool_switching/build/pe-depth1/ssp_tests.exe")
set_tests_properties(ssp_tests PROPERTIES  _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;28;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_depth1_tests "C:/Users/jawad/Desktop/Projects/tool_switching/build/pe-depth1/ssp_depth1_tests.exe")
set_tests_properties(ssp_depth1_tests PROPERTIES  TIMEOUT "30" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;35;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_pi_depth1_online_tests "C:/Users/jawad/Desktop/Projects/tool_switching/build/pe-depth1/ssp_pi_depth1_online_tests.exe")
set_tests_properties(ssp_pi_depth1_online_tests PROPERTIES  TIMEOUT "60" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;45;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
add_test(ssp_pe_tests "C:/Users/jawad/Desktop/Projects/tool_switching/build/pe-depth1/ssp_pe_tests.exe")
set_tests_properties(ssp_pe_tests PROPERTIES  TIMEOUT "30" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;62;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PI-B&B/CMakeLists.txt;0;")
