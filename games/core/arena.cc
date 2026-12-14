// SPDX-License-Identifier: GPL-3.0-or-later
#include "arena.h"

#include <cstring>

#include "fixed.h"

namespace ofdma_games {

static_assert(sizeof(ArenaState) % 4 == 0, "ArenaState must pack to whole int32 words");

namespace {

constexpr int64_t PX = FX_ONE;
constexpr int64_t R = ARENA_VEHICLE_R * PX;
constexpr int64_t BR = ARENA_BULLET_R * PX;
constexpr int64_t T = ARENA_TILE * PX;
constexpr int64_t ACCEL = 14418;               // 0.22 px per tick per tick
constexpr int64_t MAX_F = 360448;              // 5.5 px per tick forwards
constexpr int64_t MAX_R = 163840;              // 2.5 px per tick backwards
constexpr int64_t TURN_MAX = 1100;             // angle units per tick at full steer
constexpr int64_t DRAG = 3, GRIP = 70, DRIFT_GRIP = 18;  // per 256 per tick
constexpr int64_t BULLET_SPEED = 12 * PX;
constexpr int32_t BULLET_LIFE = 90;
constexpr int32_t DAMAGE = 10;
constexpr int32_t COOLDOWN = 10, COOLDOWN_RAPID = 5;
constexpr int32_t PU_TIME = 300, BOOST_TIME = 240, SHIELD_HP = 30, HEAL_HP = 40;
constexpr int32_t PICKUP_EVERY = 300;
constexpr int32_t ZONE_MAX = 800, ZONE_MIN = 96;  // pixels
constexpr int32_t ZONE_HURT_EVERY = 15, ZONE_DAMAGE = 3;
constexpr int32_t CX = ARENA_W * ARENA_TILE / 2, CY = ARENA_H * ARENA_TILE / 2;
constexpr int32_t SPAWN_R = 300;

Rng load_rng(const ArenaState* s) {
    Rng r(1);
    r.s = (uint64_t(uint32_t(s->rng_hi)) << 32) | uint32_t(s->rng_lo);
    return r;
}
void save_rng(ArenaState* s, const Rng& r) {
    s->rng_lo = int32_t(uint32_t(r.s));
    s->rng_hi = int32_t(uint32_t(r.s >> 32));
}

uint8_t tile(const ArenaState* s, int tx, int ty) {
    if (tx < 0 || ty < 0 || tx >= ARENA_W || ty >= ARENA_H) return TILE_HARD;
    return s->tiles[ty * ARENA_W + tx];
}

int floor_div(int64_t a, int64_t b) { return int(a >= 0 ? a / b : -((-a + b - 1) / b)); }

void spawn_point(int seat, int players, int32_t* x, int32_t* y, int32_t* angle) {
    uint32_t a = uint32_t(seat) * 65536u / uint32_t(players) + 8192;
    *x = CX + int32_t((int64_t(SPAWN_R) * fx_cos(a)) >> 14);
    *y = CY + int32_t((int64_t(SPAWN_R) * fx_sin(a)) >> 14);
    *angle = int32_t((a + 32768) & 0xFFFF);
}

int32_t atan2_units(int64_t y, int64_t x) {
    if (x == 0 && y == 0) return 0;
    int64_t ax = x < 0 ? -x : x, ay = y < 0 ? -y : y;
    int64_t mn = ax < ay ? ax : ay, mx = ax < ay ? ay : ax;
    int64_t z = (mn << 15) / mx;  // Q15, 0..1
    int64_t a = ((8192 * z) >> 15) + ((((2847 * z) >> 15) * (32768 - z)) >> 15);
    if (ay > ax) a = 16384 - a;
    if (x < 0) a = 32768 - a;
    if (y < 0) a = 65536 - a;
    return int32_t(a & 0xFFFF);
}

void feed(ArenaState* s, int killer, int victim) {
    ArenaFeed& f = s->feed[s->feed_head % ARENA_FEED];
    f.tick = s->tick;
    f.killer = killer;
    f.victim = victim;
    s->feed_head++;
}

void kill(ArenaState* s, int victim, int killer) {
    ArenaVehicle& v = s->v[victim];
    if (!v.alive) return;
    v.alive = 0;
    v.hp = 0;
    v.vx = v.vy = 0;
    v.place = s->alive;
    s->alive--;
    if (killer >= 0 && killer != victim) s->v[killer].kills++;
    feed(s, killer, victim);
}

void hurt(ArenaState* s, int victim, int32_t dmg, int killer) {
    ArenaVehicle& v = s->v[victim];
    if (!v.alive) return;
    int32_t absorbed = v.shield < dmg ? v.shield : dmg;
    v.shield -= absorbed;
    v.hp -= dmg - absorbed;
    v.hit_flash = 0;
    if (v.hp <= 0) kill(s, victim, killer);
}

bool same_team(const ArenaState* s, int a, int b) { return s->opt.teams && s->v[a].team == s->v[b].team; }

void collide_walls(const ArenaState* s, ArenaVehicle& v) {
    for (int pass = 0; pass < 2; pass++) {
        int tx0 = floor_div(v.x - R, T), tx1 = floor_div(v.x + R, T);
        int ty0 = floor_div(v.y - R, T), ty1 = floor_div(v.y + R, T);
        for (int ty = ty0; ty <= ty1; ty++) {
            for (int tx = tx0; tx <= tx1; tx++) {
                if (!tile(s, tx, ty)) continue;
                int64_t rx0 = tx * T, ry0 = ty * T, rx1 = rx0 + T, ry1 = ry0 + T;
                int64_t qx = v.x < rx0 ? rx0 : v.x > rx1 ? rx1 : v.x;
                int64_t qy = v.y < ry0 ? ry0 : v.y > ry1 ? ry1 : v.y;
                int64_t dx = v.x - qx, dy = v.y - qy;
                int64_t d2 = dx * dx + dy * dy;
                if (d2 >= R * R) continue;
                int64_t nx, ny, pen;
                if (d2 == 0) {  // centre inside the tile: out the nearest side
                    int64_t l = v.x - rx0, r = rx1 - v.x, u = v.y - ry0, d = ry1 - v.y;
                    int64_t m = l;
                    nx = -PX, ny = 0;
                    if (r < m) m = r, nx = PX, ny = 0;
                    if (u < m) m = u, nx = 0, ny = -PX;
                    if (d < m) m = d, nx = 0, ny = PX;
                    pen = m + R;
                } else {
                    int64_t d = int64_t(isqrt64(uint64_t(d2)));
                    if (d == 0) d = 1;
                    nx = dx * PX / d;
                    ny = dy * PX / d;
                    pen = R - d;
                }
                v.x += int32_t((nx * pen) >> 16);
                v.y += int32_t((ny * pen) >> 16);
                int64_t vn = (int64_t(v.vx) * nx + int64_t(v.vy) * ny) >> 16;
                if (vn < 0) {  // bounce off with 30% restitution
                    v.vx -= int32_t((vn * nx * 85197) >> 32);
                    v.vy -= int32_t((vn * ny * 85197) >> 32);
                }
            }
        }
    }
}

void collide_vehicles(ArenaState* s) {
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        for (int j = i + 1; j < ARENA_MAX_PLAYERS; j++) {
            ArenaVehicle &a = s->v[i], &b = s->v[j];
            if (!a.alive || !b.alive) continue;
            int64_t dx = int64_t(b.x) - a.x, dy = int64_t(b.y) - a.y;
            int64_t d2 = dx * dx + dy * dy, m = 2 * R;
            if (d2 >= m * m) continue;
            int64_t d = int64_t(isqrt64(uint64_t(d2)));
            int64_t nx = PX, ny = 0;
            if (d > 0) nx = dx * PX / d, ny = dy * PX / d;
            int64_t half = (m - d) / 2;
            a.x -= int32_t((nx * half) >> 16);
            a.y -= int32_t((ny * half) >> 16);
            b.x += int32_t((nx * half) >> 16);
            b.y += int32_t((ny * half) >> 16);
            int64_t rv = ((int64_t(b.vx) - a.vx) * nx + (int64_t(b.vy) - a.vy) * ny) >> 16;
            if (rv < 0) {  // equal masses, restitution 0.5: each takes 0.75 of rv
                int64_t j2 = -rv * 3 / 4;
                a.vx -= int32_t((j2 * nx) >> 16);
                a.vy -= int32_t((j2 * ny) >> 16);
                b.vx += int32_t((j2 * nx) >> 16);
                b.vy += int32_t((j2 * ny) >> 16);
            }
        }
    }
}

void bullet_substep(ArenaState* s, ArenaBullet& b) {
    int32_t nx = b.x + b.vx / 2, ny = b.y + b.vy / 2;
    int tx0 = b.x >> 21, ty0 = b.y >> 21;  // 32 px tiles in Q16.16
    int tx1 = nx >> 21, ty1 = ny >> 21;
    uint8_t t = tile(s, tx1, ty1);
    if (t) {
        if (t != TILE_HARD) {  // crates soak the shot and crack
            if (tx1 >= 0 && ty1 >= 0 && tx1 < ARENA_W && ty1 < ARENA_H) s->tiles[ty1 * ARENA_W + tx1]--;
            b.life = 0;
            return;
        }
        bool fx = tx1 != tx0 && tile(s, tx1, ty0);
        bool fy = ty1 != ty0 && tile(s, tx0, ty1);
        if (!fx && !fy) fx = fy = true;
        if (fx) b.vx = -b.vx;
        if (fy) b.vy = -b.vy;
        if (++b.bounces > b.max_bounces) b.life = 0;
        return;
    }
    b.x = nx;
    b.y = ny;
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        ArenaVehicle& v = s->v[i];
        if (!v.alive) continue;
        if (i == b.owner && b.bounces == 0) continue;
        if (i != b.owner && b.owner >= 0 && same_team(s, i, b.owner)) continue;
        int64_t dx = int64_t(v.x) - b.x, dy = int64_t(v.y) - b.y;
        if (dx * dx + dy * dy < (R + BR) * (R + BR)) {
            hurt(s, i, DAMAGE, b.owner);
            b.life = 0;
            return;
        }
    }
}

void bullet_tick(ArenaState* s, ArenaBullet& b) {
    for (int k = 0; k < 2 && b.life > 0; k++) bullet_substep(s, b);
    if (b.life > 0) {
        b.life--;
        b.age++;
    }
}

void fire(ArenaState* s, int i, int lag) {
    ArenaVehicle& v = s->v[i];
    for (auto& b : s->b) {
        if (b.life > 0) continue;
        int64_t c = fx_cos(uint32_t(v.angle)), sn = fx_sin(uint32_t(v.angle));
        std::memset(&b, 0, sizeof(b));
        b.x = v.x + int32_t(((R + 6 * PX) * c) >> 14);
        b.y = v.y + int32_t(((R + 6 * PX) * sn) >> 14);
        b.vx = int32_t((BULLET_SPEED * c) >> 14);
        b.vy = int32_t((BULLET_SPEED * sn) >> 14);
        b.owner = i;
        b.life = BULLET_LIFE;
        b.max_bounces = v.ricochet ? 4 : 2;
        // a shot from inside a wall dies at once
        if (tile(s, b.x >> 21, b.y >> 21)) {
            b.life = 0;
            return;
        }
        for (int k = 0; k < lag && b.life > 0; k++) bullet_tick(s, b);  // lag compensation
        v.cooldown = v.rapid ? COOLDOWN_RAPID : COOLDOWN;
        return;
    }
}

void drive(ArenaState* s, int i, const ArenaInput& in) {
    ArenaVehicle& v = s->v[i];
    int64_t th = clamp32(in.throttle, -127, 127), st = clamp32(in.steer, -127, 127);
    int64_t c = fx_cos(uint32_t(v.angle)), sn = fx_sin(uint32_t(v.angle));
    int64_t vf = (int64_t(v.vx) * c + int64_t(v.vy) * sn) >> 14;
    int64_t spd = vf < 0 ? -vf : vf;
    int64_t f = 100 + 156 * (spd < 3 * PX ? spd : 3 * PX) / (3 * PX);
    int64_t dang = st * TURN_MAX * f / (127 * 256);
    if (vf < 0) dang = -dang;
    v.angle = int32_t((v.angle + dang) & 0xFFFF);
    // velocity stays in the world frame; the new heading splits it into forward and sideways
    c = fx_cos(uint32_t(v.angle));
    sn = fx_sin(uint32_t(v.angle));
    vf = (int64_t(v.vx) * c + int64_t(v.vy) * sn) >> 14;
    int64_t vl = (-int64_t(v.vx) * sn + int64_t(v.vy) * c) >> 14;
    if (th > 0) vf += ACCEL * th / 127;
    else if (th < 0) vf += (vf > 0 ? 2 * ACCEL : ACCEL / 2) * th / 127;
    vf -= vf * DRAG / 256;
    int64_t maxf = v.boost ? MAX_F * 14 / 10 : MAX_F;
    if (vf > maxf) vf = maxf;
    if (vf < -MAX_R) vf = -MAX_R;
    bool slide = (st > 90 || st < -90) && vf > 7 * PX / 2;
    vl -= vl * (slide ? DRIFT_GRIP : GRIP) / 256;
    v.drifting = (vl > PX / 2 || vl < -PX / 2) ? 1 : 0;
    v.vx = int32_t((vf * c - vl * sn) >> 14);
    v.vy = int32_t((vf * sn + vl * c) >> 14);
    v.x += v.vx;
    v.y += v.vy;
    collide_walls(s, v);
}

void pickups(ArenaState* s) {
    if (!s->opt.powerups) return;
    if (s->tick >= s->next_pickup) {
        s->next_pickup += PICKUP_EVERY;
        for (auto& p : s->pu) {
            if (p.active) continue;
            Rng r = load_rng(s);
            for (int tries = 0; tries < 20; tries++) {
                int tx = 1 + int(r.below(ARENA_W - 2)), ty = 1 + int(r.below(ARENA_H - 2));
                if (tile(s, tx, ty)) continue;
                int32_t px = tx * ARENA_TILE + ARENA_TILE / 2, py = ty * ARENA_TILE + ARENA_TILE / 2;
                int64_t dx = px - CX, dy = py - CY;
                if (dx * dx + dy * dy > int64_t(s->zone_r - 32) * (s->zone_r - 32)) continue;
                p.x = px << 16;
                p.y = py << 16;
                p.kind = 1 + int32_t(r.below(5));
                p.active = 1;
                break;
            }
            save_rng(s, r);
            break;
        }
    }
    for (auto& p : s->pu) {
        if (!p.active) continue;
        for (auto& v : s->v) {
            if (!v.alive) continue;
            int64_t dx = int64_t(v.x) - p.x, dy = int64_t(v.y) - p.y;
            int64_t m = R + 10 * PX;
            if (dx * dx + dy * dy >= m * m) continue;
            switch (p.kind) {
            case PU_HEAL: v.hp = v.hp + HEAL_HP > 100 ? 100 : v.hp + HEAL_HP; break;
            case PU_RAPID: v.rapid = PU_TIME; break;
            case PU_RICOCHET: v.ricochet = PU_TIME; break;
            case PU_BOOST: v.boost = BOOST_TIME; break;
            case PU_SHIELD: v.shield = SHIELD_HP; break;
            }
            p.active = 0;
            break;
        }
    }
}

void zone(ArenaState* s) {
    int32_t start = s->opt.shrink_start_s * ARENA_TPS, len = s->opt.shrink_len_s * ARENA_TPS;
    if (s->tick < start || len <= 0) {
        s->zone_r = ZONE_MAX;
        return;
    }
    int64_t k = s->tick - start;
    if (k > len) k = len;
    s->zone_r = int32_t(ZONE_MAX - (int64_t(ZONE_MAX - ZONE_MIN) * k) / len);
    if (s->tick % ZONE_HURT_EVERY) return;
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        ArenaVehicle& v = s->v[i];
        if (!v.alive) continue;
        int64_t dx = (v.x >> 16) - CX, dy = (v.y >> 16) - CY;
        if (dx * dx + dy * dy > int64_t(s->zone_r) * s->zone_r) hurt(s, i, ZONE_DAMAGE, -1);
    }
}

void finish(ArenaState* s, int winner) {
    // places for whoever is still alive: most hit points first
    for (int place = 1; s->alive > 0; place++) {
        int best = -1;
        for (int i = 0; i < ARENA_MAX_PLAYERS; i++)
            if (s->v[i].alive && !s->v[i].place && (best < 0 || s->v[i].hp > s->v[best].hp)) best = i;
        if (best < 0) break;
        s->v[best].place = place;
        if (winner == -2) winner = s->opt.teams ? s->v[best].team : best;
        s->alive--;
    }
    s->alive = 0;
    for (auto& v : s->v)
        if (v.place == 0 && v.hp > 0) v.place = 1;
    s->winner = winner < 0 ? -1 : winner;
    s->phase = ARENA_OVER;
}

void check_end(ArenaState* s) {
    if (s->opt.time_limit_s > 0 && s->tick >= s->opt.time_limit_s * ARENA_TPS) {
        finish(s, -2);
        return;
    }
    int teams_alive = 0, last = -1;
    if (s->opt.teams) {
        bool t0 = false, t1 = false;
        for (auto& v : s->v)
            if (v.alive) (v.team ? t1 : t0) = true;
        teams_alive = int(t0) + int(t1);
        last = t1 ? 1 : 0;
    } else {
        for (int i = 0; i < ARENA_MAX_PLAYERS; i++)
            if (s->v[i].alive) teams_alive++, last = i;
    }
    if (teams_alive <= 1) finish(s, teams_alive ? last : -1);
}

}  // namespace

void arena_default_options(ArenaOptions* o) {
    std::memset(o, 0, sizeof(*o));
    o->players = 5;
    o->countdown_s = 3;
    o->shrink_start_s = 60;
    o->shrink_len_s = 90;
    o->time_limit_s = 300;
    o->powerups = 1;
    o->crate_percent = 10;
}

int arena_init(ArenaState* s, const ArenaOptions* o, uint64_t seed) {
    if (o->players < 2 || o->players > ARENA_MAX_PLAYERS) return -1;
    std::memset(s, 0, sizeof(*s));
    s->version = ARENA_VERSION;
    s->opt = *o;
    s->winner = -1;
    s->zone_r = ZONE_MAX;
    s->alive = o->players;
    s->next_pickup = o->countdown_s * ARENA_TPS + 150;
    Rng r(seed);
    int32_t sx[ARENA_MAX_PLAYERS], sy[ARENA_MAX_PLAYERS], sa[ARENA_MAX_PLAYERS];
    for (int i = 0; i < o->players; i++) spawn_point(i, o->players, &sx[i], &sy[i], &sa[i]);
    auto clear = [&](int tx, int ty) {
        int px = tx * ARENA_TILE + ARENA_TILE / 2, py = ty * ARENA_TILE + ARENA_TILE / 2;
        if ((px - CX) * (px - CX) + (py - CY) * (py - CY) < 96 * 96) return true;
        for (int i = 0; i < o->players; i++)
            if ((px - sx[i]) * (px - sx[i]) + (py - sy[i]) * (py - sy[i]) < 80 * 80) return true;
        return false;
    };
    for (int ty = 0; ty < ARENA_H; ty++)
        for (int tx = 0; tx < ARENA_W; tx++)
            if (tx == 0 || ty == 0 || tx == ARENA_W - 1 || ty == ARENA_H - 1)
                s->tiles[ty * ARENA_W + tx] = TILE_HARD;
    for (int k = 0; k < 10; k++) {  // pillars and short walls, mirrored four ways
        int tx = 3 + int(r.below(16)), ty = 3 + int(r.below(11));
        int len = 1 + int(r.below(3)), horiz = int(r.below(2));
        for (int j = 0; j < len; j++) {
            int x = tx + (horiz ? j : 0), y = ty + (horiz ? 0 : j);
            int xs[4] = {x, ARENA_W - 1 - x, x, ARENA_W - 1 - x};
            int ys[4] = {y, y, ARENA_H - 1 - y, ARENA_H - 1 - y};
            for (int m = 0; m < 4; m++)
                if (!clear(xs[m], ys[m])) s->tiles[ys[m] * ARENA_W + xs[m]] = TILE_HARD;
        }
    }
    for (int ty = 1; ty < ARENA_H - 1; ty++)
        for (int tx = 1; tx < ARENA_W - 1; tx++)
            if (!s->tiles[ty * ARENA_W + tx] && !clear(tx, ty) && int(r.below(100)) < o->crate_percent)
                s->tiles[ty * ARENA_W + tx] = 3;
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        ArenaVehicle& v = s->v[i];
        v.team = o->teams ? (i & 1) : i;
        if (i >= o->players) continue;
        v.x = sx[i] << 16;
        v.y = sy[i] << 16;
        v.angle = sa[i];
        v.hp = 100;
        v.alive = 1;
    }
    save_rng(s, r);
    return 0;
}

void arena_step(ArenaState* s, const ArenaInput in[ARENA_MAX_PLAYERS]) {
    if (s->phase == ARENA_OVER) return;
    s->tick++;
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) s->v[i].last_input = arena_pack_input(&in[i]);
    if (s->phase == ARENA_COUNTDOWN) {
        if (s->tick >= s->opt.countdown_s * ARENA_TPS) s->phase = ARENA_PLAYING;
        return;
    }
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++)
        if (s->v[i].alive) drive(s, i, in[i]);
    collide_vehicles(s);
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        ArenaVehicle& v = s->v[i];
        if (v.alive && (in[i].buttons & BTN_FIRE) && v.cooldown == 0) fire(s, i, clamp32(in[i].lag, 0, 9));
    }
    for (auto& b : s->b)
        if (b.life > 0) bullet_tick(s, b);
    pickups(s);
    zone(s);
    for (auto& v : s->v) {
        if (v.cooldown) v.cooldown--;
        if (v.rapid) v.rapid--;
        if (v.ricochet) v.ricochet--;
        if (v.boost) v.boost--;
        if (v.hit_flash < 1000) v.hit_flash++;
    }
    check_end(s);
}

void arena_ai_input(const ArenaState* s, int seat, ArenaInput* out) {
    std::memset(out, 0, sizeof(*out));
    const ArenaVehicle& me = s->v[seat];
    if (!me.alive || s->phase != ARENA_PLAYING) return;
    int target = -1;
    int64_t best = 0;
    for (int i = 0; i < ARENA_MAX_PLAYERS; i++) {
        const ArenaVehicle& o = s->v[i];
        if (i == seat || !o.alive || same_team(s, i, seat)) continue;
        int64_t dx = (int64_t(o.x) - me.x) >> 8, dy = (int64_t(o.y) - me.y) >> 8;
        int64_t d2 = dx * dx + dy * dy;
        if (target < 0 || d2 < best) target = i, best = d2;
    }
    int64_t gx = int64_t(CX) << 16, gy = int64_t(CY) << 16;
    int64_t mx = (me.x >> 16) - CX, my = (me.y >> 16) - CY;
    bool outside = mx * mx + my * my > int64_t(s->zone_r - 48) * (s->zone_r - 48);
    if (target >= 0 && !outside) gx = s->v[target].x, gy = s->v[target].y;
    int32_t want = atan2_units(gy - me.y, gx - me.x);
    int32_t diff = int16_t(uint16_t(want - me.angle));  // -32768..32767
    out->steer = clamp32(diff / 48, -127, 127);
    int64_t dist2 = best;  // in Q8 pixels squared
    bool close = target >= 0 && dist2 < int64_t(140 * 256) * (140 * 256);
    out->throttle = outside ? 127 : close ? -40 : (diff > 12000 || diff < -12000) ? 50 : 110;
    // a wall right ahead: back off and turn
    int64_t c = fx_cos(uint32_t(me.angle)), sn = fx_sin(uint32_t(me.angle));
    int64_t ax = me.x + (((R + 18 * PX) * c) >> 14), ay = me.y + (((R + 18 * PX) * sn) >> 14);
    if (tile(s, int(ax >> 21), int(ay >> 21)) == TILE_HARD) {
        out->throttle = -60;
        out->steer = 127;
    }
    if (target >= 0 && diff < 1500 && diff > -1500 && dist2 < int64_t(420 * 256) * (420 * 256))
        out->buttons = BTN_FIRE;
}

int32_t arena_pack_input(const ArenaInput* in) {
    uint32_t t = uint8_t(int8_t(clamp32(in->throttle, -127, 127)));
    uint32_t st = uint8_t(int8_t(clamp32(in->steer, -127, 127)));
    uint32_t b = uint32_t(in->buttons) & 0xF, l = uint32_t(clamp32(in->lag, 0, 15));
    return int32_t(t | (st << 8) | (b << 16) | (l << 20));
}

void arena_unpack_input(int32_t p, ArenaInput* out) {
    uint32_t u = uint32_t(p);
    out->throttle = int8_t(uint8_t(u & 0xFF));
    out->steer = int8_t(uint8_t((u >> 8) & 0xFF));
    out->buttons = int32_t((u >> 16) & 0xF);
    out->lag = int32_t((u >> 20) & 0xF);
}

uint64_t arena_hash(const ArenaState* s) { return fnv1a64(s, sizeof(*s)); }

}  // namespace ofdma_games
