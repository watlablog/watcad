# USD BRep 9701dd0: both cross-section generators index lMaxSpan - 1
# even when GetKnots coalesces an entire interval into a single knot.
set(fillet_source "${source_root}/source/SMLib/src/SmFilletStandardSolver.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${fillet_source}")
file(READ "${fillet_source}" fillet_code)
string(REPLACE "\r\n" "\n" fillet_code "${fillet_code}")
string(SHA256 fillet_hash "${fillet_code}")
if(NOT fillet_hash STREQUAL "14837a8f3a279906470ab9c67478dc2fba316952c8ee41043ec67d8662af175f")
    message(FATAL_ERROR "Review the fillet span guard against the new USD BRep source.")
endif()
set(midpoint "double dMid = (sKnots[lMaxSpan] + sKnots[lMaxSpan-1])/2.0;")
foreach(indent IN ITEMS "      " "        ")
    string(REPLACE "\n${indent}${midpoint}"
        "\n${indent}if (lMaxSpan == 0) return SM_ERR; // WATCAD: no positive knot span\n${indent}${midpoint}"
        fillet_code "${fillet_code}")
endforeach()
set(fillet_copy "${CMAKE_CURRENT_BINARY_DIR}/compat/SmFilletStandardSolver.cpp")
file(CONFIGURE OUTPUT "${fillet_copy}" CONTENT
    "// Modified by WATCAD: reject degenerate fillet spans before indexing.\n${fillet_code}" @ONLY)
list(REMOVE_ITEM kernel_sources "${fillet_source}")
list(APPEND kernel_sources "${fillet_copy}")
