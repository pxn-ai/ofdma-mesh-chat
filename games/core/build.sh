#!/bin/sh
# Builds the game cores library and runs its tests. Same command on macOS and Linux:
#   cd games/core && ./build.sh
# The Python side (ofdma_chat/games/cores.py) finds build/libofdma_games.{so,dylib}.
set -e
cd "$(dirname "$0")"
B="${BUILD_DIR:-build}"   # BUILD_DIR=/tmp/ogb when this folder may not run programs

# macOS 26 and later: RadioConda's linker (ld64 956) cannot read the SDK's
# libSystem.tbd ("unknown architecture arm64e.x1"), so with RadioConda active
# the link fails on memcpy and friends. Python loads this library through a
# plain C API, so unlike gr-ofdma_mesh it needs no RadioConda C++ runtime:
# build it with Apple's clang, linker and SDK alone, and drop the conda flags.
# The compiler goes on the cmake line too: an old build/ keeps its cached
# compiler and ignores CXX, while a new CMAKE_CXX_COMPILER makes cmake reset it.
MAC_ARGS=""
if [ "$(uname)" = "Darwin" ]; then
    unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS
    export CXX=/usr/bin/clang++
    SDKROOT="$(xcrun --show-sdk-path)"
    export SDKROOT
    MAC_ARGS="-DCMAKE_CXX_COMPILER=$CXX -DCMAKE_OSX_SYSROOT=$SDKROOT"
fi

cmake -S . -B "$B" -DCMAKE_BUILD_TYPE=Release $MAC_ARGS ${CMAKE_GENERATOR:+-G "$CMAKE_GENERATOR"}
cmake --build "$B"
cd "$B" && ctest --output-on-failure
