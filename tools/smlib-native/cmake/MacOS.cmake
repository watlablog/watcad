if(NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "arm64" OR NOT CMAKE_OSX_ARCHITECTURES STREQUAL "arm64"
   OR NOT CMAKE_CXX_COMPILER_ID MATCHES "^(AppleClang|Clang)$")
    message(FATAL_ERROR "Run natively on Apple Silicon with Clang and arm64.")
endif()
set(CMAKE_MACOSX_RPATH ON)
set(CMAKE_BUILD_RPATH "@loader_path")
set(CMAKE_INSTALL_RPATH "@loader_path")
target_compile_options(watcad_smlib_settings INTERFACE
    -O2 -g -fexceptions -frtti -ffp-contract=off
    -Wall -Werror -Wno-missing-braces
    -Wno-inconsistent-missing-override -Wno-overloaded-virtual
    -Wno-unused-but-set-variable -Wno-unused-variable -Wno-parentheses-equality
)
