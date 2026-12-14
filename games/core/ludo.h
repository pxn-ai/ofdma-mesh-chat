// SPDX-License-Identifier: GPL-3.0-or-later
//
// Ludo rules core. Pure state machine: the host rolls the die (with its own random
// numbers) and sends each roll and move; every station applies them here and ends
// with the same board. The state is plain int32 fields, so its bytes are its wire
// form and its hash is the same everywhere.
//
// Board: 52 squares around, colour c starts on square 13*c. A token's progress p is
// -1 in base, 0..50 on the track (relative to its own start), 51..55 in its home
// column and 56 when home. Squares 0, 13, 26, 39 (starts) are always safe; 8, 21,
// 34, 47 (stars) are safe with the safe-squares rule.
#pragma once
#include <cstdint>

namespace ofdma_games {

constexpr int LUDO_BASE = -1;
constexpr int LUDO_LAST_TRACK = 50;
constexpr int LUDO_HOME = 56;
constexpr int LUDO_VERSION = 1;

struct LudoOptions {
    int32_t players;              // 2..4 (2: colours 0 and 2; 3: 0, 1, 2; 4: all)
    int32_t enter_on_one;         // a 1 also brings a token out (default: six only)
    int32_t safe_squares;         // star squares are safe too
    int32_t team_play;            // 4 players: colours 0+2 against 1+3
    int32_t move_timer_s;         // seconds per turn, 0 = none (the host enforces it)
    int32_t capture_bonus;        // a capture gives another roll
    int32_t three_sixes_forfeit;  // a third six in a row ends the turn
    int32_t exact_finish;         // home needs the exact count
    int32_t blockades;            // two tokens of one colour block opponents
    int32_t bonus_six;            // a six gives another roll
    int32_t home_bonus;           // getting a token home gives another roll
};

enum LudoPhase : int32_t { LUDO_ROLL = 0, LUDO_MOVE = 1, LUDO_OVER = 2 };

enum LudoEventKind : int32_t {
    LUDO_EV_NONE = 0,
    LUDO_EV_ROLLED = 1,   // die rolled, a move is due
    LUDO_EV_PASS = 2,     // die rolled, no move possible: next player
    LUDO_EV_FORFEIT = 3,  // third six: next player
    LUDO_EV_MOVED = 4,    // a token moved (see captured, extra)
    LUDO_EV_TIMEOUT = 5,  // reserved for the host's move timer
};

struct LudoEvent {
    int32_t kind;
    int32_t color;
    int32_t token;
    int32_t from;
    int32_t to;
    int32_t die;
    int32_t captured;  // bit (4*colour + token) for each token sent back to base
    int32_t extra;     // 1 if the same player rolls again
};

struct LudoState {
    int32_t version;
    LudoOptions opt;
    int32_t active[4];   // colour is playing in this match
    int32_t tok[4][4];   // progress of each token
    int32_t turn;        // colour to play
    int32_t phase;       // LudoPhase
    int32_t die;         // last roll
    int32_t sixes;       // sixes in a row this turn
    int32_t move_no;     // rolls and moves applied so far
    int32_t rank[4];     // 0 still playing, else finishing place 1..4
    int32_t nfinished;
    int32_t winner_mask; // colours that won (two in team play)
    LudoEvent last;
};

void ludo_default_options(LudoOptions* o);
int ludo_init(LudoState* s, const LudoOptions* o);                // 0 ok, -1 bad options
int ludo_apply_roll(LudoState* s, int value);                     // legal move count, -1 if not allowed now
int ludo_legal_moves(const LudoState* s, int32_t out_tokens[4]);  // count
int ludo_apply_move(LudoState* s, int token);                     // 0 ok, -1 illegal
int ludo_ai_pick(const LudoState* s, int level, uint64_t seed);   // token, -1 if none
int ludo_square(int color, int progress);                         // board square 0..51, -1 off the track
int ludo_is_safe(const LudoState* s, int square);
uint64_t ludo_hash(const LudoState* s);

}  // namespace ofdma_games
