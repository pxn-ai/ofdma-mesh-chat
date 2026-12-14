find_package(PkgConfig)

PKG_CHECK_MODULES(PC_GR_OFDMA_MESH gnuradio-ofdma_mesh)

FIND_PATH(
    GR_OFDMA_MESH_INCLUDE_DIRS
    NAMES gnuradio/ofdma_mesh/api.h
    HINTS $ENV{OFDMA_MESH_DIR}/include
        ${PC_OFDMA_MESH_INCLUDEDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/include
          /usr/local/include
          /usr/include
)

FIND_LIBRARY(
    GR_OFDMA_MESH_LIBRARIES
    NAMES gnuradio-ofdma_mesh
    HINTS $ENV{OFDMA_MESH_DIR}/lib
        ${PC_OFDMA_MESH_LIBDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/lib
          ${CMAKE_INSTALL_PREFIX}/lib64
          /usr/local/lib
          /usr/local/lib64
          /usr/lib
          /usr/lib64
          )

include("${CMAKE_CURRENT_LIST_DIR}/gnuradio-ofdma_meshTarget.cmake")

INCLUDE(FindPackageHandleStandardArgs)
FIND_PACKAGE_HANDLE_STANDARD_ARGS(GR_OFDMA_MESH DEFAULT_MSG GR_OFDMA_MESH_LIBRARIES GR_OFDMA_MESH_INCLUDE_DIRS)
MARK_AS_ADVANCED(GR_OFDMA_MESH_LIBRARIES GR_OFDMA_MESH_INCLUDE_DIRS)
