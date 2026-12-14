#!/usr/bin/env bash
# Build, install and test gr-ofdma_mesh in the active RadioConda environment.
#
#   source /path/to/radioconda/bin/activate
#   ./build.sh            # configure, build, install, run the tests
#   ./build.sh --no-test  # skip the tests
#
# macOS 26 and later: RadioConda's own linker (ld64 956) cannot read the SDK's
# libSystem.tbd ("unknown architecture arm64e.x1"), and RadioConda's clang
# passes a libLTO path that Apple's new linker refuses. So on macOS this uses
# Apple's clang and linker, but RadioConda's libc++ headers and library, so the
# module and GNU Radio share one C++ runtime.
set -euo pipefail

if [ -z "${CONDA_PREFIX:-}" ]; then
    echo "Activate RadioConda first: source <radioconda>/bin/activate" >&2
    exit 1
fi
cd "$(dirname "$0")"

if [ "$(uname)" = "Darwin" ]; then
    export CC=/usr/bin/clang
    export CXX=/usr/bin/clang++
    SDKROOT="$(xcrun --show-sdk-path)"
    export SDKROOT
    export CFLAGS="-O2"
    export CXXFLAGS="-O2 -nostdinc++ -isystem $CONDA_PREFIX/include/c++/v1"
    export LDFLAGS="-nostdlib++ -L$CONDA_PREFIX/lib -lc++ -Wl,-rpath,$CONDA_PREFIX/lib"
fi

cmake -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_INSTALL_PREFIX="$CONDA_PREFIX" -DCMAKE_PREFIX_PATH="$CONDA_PREFIX" -DLIB_SUFFIX=""
cmake --build build
cmake --install build

if [ "${1:-}" != "--no-test" ]; then
    (cd build && ctest --output-on-failure)
fi
echo "Done. Restart GNU Radio Companion to see the [OFDMA Mesh] blocks."
