// Ludo rules core tests: each rule and house rule, then thousands of random and AI
// games checked for invariants, and every game replayed from its log to the same hash.
#include <cstring>
#include <vector>

#include "../fixed.h"
#include "../ludo.h"
#include "check.h"

using namespace ofdma_games;

static LudoState fresh(int players = 4) {
    LudoOptions o;
    ludo_default_options(&o);
    o.players = players;
    LudoState s;
    CHECK_EQ(ludo_init(&s, &o), 0);
    return s;
}

static void test_setup() {
    LudoOptions o;
    ludo_default_options(&o);
    LudoState s;
    o.players = 1;
    CHECK_EQ(ludo_init(&s, &o), -1);
    o.players = 5;
    CHECK_EQ(ludo_init(&s, &o), -1);
    o.players = 3;
    o.team_play = 1;
    CHECK_EQ(ludo_init(&s, &o), -1);
    o.players = 2;
    o.team_play = 0;
    CHECK_EQ(ludo_init(&s, &o), 0);
    CHECK(s.active[0] && !s.active[1] && s.active[2] && !s.active[3]);
    CHECK_EQ(ludo_square(0, 0), 0);
    CHECK_EQ(ludo_square(1, 0), 13);
    CHECK_EQ(ludo_square(3, 50), 37);
    CHECK_EQ(ludo_square(2, 51), -1);
}

static void test_enter_and_pass() {
    LudoState s = fresh(2);
    CHECK_EQ(ludo_apply_roll(&s, 5), 0);  // nothing out: pass
    CHECK_EQ(s.last.kind, LUDO_EV_PASS);
    CHECK_EQ(s.turn, 2);
    CHECK_EQ(ludo_apply_roll(&s, 6), 4);
    CHECK_EQ(ludo_apply_move(&s, 4), -1);
    CHECK_EQ(ludo_apply_move(&s, 1), 0);
    CHECK_EQ(s.tok[2][1], 0);
    CHECK_EQ(s.turn, 2);  // six: roll again
    CHECK_EQ(s.phase, LUDO_ROLL);
    CHECK_EQ(ludo_apply_roll(&s, 3), 1);
    CHECK_EQ(ludo_apply_move(&s, 1), 0);
    CHECK_EQ(s.tok[2][1], 3);
    CHECK_EQ(s.turn, 0);
    // a 1 brings a token out only with the house rule
    LudoOptions o;
    ludo_default_options(&o);
    o.enter_on_one = 1;
    ludo_init(&s, &o);
    CHECK_EQ(ludo_apply_roll(&s, 1), 4);
}

static void test_capture_and_safe() {
    LudoState s = fresh(4);
    s.tok[0][0] = 10;   // square 10
    s.tok[2][0] = 38;   // square 12
    ludo_apply_roll(&s, 2);
    CHECK_EQ(ludo_apply_move(&s, 0), 0);
    CHECK_EQ(s.tok[2][0], LUDO_BASE);
    CHECK_EQ(s.last.captured, 1 << 8);
    CHECK_EQ(s.turn, 0);  // capture bonus
    // star square 8 is safe with the rule, not without
    s = fresh(4);
    s.tok[0][0] = 6;
    s.tok[2][0] = 34;  // square 8
    ludo_apply_roll(&s, 2);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[2][0], 34);
    CHECK_EQ(s.turn, 1);
    s = fresh(4);
    s.opt.safe_squares = 0;
    s.tok[0][0] = 6;
    s.tok[2][0] = 34;
    ludo_apply_roll(&s, 2);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[2][0], LUDO_BASE);
    // start squares are always safe
    s = fresh(4);
    s.opt.safe_squares = 0;
    s.tok[0][0] = 11;
    s.tok[1][0] = 0;  // square 13
    ludo_apply_roll(&s, 2);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[1][0], 0);
}

static void test_blockade_and_teams() {
    LudoState s = fresh(4);
    s.opt.blockades = 1;
    s.tok[0][0] = 10;
    s.tok[2][0] = s.tok[2][1] = 38;  // two on square 12
    CHECK_EQ(ludo_apply_roll(&s, 3), 0);  // can't pass: no move
    CHECK_EQ(s.last.kind, LUDO_EV_PASS);
    s = fresh(4);
    s.tok[0][0] = 10;
    s.tok[2][0] = s.tok[2][1] = 38;
    ludo_apply_roll(&s, 2);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[2][0], LUDO_BASE);
    CHECK_EQ(s.tok[2][1], LUDO_BASE);
    // teammates never capture each other
    LudoOptions o;
    ludo_default_options(&o);
    o.team_play = 1;
    ludo_init(&s, &o);
    s.tok[0][0] = 10;
    s.tok[2][0] = 38;
    ludo_apply_roll(&s, 2);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[2][0], 38);
}

static void test_finish_rules() {
    LudoState s = fresh(2);
    s.tok[0][0] = 54;
    CHECK_EQ(ludo_apply_roll(&s, 3), 0);  // exact count needed
    s = fresh(2);
    s.tok[0][0] = 54;
    CHECK_EQ(ludo_apply_roll(&s, 2), 1);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[0][0], LUDO_HOME);
    CHECK_EQ(s.turn, 0);  // home bonus
    s = fresh(2);
    s.opt.exact_finish = 0;
    s.tok[0][0] = 54;
    CHECK_EQ(ludo_apply_roll(&s, 5), 1);
    ludo_apply_move(&s, 0);
    CHECK_EQ(s.tok[0][0], LUDO_HOME);
    // last token home wins a two player game
    s = fresh(2);
    s.tok[0][0] = s.tok[0][1] = s.tok[0][2] = LUDO_HOME;
    s.tok[0][3] = 55;
    ludo_apply_roll(&s, 1);
    ludo_apply_move(&s, 3);
    CHECK_EQ(s.phase, LUDO_OVER);
    CHECK_EQ(s.winner_mask, 1);
    CHECK_EQ(s.rank[0], 1);
    CHECK_EQ(s.rank[2], 2);
    CHECK_EQ(ludo_apply_roll(&s, 3), -1);
}

static void test_three_sixes() {
    LudoState s = fresh(2);
    s.tok[0][0] = 5;
    ludo_apply_roll(&s, 6);
    ludo_apply_move(&s, 0);
    ludo_apply_roll(&s, 6);
    ludo_apply_move(&s, 0);
    CHECK_EQ(ludo_apply_roll(&s, 6), 0);
    CHECK_EQ(s.last.kind, LUDO_EV_FORFEIT);
    CHECK_EQ(s.turn, 2);
    CHECK_EQ(s.tok[0][0], 17);
}

struct Act {
    int roll, token;
};

// Plays one game; returns the winning colour mask, fills the log.
static int play(LudoOptions o, Rng& dice, const int levels[4], std::vector<Act>& log, LudoState* end) {
    LudoState s;
    ludo_init(&s, &o);
    int guard = 0;
    while (s.phase != LUDO_OVER && guard++ < 20000) {
        int v = 1 + int(dice.below(6));
        int n = ludo_apply_roll(&s, v);
        CHECK(n >= 0);
        Act a{v, -1};
        if (s.phase == LUDO_MOVE) {
            int t = ludo_ai_pick(&s, levels[s.turn], dice.next());
            CHECK(t >= 0);
            CHECK_EQ(ludo_apply_move(&s, t), 0);
            a.token = t;
        }
        log.push_back(a);
        for (int c = 0; c < 4; c++)
            for (int t = 0; t < 4; t++) CHECK(s.tok[c][t] >= LUDO_BASE && s.tok[c][t] <= LUDO_HOME);
    }
    CHECK(s.phase == LUDO_OVER);
    *end = s;
    return s.winner_mask;
}

static void test_many_games() {
    Rng dice(12345);
    int games = 0, ai_wins = 0;
    for (int players = 2; players <= 4; players++) {
        for (int k = 0; k < 400; k++) {
            LudoOptions o;
            ludo_default_options(&o);
            o.players = players;
            o.team_play = players == 4 && k % 3 == 0;
            o.blockades = k % 2;
            o.enter_on_one = k % 5 == 0;
            o.safe_squares = k % 7 != 0;
            o.exact_finish = k % 4 != 0;
            int levels[4] = {int(k % 3), 2, int((k + 1) % 3), 1};
            std::vector<Act> log;
            LudoState end;
            play(o, dice, levels, log, &end);
            // ranks are a permutation of 1..n (no team play)
            if (!o.team_play) {
                int seen = 0;
                for (int c = 0; c < 4; c++)
                    if (end.active[c]) seen |= 1 << end.rank[c];
                CHECK_EQ(seen, ((1 << (players + 1)) - 1) & ~1);
            }
            // replay the log on a fresh board: same hash
            LudoState r;
            ludo_init(&r, &o);
            for (const Act& a : log) {
                ludo_apply_roll(&r, a.roll);
                if (a.token >= 0) CHECK_EQ(ludo_apply_move(&r, a.token), 0);
            }
            CHECK(ludo_hash(&r) == ludo_hash(&end));
            games++;
        }
    }
    // the careful AI beats the random one most of the time
    for (int k = 0; k < 600; k++) {
        LudoOptions o;
        ludo_default_options(&o);
        o.players = 2;
        int levels[4] = {k % 2 ? 2 : 0, 0, k % 2 ? 0 : 2, 0};
        std::vector<Act> log;
        LudoState end;
        int w = play(o, dice, levels, log, &end);
        int smart = k % 2 ? 0 : 2;
        if (w == (1 << smart)) ai_wins++;
    }
    std::printf("ludo: %d games replayed; careful AI won %d of 600 against random\n", games, ai_wins);
    CHECK(ai_wins > 360);
}

int main() {
    test_setup();
    test_enter_and_pass();
    test_capture_and_safe();
    test_blockade_and_teams();
    test_finish_rules();
    test_three_sixes();
    test_many_games();
    return finish_tests("test_ludo");
}
