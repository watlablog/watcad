cmake_minimum_required(VERSION 3.25)

# Keep M0 runnable without Python. The wheel build selects the bridge explicitly.
if(CMAKE_HOST_APPLE AND NOT DEFINED CMAKE_OSX_ARCHITECTURES)
    set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "macOS target architecture")
endif()
if(NOT DEFINED CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build configuration")
endif()
project(watcad_smlib_native LANGUAGES CXX)
include(cmake/Common.cmake)
option(WATCAD_BUILD_PYTHON "Build WATCAD's Python geometry bridge" OFF)
option(WATCAD_FORCE_NARROW_TAGS "Exercise 32-bit kernel tags on a 64-bit long host" OFF)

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
    message(FATAL_ERROR "WATCAD requires unmodified tracked USD BRep source files.")
endif()

# Include only files tracked at the verified revision. Ignore upstream build
# products outside the inputs, but reject untracked headers in include paths.
set(source_root "${WATCAD_USD_BREP_SOURCE_DIR}")
execute_process(
    COMMAND "${GIT_EXECUTABLE}" -C "${source_root}" ls-files --others --
        source/SMLib/inc source/SM_API/inc source/SMLib/src source/SM_API/src
    OUTPUT_VARIABLE unexpected COMMAND_ERROR_IS_FATAL ANY
)
if(unexpected)
    message(FATAL_ERROR "Unexpected untracked kernel inputs: ${unexpected}")
endif()
file(GLOB kernel_sources CONFIGURE_DEPENDS "${source_root}/source/SMLib/src/*.cpp")
file(GLOB api_sources CONFIGURE_DEPENDS "${source_root}/source/SM_API/src/*.cpp")
if(NOT kernel_sources OR NOT api_sources)
    message(FATAL_ERROR "The USD BRep checkout is missing required native sources.")
endif()

# Use the same guarded solver on LP64 and LLP64. Never edit the pinned checkout.
include(cmake/FilletSpan.cmake)

add_library(SMLib SHARED ${kernel_sources})
target_include_directories(SMLib PUBLIC "${source_root}/source/SMLib/inc")
target_link_libraries(SMLib PUBLIC watcad_smlib_settings)

add_library(SM_API SHARED ${api_sources})
target_include_directories(SM_API PUBLIC "${source_root}/source/SM_API/inc")
target_compile_definitions(SM_API PRIVATE SM_API_EXPORTS)
target_link_libraries(SM_API PUBLIC SMLib)

if(MSVC)
    # Match the upstream Windows projects. Each DLL has its own StdAfx.h
    # and export definitions. Do not share either header with the bridge.
    foreach(kernel_target IN ITEMS SMLib SM_API)
        target_precompile_headers(${kernel_target} PRIVATE
            "${source_root}/source/${kernel_target}/inc/StdAfx.h")
    endforeach()
endif()

message(STATUS "USD BRep ${source_commit}, Release, ${CMAKE_SYSTEM_NAME}/${CMAKE_SYSTEM_PROCESSOR}")
enable_testing()
if(NOT WATCAD_BUILD_PYTHON)
    file(GLOB test_sources CONFIGURE_DEPENDS "${source_root}/tests/prog_test/src/*.cpp")
    list(REMOVE_ITEM test_sources "${source_root}/tests/prog_test/src/prog_test_app.cpp")
    if(NOT test_sources OR NOT IS_DIRECTORY "${source_root}/TestFiles/pt_TestFiles")
        message(FATAL_ERROR "The checkout is missing the official prog_test fixtures.")
    endif()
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

else()
    find_package(Python 3.12 EXACT COMPONENTS Interpreter Development.Module REQUIRED)
    find_package(pybind11 CONFIG REQUIRED)
    pybind11_add_module(_watcad_native NO_EXTRAS "${CMAKE_CURRENT_LIST_DIR}/bridge.cpp")
    target_link_libraries(_watcad_native PRIVATE SM_API)
    target_compile_definitions(_watcad_native PRIVATE WATCAD_KERNEL_COMMIT="${source_commit}")
    if(WATCAD_FORCE_NARROW_TAGS)
        target_compile_definitions(_watcad_native PRIVATE WATCAD_FORCE_NARROW_TAGS=1)
    endif()
    install(TARGETS _watcad_native SMLib SM_API
        LIBRARY DESTINATION watcad COMPONENT python
        RUNTIME DESTINATION watcad COMPONENT python
    )
    install(FILES "${source_root}/LICENSE" DESTINATION watcad/licenses RENAME USD-BRep-Apache-2.0.txt COMPONENT python)
    install(FILES "${watcad_root}/THIRD_PARTY_NOTICES.md" DESTINATION watcad/licenses COMPONENT python)
endif()

# Keep this independent of Python and kernel compilation.
add_executable(watcad_tag_tests tag_tests.cpp)
add_test(NAME watcad_tags COMMAND watcad_tag_tests)
option(WATCAD_TEST_FILLET "Check degenerate fillet rails alongside the CI wheel" OFF)
if(WATCAD_TEST_FILLET)
    add_executable(watcad_fillet_tests fillet_tests.cpp)
    target_link_libraries(watcad_fillet_tests PRIVATE SMLib)
    add_test(NAME watcad_fillet_span COMMAND watcad_fillet_tests)
    set_tests_properties(watcad_fillet_span PROPERTIES TIMEOUT 15)
    if(WATCAD_BUILD_PYTHON)
        add_dependencies(_watcad_native watcad_fillet_tests)
    endif()
endif()
if(WATCAD_BUILD_PYTHON)
    install(FILES "${CMAKE_CURRENT_LIST_DIR}/pybind11-LICENSE.txt" DESTINATION watcad/licenses COMPONENT python)
endif()
