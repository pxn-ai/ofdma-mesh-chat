// SPDX-License-Identifier: GPL-3.0-or-later
#include "snap.h"

#include <cstring>

#include "fixed.h"

namespace ofdma_games {

namespace {

constexpr size_t WORDS = sizeof(ArenaState) / 4;
constexpr size_t BLOCKS = (WORDS + 31) / 32;

struct Writer {
    uint8_t* p;
    size_t n, cap;
    bool ok = true;
    void u8(uint8_t v) {
        if (n < cap) p[n] = v;
        else ok = false;
        n++;
    }
    void var(uint32_t v) {
        while (v >= 0x80) {
            u8(uint8_t(v | 0x80));
            v >>= 7;
        }
        u8(uint8_t(v));
    }
    void u32(uint32_t v) {
        for (int i = 0; i < 4; i++) u8(uint8_t(v >> (8 * i)));
    }
};

struct Reader {
    const uint8_t* p;
    size_t n, len;
    bool ok = true;
    uint8_t u8() {
        if (n >= len) {
            ok = false;
            return 0;
        }
        return p[n++];
    }
    uint32_t var() {
        uint32_t v = 0;
        for (int sh = 0; sh < 35; sh += 7) {
            uint8_t b = u8();
            v |= uint32_t(b & 0x7F) << sh;
            if (!(b & 0x80)) return v;
        }
        ok = false;
        return 0;
    }
    uint32_t u32() {
        uint32_t v = 0;
        for (int i = 0; i < 4; i++) v |= uint32_t(u8()) << (8 * i);
        return v;
    }
};

uint32_t zz(uint32_t d) { return (d << 1) ^ uint32_t(int32_t(d) >> 31); }
uint32_t unzz(uint32_t z) { return (z >> 1) ^ (0u - (z & 1)); }

// The baseline moved on by dt ticks: everything that moves keeps moving.
void predict(const ArenaState* base, int32_t tick, ArenaState* out) {
    if (!base) {
        std::memset(out, 0, sizeof(*out));
        return;
    }
    *out = *base;
    uint32_t dt = uint32_t(tick) - uint32_t(base->tick);
    if (dt > 300) return;  // too far apart to guess: plain difference
    out->tick = tick;
    for (auto& v : out->v) {
        if (!v.alive) continue;
        v.x = int32_t(uint32_t(v.x) + uint32_t(v.vx) * dt);
        v.y = int32_t(uint32_t(v.y) + uint32_t(v.vy) * dt);
    }
    for (auto& b : out->b) {
        if (b.life <= 0) continue;
        b.x = int32_t(uint32_t(b.x) + uint32_t(b.vx) * dt);
        b.y = int32_t(uint32_t(b.y) + uint32_t(b.vy) * dt);
        b.life = int32_t(uint32_t(b.life) - dt);
        b.age = int32_t(uint32_t(b.age) + dt);
    }
}

uint32_t check(const ArenaState* s) { return uint32_t(fnv1a64(s, sizeof(*s))); }

}  // namespace

size_t snap_encode(const ArenaState* cur, const ArenaState* base, uint8_t* out, size_t cap) {
    ArenaState pred;
    predict(base, cur->tick, &pred);
    uint32_t cw[WORDS], pw[WORDS];
    std::memcpy(cw, cur, sizeof(cw));
    std::memcpy(pw, &pred, sizeof(pw));
    Writer w{out, 0, cap};
    w.u8(SNAP_VERSION);
    w.var(uint32_t(cur->tick));
    w.var(base ? uint32_t(base->tick) + 1 : 0);
    uint8_t bmask[(BLOCKS + 7) / 8] = {};
    uint32_t wmask[BLOCKS] = {};
    for (size_t i = 0; i < WORDS; i++)
        if (cw[i] != pw[i]) wmask[i / 32] |= 1u << (i % 32);
    for (size_t b = 0; b < BLOCKS; b++)
        if (wmask[b]) bmask[b / 8] |= uint8_t(1u << (b % 8));
    for (uint8_t m : bmask) w.u8(m);
    for (size_t b = 0; b < BLOCKS; b++) {
        if (!wmask[b]) continue;
        w.u32(wmask[b]);
        for (size_t k = 0; k < 32; k++)
            if (wmask[b] >> k & 1) w.var(zz(cw[b * 32 + k] - pw[b * 32 + k]));
    }
    w.u32(check(cur));
    return w.ok ? w.n : 0;
}

int snap_peek(const uint8_t* data, size_t len, int32_t* tick, int32_t* base_tick) {
    Reader r{data, 0, len};
    if (r.u8() != SNAP_VERSION) return -1;
    uint32_t t = r.var(), bt = r.var();
    if (!r.ok) return -1;
    *tick = int32_t(t);
    *base_tick = bt ? int32_t(bt - 1) : -1;
    return 0;
}

int snap_decode(const ArenaState* base, const uint8_t* data, size_t len, ArenaState* out) {
    Reader r{data, 0, len};
    if (r.u8() != SNAP_VERSION) return -1;
    uint32_t tick = r.var(), bt = r.var();
    if (!r.ok) return -1;
    if ((bt == 0) != (base == nullptr)) return -2;
    if (base && uint32_t(base->tick) != bt - 1) return -2;
    ArenaState pred;
    predict(base, int32_t(tick), &pred);
    uint32_t w[WORDS];
    std::memcpy(w, &pred, sizeof(w));
    constexpr size_t MASK_BYTES = (BLOCKS + 7) / 8;
    uint8_t bmask[MASK_BYTES];
    for (size_t i = 0; i < MASK_BYTES; i++) bmask[i] = r.u8();
    if (BLOCKS % 8 && (bmask[MASK_BYTES - 1] >> (BLOCKS % 8))) return -1;  // unused bits must be 0
    for (size_t b = 0; b < BLOCKS; b++) {
        if (!(bmask[b / 8] >> (b % 8) & 1)) continue;
        uint32_t m = r.u32();
        for (size_t k = 0; k < 32; k++) {
            if (!(m >> k & 1)) continue;
            if (b * 32 + k >= WORDS) return -1;
            w[b * 32 + k] += unzz(r.var());
        }
    }
    uint32_t want = r.u32();
    if (!r.ok || r.n != len) return -1;
    ArenaState s;
    std::memcpy(&s, w, sizeof(s));
    if (check(&s) != want) return -2;
    *out = s;
    return 0;
}

}  // namespace ofdma_games
