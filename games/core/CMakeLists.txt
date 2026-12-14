# Game cores for the OFDMA chat app: Ludo rules and AI, arena physics, snapshots.
# One shared library with a C ABI (capi.h), loaded from Python with ctypes.
cmake_minimum_required(VERSION 3.16)
project(ofdma_games CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
# Integer-only cores, but keep the compiler honest anyway.
add_compile_options(-Wall -Wextra -fno-fast-math)

add_library(ofdma_games_core STATIC ludo.cc arena.cc snap.cc)
set_target_properties(ofdma_games_core PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_include_directories(ofdma_games_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})

add_library(ofdma_games SHARED capi.cc)
target_link_libraries(ofdma_games PRIVATE ofdma_games_core)
set_target_properties(ofdma_games PROPERTIES CXX_VISIBILITY_PRESET hidden)

enable_testing()
foreach(t ludo arena snap)
  add_executable(test_${t} tests/test_${t}.cc)
  target_link_libraries(test_${t} PRIVATE ofdma_games_core)
  add_test(NAME ${t} COMMAND test_${t})
endforeach()

install(TARGETS ofdma_games LIBRARY DESTINATION lib RUNTIME DESTINATION bin)
