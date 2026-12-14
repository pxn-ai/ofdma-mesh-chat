// SPDX-License-Identifier: GPL-3.0-or-later
//
// Top-down arena battle: physics core. Integer math only (Q16.16 positions and
// speeds, 65536 angle units per turn), 30 ticks per second, so the host and the
// clients step exactly the same way. The host steps with everyone's inputs and
// sends snapshots (see snap.h); clients step the same core to predict their own
// vehicle between snapshots.
//
// The state is plain int32 fields (and wall tiles as bytes): its bytes are its
// snapshot form, little-endian.
#pragma once
#include <cstdint>

namespace ofdma_games {

constexpr int ARENA_VERSION = 1;
constexpr int ARENA_TPS = 30;
constexpr int ARENA_MAX_PLAYERS = 5;
constexpr int ARENA_MAX_BULLETS = 64;
constexpr int ARENA_MAX_POWERUPS = 4;
constexpr int ARENA_FEED = 8;
constexpr int ARENA_W = 40, ARENA_H = 30;  // tiles
constexpr int ARENA_TILE = 32;             // pixels per tile
constexpr int ARENA_VEHICLE_R = 14;        // pixels
constexpr int ARENA_BULLET_R = 3;
constexpr uint8_t TILE_EMPTY = 0, TILE_HARD = 255;  // 1..3: crate hit points

enum ArenaPhase : int32_t { ARENA_COUNTDOWN = 0, ARENA_PLAYING = 1, ARENA_OVER = 2 };
enum ArenaPowerup : int32_t { PU_NONE = 0, PU_HEAL = 1, PU_RAPID = 2, PU_RICOCHET = 3, PU_BOOST = 4, PU_SHIELD = 5 };
enum ArenaButtons : int32_t { BTN_FIRE = 1 };

struct ArenaOptions {
    int32_t players;          // 2..5
    int32_t teams;            // 0 free-for-all, 1 two teams (even and odd seats)
    int32_t countdown_s;      // before anyone moves
    int32_t shrink_start_s;   // the arena starts shrinking after this
    int32_t shrink_len_s;     // and reaches its smallest after this much more
    int32_t time_limit_s;     // most hit points wins after this
    int32_t powerups;         // 0 off
    int32_t crate_percent;    // destructible walls, percent of free tiles
    int32_t ai_mask;          // seats played by the host's AI (bit per seat)
};

struct ArenaInput {
    int32_t throttle;  // -127..127
    int32_t steer;     // -127..127 (positive turns clockwise on screen)
    int32_t buttons;   // BTN_FIRE
    int32_t lag;       // ticks the shooter is behind (0..9): new shots catch up this far
};

struct ArenaVehicle {
    int32_t x, y, vx, vy;  // Q16.16 pixels, pixels per tick
    int32_t angle;         // 0..65535
    int32_t hp;            // 0..100
    int32_t alive;
    int32_t team;
    int32_t cooldown;      // ticks until the next shot
    int32_t shield;        // damage the shield still absorbs
    int32_t rapid, ricochet, boost;  // power-up ticks left
    int32_t kills;
    int32_t place;         // finishing place, 0 while alive
    int32_t drifting;      // sliding sideways this tick (skid marks)
    int32_t last_input;    // packed input (see arena_pack_input)
    int32_t hit_flash;     // ticks since last hit, for the UI
};

struct ArenaBullet {
    int32_t x, y, vx, vy;
    int32_t owner;
    int32_t life;  // ticks left, 0 = free slot
    int32_t bounces, max_bounces;
    int32_t age;
};

struct ArenaPickup {
    int32_t x, y, kind, active;
};

struct ArenaFeed {
    int32_t tick, killer, victim;  // killer -1: the shrinking zone
};

struct ArenaState {
    int32_t version;
    int32_t tick;
    int32_t phase;
    int32_t winner;      // seat, or team (teams mode), -1 none yet
    int32_t rng_lo, rng_hi;
    int32_t zone_r;      // safe zone radius, pixels
    int32_t next_pickup;
    int32_t alive;
    int32_t feed_head;
    ArenaOptions opt;
    ArenaVehicle v[ARENA_MAX_PLAYERS];
    ArenaBullet b[ARENA_MAX_BULLETS];
    ArenaPickup pu[ARENA_MAX_POWERUPS];
    ArenaFeed feed[ARENA_FEED];
    uint8_t tiles[ARENA_W * ARENA_H];
};

void arena_default_options(ArenaOptions* o);
int arena_init(ArenaState* s, const ArenaOptions* o, uint64_t seed);  // 0 ok
void arena_step(ArenaState* s, const ArenaInput in[ARENA_MAX_PLAYERS]);
void arena_ai_input(const ArenaState* s, int seat, ArenaInput* out);  // simple bot
int32_t arena_pack_input(const ArenaInput* in);
void arena_unpack_input(int32_t packed, ArenaInput* out);
uint64_t arena_hash(const ArenaState* s);

}  // namespace ofdma_games
