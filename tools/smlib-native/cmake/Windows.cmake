if(NOT MSVC OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(AMD64|amd64|x86_64)$"
   OR NOT CMAKE_CXX_COMPILER_ARCHITECTURE_ID STREQUAL "x64")
    message(FATAL_ERROR "Use the MSVC x64 developer environment with Ninja.")
endif()
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreadedDLL)
target_compile_options(watcad_smlib_settings INTERFACE /EHsc /GR /O2 /bigobj /utf-8 /fp:precise)
target_compile_definitions(watcad_smlib_settings INTERFACE UNICODE _UNICODE _CRT_SECURE_NO_WARNINGS)
