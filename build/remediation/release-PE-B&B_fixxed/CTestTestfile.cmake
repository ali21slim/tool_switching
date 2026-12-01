# CMake generated Testfile for 
# Source directory: C:/Users/jawad/Desktop/Projects/tool_switching/PE-B&B_fixxed
# Build directory: C:/Users/jawad/Desktop/Projects/tool_switching/build/remediation/release-PE-B&B_fixxed
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test(ssp_pe_tests "C:/Users/jawad/Desktop/Projects/tool_switching/build/remediation/release-PE-B&B_fixxed/ssp_pe_tests.exe")
set_tests_properties(ssp_pe_tests PROPERTIES  TIMEOUT "30" _BACKTRACE_TRIPLES "C:/Users/jawad/Desktop/Projects/tool_switching/PE-B&B_fixxed/CMakeLists.txt;33;add_test;C:/Users/jawad/Desktop/Projects/tool_switching/PE-B&B_fixxed/CMakeLists.txt;0;")
subdirs("shared")
