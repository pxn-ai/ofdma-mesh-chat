// SPDX-License-Identifier: GPL-3.0-or-later
//
// Integer helpers shared by the game cores. Game state never uses floating point,
// so the host and every client compute exactly the same numbers.
#pragma once
#include <cstddef>
#include <cstdint>

#include "sin_table.h"

namespace ofdma_games {

constexpr int32_t FX_ONE = 1 << 16;  // Q16.16 fixed point
constexpr int32_t Q14 = 1 << 14;     // sin/cos results

// Angles: 65536 units per turn.
inline int32_t fx_sin(uint32_t angle) {
    uint32_t i = (angle & 0xFFFF) >> 6;  // 0..1023
    uint32_t q = i >> 8, j = i & 255;
    switch (q) {
    case 0: return kSinQuarter[j];
    case 1: return kSinQuarter[256 - j];
    case 2: return -kSinQuarter[j];
    default: return -kSinQuarter[256 - j];
    }
}
inline int32_t fx_cos(uint32_t angle) { return fx_sin(angle + 16384); }

inline uint64_t isqrt64(uint64_t v) {
    uint64_t r = 0, bit = uint64_t(1) << 62;
    while (bit > v) bit >>= 2;
    while (bit) {
        if (v >= r + bit) {
            v -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return r;
}

inline int32_t clamp32(int32_t v, int32_t lo, int32_t hi) { return v < lo ? lo : v > hi ? hi : v; }
inline int32_t iabs(int32_t v) { return v < 0 ? -v : v; }

// xorshift64*: small, fast, the same everywhere.
struct Rng {
    uint64_t s;
    explicit Rng(uint64_t seed) : s(seed ? seed : 0x9E3779B97F4A7C15ull) {}
    uint64_t next() {
        s ^= s >> 12;
        s ^= s << 25;
        s ^= s >> 27;
        return s * 0x2545F4914F6CDD1Dull;
    }
    uint32_t below(uint32_t n) { return n ? uint32_t((next() >> 32) % n) : 0; }
};

inline uint64_t fnv1a64(const void* data, size_t n, uint64_t h = 0xcbf29ce484222325ull) {
    const uint8_t* p = static_cast<const uint8_t*>(data);
    for (size_t i = 0; i < n; i++) {
        h ^= p[i];
        h *= 0x100000001b3ull;
    }
    return h;
}

}  // namespace ofdma_games
