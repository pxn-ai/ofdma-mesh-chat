// SPDX-License-Identifier: GPL-3.0-or-later
#include "ludo.h"

#include <cstring>

#include "fixed.h"

namespace ofdma_games {

static_assert(sizeof(LudoState) % 4 == 0, "LudoState must be int32 fields only");

void ludo_default_options(LudoOptions* o) {
    std::memset(o, 0, sizeof(*o));
    o->players = 4;
    o->safe_squares = 1;
    o->capture_bonus = 1;
    o->three_sixes_forfeit = 1;
    o->exact_finish = 1;
    o->bonus_six = 1;
    o->home_bonus = 1;
}

int ludo_square(int color, int p) {
    if (p < 0 || p > LUDO_LAST_TRACK) return -1;
    return (13 * color + p) % 52;
}

int ludo_is_safe(const LudoState* s, int sq) {
    if (sq < 0) return 1;
    if (sq % 13 == 0) return 1;
    return s->opt.safe_squares && sq % 13 == 8;
}

static bool teammates(const LudoState* s, int a, int b) {
    return a == b || (s->opt.team_play && (a & 1) == (b & 1));
}

static int count_at(const LudoState* s, int color, int sq) {
    int n = 0;
    for (int t = 0; t < 4; t++)
        if (ludo_square(color, s->tok[color][t]) == sq) n++;
    return n;
}

static bool blocked_for(const LudoState* s, int color, int sq) {
    if (!s->opt.blockades) return false;
    for (int c = 0; c < 4; c++)
        if (s->active[c] && !teammates(s, c, color) && count_at(s, c, sq) >= 2) return true;
    return false;
}

static bool can_enter(const LudoState* s, int die) { return die == 6 || (s->opt.enter_on_one && die == 1); }

// Where the token lands, or -2 if it can't move.
static int target(const LudoState* s, int color, int t, int die) {
    int p = s->tok[color][t];
    if (p == LUDO_HOME) return -2;
    if (p == LUDO_BASE) {
        if (!can_enter(s, die)) return -2;
        if (blocked_for(s, color, ludo_square(color, 0))) return -2;
        return 0;
    }
    int q = p + die;
    if (q > LUDO_HOME) {
        if (s->opt.exact_finish) return -2;
        q = LUDO_HOME;
    }
    for (int k = p + 1; k <= q && k <= LUDO_LAST_TRACK; k++)
        if (blocked_for(s, color, ludo_square(color, k))) return -2;
    return q;
}

int ludo_init(LudoState* s, const LudoOptions* o) {
    if (o->players < 2 || o->players > 4) return -1;
    if (o->team_play && o->players != 4) return -1;
    std::memset(s, 0, sizeof(*s));
    s->version = LUDO_VERSION;
    s->opt = *o;
    static const int kActive[3][4] = {{1, 0, 1, 0}, {1, 1, 1, 0}, {1, 1, 1, 1}};
    for (int c = 0; c < 4; c++) {
        s->active[c] = kActive[o->players - 2][c];
        for (int t = 0; t < 4; t++) s->tok[c][t] = LUDO_BASE;
    }
    s->turn = 0;
    s->phase = LUDO_ROLL;
    return 0;
}

int ludo_legal_moves(const LudoState* s, int32_t out[4]) {
    if (s->phase != LUDO_MOVE) return 0;
    int n = 0;
    for (int t = 0; t < 4; t++)
        if (target(s, s->turn, t, s->die) != -2) out[n++] = t;
    return n;
}

static bool player_done(const LudoState* s, int c) {
    for (int t = 0; t < 4; t++)
        if (s->tok[c][t] != LUDO_HOME) return false;
    return true;
}

static void next_turn(LudoState* s) {
    s->sixes = 0;
    s->phase = LUDO_ROLL;
    for (int k = 1; k <= 4; k++) {
        int c = (s->turn + k) % 4;
        if (s->active[c] && !s->rank[c]) {
            s->turn = c;
            return;
        }
    }
}

static void check_over(LudoState* s) {
    int playing = 0, active = 0;
    for (int c = 0; c < 4; c++) {
        if (!s->active[c]) continue;
        active++;
        if (!s->rank[c]) playing++;
    }
    if (s->opt.team_play) {
        for (int team = 0; team < 2; team++) {
            if (s->rank[team] && s->rank[team + 2]) {
                s->winner_mask = (1 << team) | (1 << (team + 2));
                s->phase = LUDO_OVER;
                return;
            }
        }
        return;
    }
    if (playing <= 1) {
        for (int c = 0; c < 4; c++)
            if (s->active[c] && !s->rank[c]) s->rank[c] = ++s->nfinished;
        for (int c = 0; c < 4; c++)
            if (s->rank[c] == 1) s->winner_mask = 1 << c;
        s->phase = LUDO_OVER;
    }
    (void)active;
}

int ludo_apply_roll(LudoState* s, int value) {
    if (s->phase != LUDO_ROLL || value < 1 || value > 6) return -1;
    s->move_no++;
    s->die = value;
    std::memset(&s->last, 0, sizeof(s->last));
    s->last.color = s->turn;
    s->last.die = value;
    s->last.token = -1;
    if (value == 6) {
        s->sixes++;
        if (s->sixes >= 3 && s->opt.three_sixes_forfeit) {
            s->last.kind = LUDO_EV_FORFEIT;
            next_turn(s);
            return 0;
        }
    }
    s->phase = LUDO_MOVE;
    int32_t moves[4];
    int n = ludo_legal_moves(s, moves);
    if (n == 0) {
        s->last.kind = LUDO_EV_PASS;
        next_turn(s);
        return 0;
    }
    s->last.kind = LUDO_EV_ROLLED;
    return n;
}

int ludo_apply_move(LudoState* s, int t) {
    if (s->phase != LUDO_MOVE || t < 0 || t > 3) return -1;
    int c = s->turn;
    int q = target(s, c, t, s->die);
    if (q == -2) return -1;
    s->move_no++;
    LudoEvent ev{};
    ev.kind = LUDO_EV_MOVED;
    ev.color = c;
    ev.token = t;
    ev.from = s->tok[c][t];
    ev.to = q;
    ev.die = s->die;
    s->tok[c][t] = q;
    int sq = ludo_square(c, q);
    if (sq >= 0 && !ludo_is_safe(s, sq)) {
        for (int o = 0; o < 4; o++) {
            if (!s->active[o] || teammates(s, o, c)) continue;
            for (int u = 0; u < 4; u++) {
                if (ludo_square(o, s->tok[o][u]) == sq) {
                    s->tok[o][u] = LUDO_BASE;
                    ev.captured |= 1 << (4 * o + u);
                }
            }
        }
    }
    bool home = q == LUDO_HOME;
    bool extra = (s->die == 6 && s->opt.bonus_six) || (ev.captured && s->opt.capture_bonus) ||
                 (home && s->opt.home_bonus);
    if (player_done(s, c)) {
        s->rank[c] = ++s->nfinished;
        extra = false;
        check_over(s);
    }
    ev.extra = extra && s->phase != LUDO_OVER;
    s->last = ev;
    if (s->phase == LUDO_OVER) return 0;
    if (ev.extra) {
        if (s->die != 6) s->sixes = 0;
        s->phase = LUDO_ROLL;
    } else {
        next_turn(s);
    }
    return 0;
}

// How many opponent tokens could land on square sq with their next roll.
static int danger(const LudoState* s, int color, int sq) {
    if (sq < 0 || ludo_is_safe(s, sq)) return 0;
    int n = 0;
    for (int o = 0; o < 4; o++) {
        if (!s->active[o] || s->rank[o] || teammates(s, o, color)) continue;
        for (int u = 0; u < 4; u++) {
            int p = s->tok[o][u];
            if (p < 0 || p > LUDO_LAST_TRACK) continue;
            for (int d = 1; d <= 6 && p + d <= LUDO_LAST_TRACK; d++)
                if (ludo_square(o, p + d) == sq) {
                    n++;
                    break;
                }
        }
    }
    return n;
}

int ludo_ai_pick(const LudoState* s, int level, uint64_t seed) {
    int32_t moves[4];
    int n = ludo_legal_moves(s, moves);
    if (n == 0) return -1;
    Rng rng(seed ^ (uint64_t(s->move_no) << 32) ^ 0xA5A5u);
    if (level <= 0 || n == 1) return moves[rng.below(n)];
    int c = s->turn;
    int best = moves[0], best_score = -(1 << 30);
    for (int i = 0; i < n; i++) {
        int t = moves[i];
        int p = s->tok[c][t];
        int q = target(s, c, t, s->die);
        int score = 0;
        if (p == LUDO_BASE) score += 40;
        if (q == LUDO_HOME) score += 100;
        else if (q > LUDO_LAST_TRACK) score += 30 + q;
        int sq = ludo_square(c, q);
        if (sq >= 0) {
            if (!ludo_is_safe(s, sq)) {
                for (int o = 0; o < 4; o++) {
                    if (!s->active[o] || teammates(s, o, c)) continue;
                    for (int u = 0; u < 4; u++)
                        if (ludo_square(o, s->tok[o][u]) == sq) score += 60 + s->tok[o][u];
                }
                if (level >= 2) score -= danger(s, c, sq) * (q + 10);
                if (s->opt.blockades && count_at(s, c, sq) >= 1) score += 10;
            } else {
                score += 15;
            }
        }
        int psq = ludo_square(c, p);
        if (level >= 2 && psq >= 0) score += danger(s, c, psq) * (p + 10);
        score += s->die;
        score += int(rng.below(level >= 2 ? 3 : 30));
        if (score > best_score) {
            best_score = score;
            best = t;
        }
    }
    return best;
}

uint64_t ludo_hash(const LudoState* s) { return fnv1a64(s, sizeof(*s)); }

}  // namespace ofdma_games
