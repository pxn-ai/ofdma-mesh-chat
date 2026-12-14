// SPDX-License-Identifier: GPL-3.0-or-later
//
// Arena snapshots. A snapshot is the whole ArenaState, coded against a baseline
// the receiver already has (the last snapshot it acknowledged), or against an
// all-zero state for a full snapshot.
//
// Before coding, both sides move the baseline forward by the ticks between the two
// states (every vehicle and shot flies on in a straight line), so a shot that just
// flies on costs nothing and a vehicle costs a few bytes for what changed.
//
// Format: u8 version, varint tick, varint base tick + 1 (0: full), block mask
// (one bit per 32 words), then for each marked block a u32 word mask and a
// zig-zag varint of (new - predicted) for each marked word, wrapping in 32 bits,
// then u32 check (FNV-1a of the decoded state, low half). Little-endian.
#pragma once
#include <cstddef>
#include <cstdint>

#include "arena.h"

namespace ofdma_games {

constexpr int SNAP_VERSION = 1;
constexpr size_t SNAP_MAX = 16 + (sizeof(ArenaState) / 4) * 5 + (sizeof(ArenaState) / 4 / 32) * 4 + 64;

// Returns the coded size, or 0 if cap is too small. base may be null (full).
size_t snap_encode(const ArenaState* cur, const ArenaState* base, uint8_t* out, size_t cap);
// Ticks the snapshot was taken at and coded against (-1: full); 0 ok, -1 bad data.
int snap_peek(const uint8_t* data, size_t len, int32_t* tick, int32_t* base_tick);
// Decodes into out. base must be the state at the snapshot's base tick (null for full).
// 0 ok, -1 bad data, -2 wrong baseline (check failed).
int snap_decode(const ArenaState* base, const uint8_t* data, size_t len, ArenaState* out);

}  // namespace ofdma_games
