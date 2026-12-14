// SPDX-License-Identifier: GPL-3.0-or-later
#include "capi.h"

#include "arena.h"
#include "ludo.h"
#include "snap.h"

using namespace ofdma_games;

#if defined(_WIN32)
#define OFG_EXPORT __declspec(dllexport)
#else
#define OFG_EXPORT __attribute__((visibility("default")))
#endif

extern "C" {

OFG_EXPORT int ofg_abi_version(void) { return 1; }

OFG_EXPORT int ofg_ludo_state_size(void) { return int(sizeof(LudoState)); }
OFG_EXPORT int ofg_ludo_options_size(void) { return int(sizeof(LudoOptions)); }
OFG_EXPORT void ofg_ludo_default_options(void* o) { ludo_default_options(static_cast<LudoOptions*>(o)); }
OFG_EXPORT int ofg_ludo_init(void* s, const void* o) {
    return ludo_init(static_cast<LudoState*>(s), static_cast<const LudoOptions*>(o));
}
OFG_EXPORT int ofg_ludo_roll(void* s, int v) { return ludo_apply_roll(static_cast<LudoState*>(s), v); }
OFG_EXPORT int ofg_ludo_legal(const void* s, int32_t* out) {
    return ludo_legal_moves(static_cast<const LudoState*>(s), out);
}
OFG_EXPORT int ofg_ludo_move(void* s, int t) { return ludo_apply_move(static_cast<LudoState*>(s), t); }
OFG_EXPORT int ofg_ludo_ai(const void* s, int level, uint64_t seed) {
    return ludo_ai_pick(static_cast<const LudoState*>(s), level, seed);
}
OFG_EXPORT int ofg_ludo_square(int c, int p) { return ludo_square(c, p); }
OFG_EXPORT uint64_t ofg_ludo_hash(const void* s) { return ludo_hash(static_cast<const LudoState*>(s)); }

OFG_EXPORT int ofg_arena_state_size(void) { return int(sizeof(ArenaState)); }
OFG_EXPORT int ofg_arena_options_size(void) { return int(sizeof(ArenaOptions)); }
OFG_EXPORT void ofg_arena_default_options(void* o) { arena_default_options(static_cast<ArenaOptions*>(o)); }
OFG_EXPORT int ofg_arena_init(void* s, const void* o, uint64_t seed) {
    return arena_init(static_cast<ArenaState*>(s), static_cast<const ArenaOptions*>(o), seed);
}
OFG_EXPORT void ofg_arena_step(void* s, const int32_t* packed) {
    ArenaInput in[ARENA_MAX_PLAYERS];
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) arena_unpack_input(packed[i], &in[i]);
    arena_step(static_cast<ArenaState*>(s), in);
}
OFG_EXPORT int32_t ofg_arena_ai_input(const void* s, int seat) {
    ArenaInput in;
    arena_ai_input(static_cast<const ArenaState*>(s), seat, &in);
    return arena_pack_input(&in);
}
OFG_EXPORT uint64_t ofg_arena_hash(const void* s) { return arena_hash(static_cast<const ArenaState*>(s)); }

OFG_EXPORT int ofg_snap_max(void) { return int(SNAP_MAX); }
OFG_EXPORT int ofg_snap_encode(const void* cur, const void* base, uint8_t* out, int cap) {
    return int(snap_encode(static_cast<const ArenaState*>(cur), static_cast<const ArenaState*>(base), out,
                           size_t(cap < 0 ? 0 : cap)));
}
OFG_EXPORT int ofg_snap_peek(const uint8_t* d, int len, int32_t* tick, int32_t* base_tick) {
    return snap_peek(d, size_t(len), tick, base_tick);
}
OFG_EXPORT int ofg_snap_decode(const void* base, const uint8_t* d, int len, void* out) {
    return snap_decode(static_cast<const ArenaState*>(base), d, size_t(len), static_cast<ArenaState*>(out));
}

}  // extern "C"
