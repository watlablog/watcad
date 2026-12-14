cmake_minimum_required(VERSION 3.25)

# M0 builds the unmodified native kernel on the local Apple Silicon Mac.
# This is independent of NVIDIA's Packman/premake build and Python/USD stack.
if(NOT CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
    message(FATAL_ERROR "This M0 build supports a macOS host only.")
endif()
if(NOT DEFINED CMAKE_OSX_ARCHITECTURES)
    set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "M0 target architecture")
endif()
if(NOT DEFINED CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "M0 build configuration")
endif()

project(watcad_smlib_native LANGUAGES CXX)

if(CMAKE_CROSSCOMPILING OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "arm64")
    message(FATAL_ERROR "Run this build natively on Apple Silicon.")
endif()
if(NOT CMAKE_OSX_ARCHITECTURES STREQUAL "arm64")
    message(FATAL_ERROR "M0 requires CMAKE_OSX_ARCHITECTURES=arm64.")
endif()
if(CMAKE_CONFIGURATION_TYPES OR NOT CMAKE_BUILD_TYPE STREQUAL "Release")
    message(FATAL_ERROR "M0 requires a single-configuration Release build.")
endif()
if(NOT CMAKE_CXX_COMPILER_ID MATCHES "^(AppleClang|Clang)$")
    message(FATAL_ERROR "M0 requires the macOS Clang toolchain.")
endif()

get_filename_component(watcad_root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(WATCAD_USD_BREP_SOURCE_DIR "${watcad_root}/usd-brep" CACHE PATH
    "Official USD BRep checkout used by the M0 build")
set(expected_commit "9701dd0cf4b8f4fe379290b3032e9407deb220df")
find_package(Git REQUIRED)
execute_process(
    COMMAND "${GIT_EXECUTABLE}" -C "${WATCAD_USD_BREP_SOURCE_DIR}" rev-parse HEAD
    RESULT_VARIABLE git_status OUTPUT_VARIABLE source_commit
    ERROR_VARIABLE git_error OUTPUT_STRIP_TRAILING_WHITESPACE
)
if(NOT git_status EQUAL 0 OR NOT source_commit STREQUAL expected_commit)
    message(FATAL_ERROR
        "Expected USD BRep commit ${expected_commit}; got '${source_commit}'. ${git_error}")
endif()
execute_process(
    COMMAND "${GIT_EXECUTABLE}" -C "${WATCAD_USD_BREP_SOURCE_DIR}" diff --quiet HEAD
    RESULT_VARIABLE source_diff
)
if(NOT source_diff EQUAL 0)
    message(FATAL_ERROR "M0 requires unmodified tracked USD BRep source files.")
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_CXX_VISIBILITY_PRESET default)
set(CMAKE_VISIBILITY_INLINES_HIDDEN OFF)
set(CMAKE_MACOSX_RPATH ON)
set(CMAKE_BUILD_RPATH "@loader_path")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/bin")
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/bin")
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# Match the release definitions and macOS warning policy in upstream's
# premake5.lua / premake5-utils.lua. Do not define SM_USE_TBB or its allocator
# variant: the upstream macOS build without OpenUSD also omits those dependencies.
add_library(watcad_smlib_settings INTERFACE)
target_compile_definitions(watcad_smlib_settings INTERFACE
    NDEBUG NOMINMAX SM_GRAPHICS_CALLBACKS=1
)
target_compile_options(watcad_smlib_settings INTERFACE
    -O2 -g -fexceptions -frtti -ffp-contract=off
    -Wall -Werror -Wno-missing-braces
    -Wno-inconsistent-missing-override -Wno-overloaded-virtual
    -Wno-unused-but-set-variable -Wno-unused-variable -Wno-parentheses-equality
)

set(source_root "${WATCAD_USD_BREP_SOURCE_DIR}")
file(GLOB kernel_sources CONFIGURE_DEPENDS "${source_root}/source/SMLib/src/*.cpp")
file(GLOB api_sources CONFIGURE_DEPENDS "${source_root}/source/SM_API/src/*.cpp")
file(GLOB test_sources CONFIGURE_DEPENDS "${source_root}/tests/prog_test/src/*.cpp")
list(REMOVE_ITEM test_sources "${source_root}/tests/prog_test/src/prog_test_app.cpp")
if(NOT kernel_sources OR NOT api_sources OR NOT test_sources)
    message(FATAL_ERROR "The USD BRep checkout is missing required native sources.")
endif()
if(NOT IS_DIRECTORY "${source_root}/TestFiles/pt_TestFiles")
    message(FATAL_ERROR "The checkout is missing the official prog_test fixtures.")
endif()

add_library(SMLib SHARED ${kernel_sources})
target_include_directories(SMLib PUBLIC "${source_root}/source/SMLib/inc")
target_link_libraries(SMLib PUBLIC watcad_smlib_settings)

add_library(SM_API SHARED ${api_sources})
target_include_directories(SM_API PUBLIC "${source_root}/source/SM_API/inc")
target_compile_definitions(SM_API PRIVATE SM_API_EXPORTS)
target_link_libraries(SM_API PUBLIC SMLib)

add_library(prog_test SHARED ${test_sources})
target_include_directories(prog_test PUBLIC "${source_root}/tests/prog_test/inc")
target_link_libraries(prog_test PUBLIC SMLib)

add_executable(prog_test_app "${source_root}/tests/prog_test/src/prog_test_app.cpp")
target_link_libraries(prog_test_app PRIVATE prog_test)

add_executable(sm_api_boolean_bounds_example
    "${source_root}/Examples/SM_API/boolean_bounds.cpp"
)
target_compile_definitions(sm_api_boolean_bounds_example PRIVATE
    SM_BOOLEAN_BOUNDS_EXAMPLE_STANDALONE
)
target_link_libraries(sm_api_boolean_bounds_example PRIVATE SM_API)

enable_testing()
add_test(NAME primitives
    COMMAND "${CMAKE_COMMAND}" -E env
        --unset=DYLD_LIBRARY_PATH --unset=DYLD_FALLBACK_LIBRARY_PATH
        DYLD_PRINT_LIBRARIES=1
        $<TARGET_FILE:prog_test_app> --suite primitives
)
set_tests_properties(primitives PROPERTIES
    WORKING_DIRECTORY "${source_root}/tests/prog_test"
    RUN_SERIAL TRUE
)
add_test(NAME boolean_bounds
    COMMAND "${CMAKE_COMMAND}" -E env
        --unset=DYLD_LIBRARY_PATH --unset=DYLD_FALLBACK_LIBRARY_PATH
        DYLD_PRINT_LIBRARIES=1
        $<TARGET_FILE:sm_api_boolean_bounds_example>
)
set_tests_properties(boolean_bounds PROPERTIES RUN_SERIAL TRUE)

message(STATUS "M0: USD BRep ${source_commit}, Release, arm64, no USD/Python/TBB")

# Optional M1 Python bridge. The original M0 configuration remains independent
# of Python. Install the extension and both kernel libraries together so an
# installed package can run without the source build tree on its loader path.
option(WATCAD_BUILD_PYTHON "Build WATCAD's minimal Python geometry bridge" OFF)
if(WATCAD_BUILD_PYTHON)
    find_package(Python 3.12 EXACT COMPONENTS Interpreter Development.Module REQUIRED)
    find_package(pybind11 CONFIG REQUIRED)
    pybind11_add_module(_watcad_native NO_EXTRAS "${CMAKE_CURRENT_LIST_DIR}/bridge.cpp")
    target_link_libraries(_watcad_native PRIVATE SM_API)
    target_compile_definitions(_watcad_native PRIVATE WATCAD_KERNEL_COMMIT="${source_commit}")
    set_target_properties(_watcad_native SMLib SM_API PROPERTIES
        INSTALL_RPATH "@loader_path"
    )
    install(TARGETS _watcad_native SMLib SM_API
        LIBRARY DESTINATION watcad COMPONENT python
    )
endif()
