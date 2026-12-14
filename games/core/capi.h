// SPDX-License-Identifier: GPL-3.0-or-later
//
// Plain C entry points for the game cores, for Python (ctypes) and anything else.
// States are caller-owned buffers of ofg_*_state_size() bytes.
#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int ofg_abi_version(void);

int ofg_ludo_state_size(void);
int ofg_ludo_options_size(void);
void ofg_ludo_default_options(void* opts);
int ofg_ludo_init(void* st, const void* opts);
int ofg_ludo_roll(void* st, int value);
int ofg_ludo_legal(const void* st, int32_t* out4);
int ofg_ludo_move(void* st, int token);
int ofg_ludo_ai(const void* st, int level, uint64_t seed);
int ofg_ludo_square(int color, int progress);
uint64_t ofg_ludo_hash(const void* st);

int ofg_arena_state_size(void);
int ofg_arena_options_size(void);
void ofg_arena_default_options(void* opts);
int ofg_arena_init(void* st, const void* opts, uint64_t seed);
void ofg_arena_step(void* st, const int32_t* packed_inputs5);
int32_t ofg_arena_ai_input(const void* st, int seat);  // packed
uint64_t ofg_arena_hash(const void* st);

int ofg_snap_max(void);
int ofg_snap_encode(const void* cur, const void* base, uint8_t* out, int cap);
int ofg_snap_peek(const uint8_t* data, int len, int32_t* tick, int32_t* base_tick);
int ofg_snap_decode(const void* base, const uint8_t* data, int len, void* out);

#ifdef __cplusplus
}
#endif
