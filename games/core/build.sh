#!/bin/sh
# Builds the game cores library and runs its tests. Same on macOS and Linux:
#   cd games/core && ./build.sh
# The Python side (ofdma_chat/games/cores.py) finds build/libofdma_games.{so,dylib}.
set -e
cd "$(dirname "$0")"
B="${BUILD_DIR:-build}"   # BUILD_DIR=/tmp/ogb when this folder may not run programs
cmake -S . -B "$B" -DCMAKE_BUILD_TYPE=Release ${CMAKE_GENERATOR:+-G "$CMAKE_GENERATOR"}
cmake --build "$B"
cd "$B" && ctest --output-on-failure
