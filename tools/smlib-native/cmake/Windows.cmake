if(NOT MSVC OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(AMD64|amd64|x86_64)$"
   OR NOT CMAKE_CXX_COMPILER_ARCHITECTURE_ID STREQUAL "x64")
    message(FATAL_ERROR "Use the MSVC x64 developer environment with Ninja.")
endif()
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreadedDLL)
target_compile_options(watcad_smlib_settings INTERFACE /EHsc /GR /O2 /bigobj /utf-8 /fp:precise)
target_compile_definitions(watcad_smlib_settings INTERFACE UNICODE _UNICODE _CRT_SECURE_NO_WARNINGS)

option(WATCAD_CI_SYMBOLS "Generate local PDBs for Windows CI crash reports" OFF)
if(WATCAD_CI_SYMBOLS)
    # Keep optimized release code and only the PDB basename in the binaries.
    set(CMAKE_PDB_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/bin")
    target_compile_options(watcad_smlib_settings INTERFACE /Z7)
    target_link_options(watcad_smlib_settings INTERFACE /DEBUG:FULL /INCREMENTAL:NO
        /OPT:REF /OPT:ICF /PDBALTPATH:%_PDB%)
endif()
