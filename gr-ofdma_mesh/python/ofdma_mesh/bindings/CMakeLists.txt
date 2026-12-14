# Copyright 2020 Free Software Foundation, Inc.
#
# This file is part of GNU Radio
#
# SPDX-License-Identifier: GPL-3.0-or-later
#

########################################################################
# Check if there is C++ code at all
########################################################################
if(NOT ofdma_mesh_sources)
    message(STATUS "No C++ sources... skipping python bindings")
    return()
endif(NOT ofdma_mesh_sources)

########################################################################
# Check for pygccxml
########################################################################
gr_python_check_module_raw("pygccxml" "import pygccxml" PYGCCXML_FOUND)

include(GrPybind)

########################################################################
# Python Bindings
########################################################################

list(APPEND ofdma_mesh_python_files codec_python.cc blocks_python.cc python_bindings.cc)

gr_pybind_make_oot(ofdma_mesh ../../.. gr::ofdma_mesh "${ofdma_mesh_python_files}")

# copy bindings extension for use in QA test module
add_custom_command(
    TARGET ofdma_mesh_python
    POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:ofdma_mesh_python>
            ${PROJECT_BINARY_DIR}/test_modules/gnuradio/ofdma_mesh/)

install(
    TARGETS ofdma_mesh_python
    DESTINATION ${GR_PYTHON_DIR}/gnuradio/ofdma_mesh
    COMPONENT pythonapi)
