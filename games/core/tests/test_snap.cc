// Snapshot codec tests: exact round trips against baselines 1 to 30 ticks old over
// whole AI matches, sizes, wrong baselines and damaged data.
#include <cstring>
#include <vector>

#include "../fixed.h"
#include "../snap.h"
#include "check.h"

using namespace ofdma_games;

int main() {
    ArenaOptions o;
    arena_default_options(&o);
    o.time_limit_s = 120;
    ArenaState s;
    arena_init(&s, &o, 42);
    std::vector<ArenaState> hist;
    std::vector<uint8_t> buf(SNAP_MAX);
    Rng r(9);
    long long full_bytes = 0, d1_bytes = 0, d5_bytes = 0, n1 = 0, n5 = 0, nfull = 0;
    size_t worst1 = 0;
    long long damaged_ok = 0;
    while (s.phase != ARENA_OVER) {
        ArenaInput in[5];
        for (int i = 0; i < 5; i++) arena_ai_input(&s, i, &in[i]);
        arena_step(&s, in);
        hist.push_back(s);
        // full
        if (s.tick % 30 == 0) {
            size_t n = snap_encode(&s, nullptr, buf.data(), buf.size());
            CHECK(n > 0);
            ArenaState out;
            CHECK_EQ(snap_decode(nullptr, buf.data(), n, &out), 0);
            CHECK(std::memcmp(&out, &s, sizeof(s)) == 0);
            full_bytes += long(n);
            nfull++;
        }
        // against a random older baseline
        size_t back = 1 + r.below(30);
        if (hist.size() > back) {
            const ArenaState& base = hist[hist.size() - 1 - back];
            size_t n = snap_encode(&s, &base, buf.data(), buf.size());
            CHECK(n > 0);
            int32_t t, bt;
            CHECK_EQ(snap_peek(buf.data(), n, &t, &bt), 0);
            CHECK_EQ(t, s.tick);
            CHECK_EQ(bt, base.tick);
            ArenaState out;
            CHECK_EQ(snap_decode(&base, buf.data(), n, &out), 0);
            CHECK(std::memcmp(&out, &s, sizeof(s)) == 0);
            // the wrong baseline is caught
            if (hist.size() > back + 1) {
                const ArenaState& wrong = hist[hist.size() - 2 - back];
                CHECK(snap_decode(&wrong, buf.data(), n, &out) != 0);
            }
            // damaged data never decodes into a wrong state
            std::vector<uint8_t> bad(buf.begin(), buf.begin() + long(n));
            bad[r.below(uint32_t(n))] ^= uint8_t(1 + r.below(255));
            ArenaState got;
            int rc = snap_decode(&base, bad.data(), bad.size(), &got);
            CHECK(rc != 0 || std::memcmp(&got, &s, sizeof(s)) == 0);
            if (rc == 0) damaged_ok++;
            CHECK(snap_decode(&base, buf.data(), n - 1, &out) != 0);
        }
        if (hist.size() > 1) {
            size_t n = snap_encode(&s, &hist[hist.size() - 2], buf.data(), buf.size());
            d1_bytes += long(n), n1++;
            if (n > worst1) worst1 = n;
        }
        if (hist.size() > 5) {
            d5_bytes += long(snap_encode(&s, &hist[hist.size() - 6], buf.data(), buf.size())), n5++;
        }
    }
    CHECK(snap_encode(&s, nullptr, buf.data(), 10) == 0);  // too small
    std::printf("snap: %lld damaged snapshots still decoded to the right state\n", damaged_ok);
    std::printf("snap: state %zu bytes; full %lld bytes avg; delta 1 tick %lld avg (worst %zu); "
                "delta 5 ticks %lld avg; %lld ticks\n",
                sizeof(ArenaState), full_bytes / (nfull ? nfull : 1), d1_bytes / (n1 ? n1 : 1), worst1,
                d5_bytes / (n5 ? n5 : 1), (long long)hist.size());
    std::printf("snap: at 30 per second, 1-tick deltas need %.1f kbit/s\n", d1_bytes * 8.0 * 30 / 1000 / (n1 ? n1 : 1));
    return finish_tests("test_snap");
}
