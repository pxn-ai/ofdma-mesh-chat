// Arena physics core tests: driving, walls, shots, teams, AI matches, and that two
// runs with the same seed and inputs stay bit-identical tick by tick.
#include <cstring>

#include "../arena.h"
#include "../fixed.h"
#include "check.h"

using namespace ofdma_games;

static ArenaState start(int players = 5, int teams = 0, uint64_t seed = 7) {
    ArenaOptions o;
    arena_default_options(&o);
    o.players = players;
    o.teams = teams;
    ArenaState s;
    CHECK_EQ(arena_init(&s, &o, seed), 0);
    return s;
}

static void run_countdown(ArenaState& s) {
    ArenaInput in[5] = {};
    while (s.phase == ARENA_COUNTDOWN) arena_step(&s, in);
}

static bool in_hard_tile(const ArenaState& s, const ArenaVehicle& v) {
    int tx = v.x >> 21, ty = v.y >> 21;
    if (tx < 0 || ty < 0 || tx >= ARENA_W || ty >= ARENA_H) return true;
    return s.tiles[ty * ARENA_W + tx] == TILE_HARD;
}

static void test_init() {
    ArenaOptions o;
    arena_default_options(&o);
    ArenaState s;
    o.players = 1;
    CHECK_EQ(arena_init(&s, &o, 1), -1);
    o.players = 6;
    CHECK_EQ(arena_init(&s, &o, 1), -1);
    for (int n = 2; n <= 5; n++) {
        s = start(n);
        CHECK_EQ(s.alive, n);
        for (int i = 0; i < 5; i++) {
            CHECK_EQ(s.v[i].alive, i < n ? 1 : 0);
            if (i < n) {
                int tx = s.v[i].x >> 21, ty = s.v[i].y >> 21;
                CHECK_EQ(s.tiles[ty * ARENA_W + tx], 0);  // spawns are clear
            }
        }
    }
    // the countdown holds everyone still
    s = start();
    ArenaInput in[5];
    for (auto& i : in) i = ArenaInput{127, 0, BTN_FIRE, 0};
    int32_t x0 = s.v[0].x;
    for (int t = 0; t < 89; t++) arena_step(&s, in);
    CHECK_EQ(s.phase, ARENA_COUNTDOWN);
    CHECK_EQ(s.v[0].x, x0);
    arena_step(&s, in);
    CHECK_EQ(s.phase, ARENA_PLAYING);
}

static void test_driving() {
    ArenaState s = start(2);
    std::memset(s.tiles, 0, sizeof(s.tiles));
    run_countdown(s);
    s.v[0].x = 200 << 16;
    s.v[0].y = 480 << 16;
    s.v[0].angle = 0;  // facing +x
    s.v[1].x = 1200 << 16;
    s.v[1].y = 100 << 16;
    ArenaInput in[5] = {};
    in[0].throttle = 127;
    for (int t = 0; t < 120; t++) arena_step(&s, in);
    double speed = s.v[0].vx / 65536.0;
    std::printf("arena: top speed %.2f px/tick, sideways %.3f\n", speed, s.v[0].vy / 65536.0);
    CHECK(speed > 5.0 && speed <= 5.5);
    CHECK(iabs(s.v[0].vy) < 1000);
    // hard turn at speed drifts
    in[0].steer = 127;
    int drift_ticks = 0;
    for (int t = 0; t < 30; t++) {
        arena_step(&s, in);
        drift_ticks += s.v[0].drifting;
    }
    CHECK(drift_ticks > 5);
    // let go: drag slows it down
    in[0] = ArenaInput{};
    for (int t = 0; t < 600; t++) arena_step(&s, in);
    CHECK(iabs(s.v[0].vx) < 20000 && iabs(s.v[0].vy) < 20000);
}

static void test_walls_hold() {
    // full throttle into walls from many angles: never inside a hard tile
    for (int k = 0; k < 16; k++) {
        ArenaState s = start(2, 0, 100 + k);
        run_countdown(s);
        ArenaInput in[5] = {};
        in[0] = ArenaInput{127, int32_t((k * 37) % 255) - 127, 0, 0};
        in[1] = ArenaInput{127, int32_t((k * 53) % 255) - 127, 0, 0};
        s.v[0].angle = k * 4096;
        s.v[1].angle = k * 4096 + 2000;
        for (int t = 0; t < 900; t++) {
            if (t % 97 == 0) in[0].steer = -in[0].steer;
            arena_step(&s, in);
            for (int i = 0; i < 2; i++) CHECK(!in_hard_tile(s, s.v[i]));
        }
    }
}

static void test_shots() {
    ArenaState s = start(2);
    std::memset(s.tiles, 0, sizeof(s.tiles));
    for (int x = 0; x < ARENA_W; x++) s.tiles[x] = s.tiles[(ARENA_H - 1) * ARENA_W + x] = TILE_HARD;
    for (int y = 0; y < ARENA_H; y++) s.tiles[y * ARENA_W] = s.tiles[y * ARENA_W + ARENA_W - 1] = TILE_HARD;
    run_countdown(s);
    s.v[0].x = 300 << 16, s.v[0].y = 480 << 16, s.v[0].angle = 0;
    s.v[1].x = 600 << 16, s.v[1].y = 480 << 16, s.v[1].angle = 32768;
    ArenaInput in[5] = {};
    in[0].buttons = BTN_FIRE;
    arena_step(&s, in);
    in[0].buttons = 0;
    for (int t = 0; t < 30; t++) arena_step(&s, in);
    CHECK_EQ(s.v[1].hp, 90);
    // ten hits knock it out; the shooter wins
    for (int k = 0; k < 9; k++) {
        in[0].buttons = BTN_FIRE;
        arena_step(&s, in);
        in[0].buttons = 0;
        for (int t = 0; t < 30; t++) arena_step(&s, in);
    }
    CHECK_EQ(s.v[1].alive, 0);
    CHECK_EQ(s.v[0].kills, 1);
    CHECK_EQ(s.phase, ARENA_OVER);
    CHECK_EQ(s.winner, 0);
    CHECK_EQ(s.v[0].place, 1);
    CHECK_EQ(s.v[1].place, 2);
    CHECK_EQ(s.feed[0].killer, 0);
    // shots bounce off hard walls and die after their bounces
    s = start(2);
    std::memset(s.tiles, 0, sizeof(s.tiles));
    for (int y = 0; y < ARENA_H; y++) s.tiles[y * ARENA_W + 30] = TILE_HARD;
    run_countdown(s);
    s.v[0].x = 500 << 16, s.v[0].y = 300 << 16, s.v[0].angle = 0;
    s.v[1].x = 200 << 16, s.v[1].y = 800 << 16;
    in[0].buttons = BTN_FIRE;
    arena_step(&s, in);
    in[0].buttons = 0;
    int bounced = 0;
    for (int t = 0; t < 40; t++) {
        arena_step(&s, in);
        if (s.b[0].bounces) bounced = 1;
    }
    CHECK(bounced);
    // crates take three hits
    s = start(2);
    std::memset(s.tiles, 0, sizeof(s.tiles));
    s.tiles[15 * ARENA_W + 20] = 3;
    run_countdown(s);
    s.v[0].x = 500 << 16, s.v[0].y = (15 * 32 + 16) << 16, s.v[0].angle = 0;
    s.v[1].x = 200 << 16, s.v[1].y = 800 << 16;
    for (int k = 0; k < 3; k++) {
        in[0].buttons = BTN_FIRE;
        arena_step(&s, in);
        in[0].buttons = 0;
        for (int t = 0; t < 20; t++) arena_step(&s, in);
    }
    CHECK_EQ(s.tiles[15 * ARENA_W + 20], 0);
}

static void test_teams() {
    ArenaState s = start(4, 1);
    std::memset(s.tiles, 0, sizeof(s.tiles));
    run_countdown(s);
    CHECK_EQ(s.v[0].team, s.v[2].team);
    s.v[0].x = 300 << 16, s.v[0].y = 480 << 16, s.v[0].angle = 0;
    s.v[2].x = 400 << 16, s.v[2].y = 480 << 16;
    s.v[1].x = 300 << 16, s.v[1].y = 100 << 16;
    s.v[3].x = 300 << 16, s.v[3].y = 900 << 16;
    ArenaInput in[5] = {};
    in[0].buttons = BTN_FIRE;
    arena_step(&s, in);
    in[0].buttons = 0;
    for (int t = 0; t < 30; t++) arena_step(&s, in);
    CHECK_EQ(s.v[2].hp, 100);  // no friendly fire
}

static void test_lag_compensation() {
    // a shot with lag starts further along its path
    ArenaState a = start(2), b;
    std::memset(a.tiles, 0, sizeof(a.tiles));
    run_countdown(a);
    a.v[0].x = 300 << 16, a.v[0].y = 480 << 16, a.v[0].angle = 0;
    a.v[1].x = 300 << 16, a.v[1].y = 900 << 16;
    b = a;
    ArenaInput in[5] = {};
    in[0].buttons = BTN_FIRE;
    arena_step(&a, in);
    in[0].lag = 4;
    arena_step(&b, in);
    CHECK_EQ(b.b[0].x - a.b[0].x, 4 * (12 << 16));
}

static void test_determinism_and_ai() {
    int over = 0;
    for (int seed = 1; seed <= 20; seed++) {
        ArenaOptions o;
        arena_default_options(&o);
        o.players = 5;
        o.teams = seed % 4 == 0;
        o.time_limit_s = 180;
        ArenaState a, b;
        arena_init(&a, &o, uint64_t(seed));
        arena_init(&b, &o, uint64_t(seed));
        Rng noise(uint64_t(seed) * 77);
        int t = 0;
        while (a.phase != ARENA_OVER && t++ < 180 * 30 + 200) {
            int32_t packed[5];
            ArenaInput in[5];
            for (int i = 0; i < 5; i++) {
                arena_ai_input(&a, i, &in[i]);
                if (i == 4) in[i].lag = int32_t(noise.below(6));
                packed[i] = arena_pack_input(&in[i]);
                ArenaInput back;
                arena_unpack_input(packed[i], &back);
                CHECK(std::memcmp(&back, &in[i], sizeof(back)) == 0);
            }
            arena_step(&a, in);
            arena_step(&b, in);
            if (arena_hash(&a) != arena_hash(&b)) {
                CHECK(!"runs differ");
                break;
            }
            for (int i = 0; i < 5; i++)
                if (a.v[i].alive) CHECK(!in_hard_tile(a, a.v[i]));
        }
        CHECK_EQ(a.phase, ARENA_OVER);
        if (a.phase == ARENA_OVER) over++;
        int places = 0;
        for (int i = 0; i < 5; i++) places |= 1 << a.v[i].place;
        if (!o.teams) CHECK_EQ(places, 0x3E);  // places 1..5 each once
        if (seed == 1)
            std::printf("arena: seed 1 ended at tick %d, winner %d, hash %016llx\n", a.tick, a.winner,
                        (unsigned long long)arena_hash(&a));
    }
    std::printf("arena: %d of 20 AI matches finished\n", over);
}

int main() {
    test_init();
    test_driving();
    test_walls_hold();
    test_shots();
    test_teams();
    test_lag_compensation();
    test_determinism_and_ai();
    return finish_tests("test_arena");
}
