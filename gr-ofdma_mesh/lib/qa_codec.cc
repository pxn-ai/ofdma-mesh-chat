/* -*- c++ -*- */
/*
 * Codec self-test: 5G NR LDPC, transport-block chain, CRCs, QAM and MCS/TBS.
 *
 *   qa_codec --quick      structural and noiseless tests (seconds)
 *   qa_codec --bler       AWGN BLER sweep per MCS, prints SINR thresholds
 *   qa_codec --speed      decoder timing at the largest MCS
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/ldpc.h>
#include <gnuradio/ofdma_mesh/mcs.h>
#include <gnuradio/ofdma_mesh/qam.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdio>
#include <cstring>
#include <random>
#include <string>
#include <vector>

using namespace gr::ofdma_mesh;

static int g_failures = 0;
#define CHECK(cond, ...)                                  \
    do {                                                  \
        if (!(cond)) {                                    \
            g_failures++;                                 \
            std::printf("FAIL %s:%d: ", __FILE__, __LINE__); \
            std::printf(__VA_ARGS__);                     \
            std::printf("\n");                            \
        }                                                 \
    } while (0)

static std::mt19937_64 rng(12345);

static std::vector<uint8_t> random_bits(int n)
{
    std::vector<uint8_t> v(n);
    for (auto& b : v)
        b = rng() & 1;
    return v;
}

static const int k_zc_all[] = { 2,   3,   4,   5,   6,   7,   8,   9,   10,  11,  12,  13,  14,
                                15,  16,  18,  20,  22,  24,  26,  28,  30,  32,  36,  40,  44,
                                48,  52,  56,  60,  64,  72,  80,  88,  96,  104, 112, 120, 128,
                                144, 160, 176, 192, 208, 224, 240, 256, 288, 320, 352, 384 };

static void test_lifting()
{
    int count = 0;
    for (int z = 2; z <= 384; z++)
        if (nr_lifting_set(z) >= 0)
            count++;
    CHECK(count == 51, "expected 51 lifting sizes, got %d", count);
    for (int z : k_zc_all)
        CHECK(nr_lifting_set(z) >= 0, "Zc %d not recognised", z);
    CHECK(nr_min_lifting(6, 48) == 8, "min lifting 6/48");
    CHECK(nr_min_lifting(22, 8448) == 384, "min lifting 22/8448");
}

static void test_ldpc_codewords()
{
    for (int bg = 1; bg <= 2; bg++) {
        for (int z : k_zc_all) {
            auto code = nr_ldpc_get(bg, z);
            for (int trial = 0; trial < 2; trial++) {
                auto info = random_bits(code->K());
                std::vector<uint8_t> cw(code->n_full());
                code->encode(info.data(), cw.data());
                CHECK(code->check(cw.data()), "BG%d Zc=%d codeword fails parity", bg, z);
                CHECK(std::memcmp(info.data(), cw.data(), info.size()) == 0,
                      "BG%d Zc=%d not systematic",
                      bg,
                      z);
                // single bit error must break a check
                const int pos = rng() % code->n_full();
                cw[pos] ^= 1;
                CHECK(!code->check(cw.data()), "BG%d Zc=%d error not detected", bg, z);
                cw[pos] ^= 1;
                // noiseless decode
                std::vector<float> llr(code->n_full());
                for (int i = 0; i < code->n_full(); i++)
                    llr[i] = cw[i] ? -8.0f : 8.0f;
                // puncture the first two columns as the rate matcher does
                for (int i = 0; i < 2 * z; i++)
                    llr[i] = 0.0f;
                std::vector<uint8_t> dec(code->K());
                const int it = code->decode(llr.data(), dec.data(), 10);
                CHECK(it > 0, "BG%d Zc=%d noiseless decode failed", bg, z);
                CHECK(dec == info, "BG%d Zc=%d noiseless decode wrong bits", bg, z);
            }
        }
    }
}

static void test_ldpc_awgn()
{
    // BG1 Zc=384 full mother code (rate 22/66 after puncture) with BPSK at 1.5 dB Eb/N0
    // should essentially always decode; at -1 dB it should mostly fail.
    for (int bg = 1; bg <= 2; bg++) {
        auto code = nr_ldpc_get(bg, bg == 1 ? 384 : 384);
        const double rate = (double)code->K() / code->N();
        int ok_good = 0, ok_bad = 0;
        const int trials = 20;
        for (int t = 0; t < trials; t++) {
            auto info = random_bits(code->K());
            std::vector<uint8_t> cw(code->n_full());
            code->encode(info.data(), cw.data());
            for (int pass = 0; pass < 2; pass++) {
                const double ebn0_db = pass == 0 ? 1.5 : -1.0;
                const double esn0 = std::pow(10.0, ebn0_db / 10.0) * rate;
                const double sigma = std::sqrt(1.0 / (2.0 * esn0));
                std::normal_distribution<double> nd(0.0, sigma);
                std::vector<float> llr(code->n_full(), 0.0f);
                for (int i = 2 * code->zc(); i < code->n_full(); i++) {
                    const double x = cw[i] ? -1.0 : 1.0;
                    const double y = x + nd(rng);
                    llr[i] = (float)(2.0 * y / (sigma * sigma));
                }
                std::vector<uint8_t> dec(code->K());
                const int it = code->decode(llr.data(), dec.data(), 30);
                const bool ok = it > 0 && dec == info;
                if (pass == 0)
                    ok_good += ok;
                else
                    ok_bad += ok;
            }
        }
        std::printf("  BG%d Zc=384 rate %.3f: %d/%d ok at 1.5 dB, %d/%d ok at -1 dB\n",
                    bg,
                    rate,
                    ok_good,
                    trials,
                    ok_bad,
                    trials);
        CHECK(ok_good == trials, "BG%d mother code fails at 1.5 dB", bg);
        CHECK(ok_bad < trials / 2, "BG%d mother code too good at -1 dB (suspicious)", bg);
    }
}

static uint32_t crc_of_string(uint32_t (*fn)(const uint8_t*, int), const char* s)
{
    std::vector<uint8_t> bytes(s, s + std::strlen(s));
    auto bits = bytes_to_bits(bytes);
    return fn(bits.data(), (int)bits.size());
}

static void test_crc()
{
    // Check values from the CRC catalogue (reveng): CRC-16/XMODEM, CRC-24/LTE-A, CRC-24/LTE-B.
    const uint32_t c16 = crc_of_string(nr_crc16, "123456789");
    const uint32_t c24a = crc_of_string(nr_crc24a, "123456789");
    const uint32_t c24b = crc_of_string(nr_crc24b, "123456789");
    CHECK(c16 == 0x31C3, "crc16 check 0x%04X", c16);
    CHECK(c24a == 0xCDE703, "crc24a check 0x%06X", c24a);
    CHECK(c24b == 0x23EF52, "crc24b check 0x%06X", c24b);
    // appending the CRC gives zero remainder
    auto bits = random_bits(1000);
    uint32_t c = nr_crc24a(bits.data(), 1000);
    for (int i = 23; i >= 0; i--)
        bits.push_back((c >> i) & 1);
    CHECK(nr_crc24a(bits.data(), (int)bits.size()) == 0, "crc24a remainder");
}

static void test_gold()
{
    // TS 38.211 Gold sequence: with c_init = 0 the x2 part is all zeros, so c(n) = x1(n + 1600).
    std::vector<uint8_t> c(64);
    nr_gold_sequence(0, 64, c.data());
    std::vector<uint8_t> x1(1600 + 64 + 31, 0);
    x1[0] = 1;
    for (size_t n = 0; n + 31 < x1.size(); n++)
        x1[n + 31] = x1[n + 3] ^ x1[n];
    bool same = true;
    for (int n = 0; n < 64; n++)
        same &= (c[n] == x1[n + 1600]);
    CHECK(same, "gold sequence with c_init 0");
    // balanced for a random seed
    std::vector<uint8_t> d(10000);
    nr_gold_sequence(0x1234567, 10000, d.data());
    int ones = 0;
    for (auto v : d)
        ones += v;
    CHECK(ones > 4800 && ones < 5200, "gold balance %d", ones);
}

static void test_qam()
{
    for (int qm : { 2, 4, 6, 8 }) {
        const int n = 1 << qm;
        std::vector<uint8_t> bits(n * qm);
        for (int s = 0; s < n; s++)
            for (int k = 0; k < qm; k++)
                bits[s * qm + k] = (s >> (qm - 1 - k)) & 1;
        std::vector<std::complex<float>> sym(n);
        nr_qam_map(bits.data(), n, qm, sym.data());
        double p = 0;
        for (auto& v : sym)
            p += std::norm(v);
        p /= n;
        CHECK(std::fabs(p - 1.0) < 1e-5, "qm %d average power %f", qm, p);
        // distinct points
        for (int a = 0; a < n; a++)
            for (int b = a + 1; b < n; b++)
                CHECK(std::abs(sym[a] - sym[b]) > 1e-3, "qm %d duplicate point", qm);
        // Gray: nearest neighbours differ in exactly one bit
        double dmin = 1e9;
        for (int a = 0; a < n; a++)
            for (int b = a + 1; b < n; b++)
                dmin = std::min(dmin, (double)std::abs(sym[a] - sym[b]));
        for (int a = 0; a < n; a++)
            for (int b = a + 1; b < n; b++)
                if (std::abs(sym[a] - sym[b]) < dmin * 1.01)
                    CHECK(__builtin_popcount(a ^ b) == 1, "qm %d not Gray", qm);
        // LLR signs at high SNR
        std::vector<float> snr(n, 100.0f), llr(n * qm);
        nr_qam_llr(sym.data(), snr.data(), n, qm, llr.data());
        for (int i = 0; i < n * qm; i++)
            CHECK((llr[i] < 0) == (bits[i] == 1), "qm %d llr sign %d", qm, i);
    }
    // TS 38.211 spot values: 16QAM bits 0000 -> (1+1j)/sqrt(10), 0101 -> (3+3j)/sqrt(10)?
    {
        uint8_t b[4] = { 0, 0, 0, 0 };
        std::complex<float> s;
        nr_qam_map(b, 1, 4, &s);
        CHECK(std::abs(s - std::complex<float>(1, 1) / std::sqrt(10.0f)) < 1e-6, "16QAM 0000");
        uint8_t b2[4] = { 0, 0, 1, 1 };
        nr_qam_map(b2, 1, 4, &s);
        CHECK(std::abs(s - std::complex<float>(3, 3) / std::sqrt(10.0f)) < 1e-6, "16QAM 0011");
        uint8_t b3[4] = { 1, 0, 0, 0 };
        nr_qam_map(b3, 1, 4, &s);
        CHECK(std::abs(s - std::complex<float>(-1, 1) / std::sqrt(10.0f)) < 1e-6, "16QAM 1000");
    }
}

static void test_tbs()
{
    // Reference values computed by hand from TS 38.214 5.1.3.2.
    CHECK(nr_tbs(1092, 2, 120 / 1024.0) == 256, "tbs mcs0 %d", nr_tbs(1092, 2, 120 / 1024.0));
    // N_info = 1092*0.9258*8 = 8087.6 -> n = 7, N' = 128*round(8063.6/128)=8064, TBS=8*ceil(8088/8)-24=8064
    CHECK(nr_tbs(1092, 8, 948 / 1024.0) == 8064, "tbs mcs27 %d", nr_tbs(1092, 8, 948 / 1024.0));
    for (int m = 0; m < nr_mcs_count(); m++) {
        const auto mi = nr_mcs(m);
        const int A = nr_tbs_mcs(gr::ofdma_mesh::frame::N_DATA_RE, m);
        const int G = gr::ofdma_mesh::frame::N_DATA_RE * mi.qm;
        auto p = nr_tb_params(A, mi.r1024 / 1024.0, G, mi.qm, 0);
        CHECK(p.valid, "mcs %d tb params invalid (A=%d)", m, A);
        const double reff = (double)(A + p.L) / G;
        CHECK(reff < 0.95, "mcs %d effective rate %.3f too high", m, reff);
    }
    // large TBS with multiple code blocks
    auto p = nr_tb_params(nr_tbs(8000, 6, 0.6), 0.6, 8000 * 6, 6, 0);
    CHECK(p.valid && p.C > 1, "multi code block case C=%d", p.C);
    // control channel: 32 bits + CRC16, BG2, Zc 8, 192 coded bits
    auto pc = nr_tb_params(32, 0.25, 192, 2, 0);
    CHECK(pc.valid && pc.bg == 2 && pc.Zc == 8 && pc.L == 16, "control params bg %d zc %d",
          pc.bg, pc.Zc);
}

static void test_tb_roundtrip()
{
    struct tc {
        int A, G, qm, rv;
        double R;
    };
    std::vector<tc> cases = {
        { 32, 192, 2, 0, 0.25 },     { 256, 2184, 2, 0, 0.12 },  { 1032, 2184, 2, 0, 0.47 },
        { 3624, 4368, 4, 0, 0.8 },   { 8064, 8736, 8, 0, 0.93 }, { 5000, 6552, 6, 0, 0.76 },
        // rv1 alone is only self-decodable when the circular buffer wraps (low rate)
        { 500, 8736, 8, 1, 0.06 },
        { 4000, 8736, 8, 2, 0.46 },  { 2000, 8736, 8, 3, 0.23 }, { 30000, 48000, 6, 0, 0.62 },
        { 12000, 60000, 4, 0, 0.2 }, { 100, 4000, 2, 0, 0.03 },
    };
    for (auto& c : cases) {
        auto p = nr_tb_params(c.A, c.R, c.G, c.qm, c.rv);
        CHECK(p.valid, "params A=%d G=%d", c.A, c.G);
        if (!p.valid)
            continue;
        auto payload = random_bits(c.A);
        const uint32_t cinit = (uint32_t)(rng() & 0x7fffffff);
        auto coded = nr_tb_encode(payload, p, cinit);
        CHECK((int)coded.size() == c.G, "coded size %zu", coded.size());
        std::vector<float> llr(c.G);
        for (int i = 0; i < c.G; i++)
            llr[i] = coded[i] ? -6.0f : 6.0f;
        std::vector<uint8_t> out;
        int iters = 0;
        bool ok = nr_tb_decode(llr.data(), p, cinit, 20, out, &iters);
        CHECK(ok && out == payload,
              "roundtrip A=%d G=%d qm=%d rv=%d bg=%d C=%d Zc=%d ok=%d",
              c.A,
              c.G,
              c.qm,
              c.rv,
              p.bg,
              p.C,
              p.Zc,
              ok);
        // a wrong scrambling seed must fail the CRC
        bool bad = nr_tb_decode(llr.data(), p, cinit ^ 1, 5, out, nullptr);
        CHECK(!bad, "wrong seed passed CRC A=%d", c.A);
    }
}

struct bler_point {
    double snr_db;
    double bler;
    double avg_iter;
};

static bler_point run_bler(int mcs, double snr_db, int trials, int max_iter, int max_err)
{
    const auto mi = nr_mcs(mcs);
    const int n_re = gr::ofdma_mesh::frame::N_DATA_RE;
    const int A = nr_tbs_mcs(n_re, mcs);
    const int G = n_re * mi.qm;
    auto p = nr_tb_params(A, mi.r1024 / 1024.0, G, mi.qm, 0);
    const double snr = std::pow(10.0, snr_db / 10.0);
    const float sigma = (float)std::sqrt(1.0 / (2.0 * snr));
    std::normal_distribution<float> nd(0.0f, sigma);
    std::vector<std::complex<float>> sym(n_re);
    std::vector<float> snrv(n_re, (float)snr), llr(G);
    int errors = 0, done = 0;
    double iter_sum = 0;
    for (int t = 0; t < trials; t++) {
        auto payload = random_bits(A);
        const uint32_t cinit = (uint32_t)(rng() & 0x7fffffff);
        auto coded = nr_tb_encode(payload, p, cinit);
        nr_qam_map(coded.data(), n_re, mi.qm, sym.data());
        for (auto& s : sym)
            s += std::complex<float>(nd(rng), nd(rng));
        nr_qam_llr(sym.data(), snrv.data(), n_re, mi.qm, llr.data());
        std::vector<uint8_t> out;
        int iters = 0;
        const bool ok = nr_tb_decode(llr.data(), p, cinit, max_iter, out, &iters);
        iter_sum += iters;
        done++;
        if (!ok || out != payload)
            errors++;
        if (errors >= max_err)
            break;
    }
    return { snr_db, (double)errors / done, iter_sum / done };
}

static void bler_sweep(int trials)
{
    std::printf("MCS  Qm  R*1024  TBS   SNR@10%%BLER  avg_iter\n");
    for (int m = 0; m < nr_mcs_count(); m++) {
        const auto mi = nr_mcs(m);
        const double shannon_db = 10.0 * std::log10(std::pow(2.0, mi.se) - 1.0);
        double snr_db = std::floor((shannon_db + 0.5) * 4.0) / 4.0;
        bler_point found{ 99, 1, 0 };
        for (int step = 0; step < 40; step++, snr_db += 0.25) {
            auto bp = run_bler(m, snr_db, trials, 20, trials / 10 + 1);
            if (bp.bler <= 0.1) {
                found = bp;
                break;
            }
        }
        std::printf("%3d  %2d  %6.1f  %5d  %6.2f dB  %5.2f   (shannon %.2f dB)\n",
                    m,
                    mi.qm,
                    mi.r1024,
                    nr_tbs_mcs(gr::ofdma_mesh::frame::N_DATA_RE, m),
                    found.snr_db,
                    found.avg_iter,
                    shannon_db);
        std::fflush(stdout);
    }
}

static void speed_test()
{
    for (int m : { 0, 10, 19, 27 }) {
        const auto mi = nr_mcs(m);
        const double shannon_db = 10.0 * std::log10(std::pow(2.0, mi.se) - 1.0);
        for (double extra : { 3.0, 1.5 }) {
            auto t0 = std::chrono::steady_clock::now();
            auto bp = run_bler(m, shannon_db + extra, 50, 20, 1000);
            auto t1 = std::chrono::steady_clock::now();
            const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count() / 50;
            std::printf("  mcs %2d snr %.1f dB: %.2f ms per TB (encode+map+demap+decode), "
                        "bler %.2f, avg iter %.1f\n",
                        m,
                        shannon_db + extra,
                        ms,
                        bp.bler,
                        bp.avg_iter);
        }
    }
}

int main(int argc, char** argv)
{
    std::string mode = argc > 1 ? argv[1] : "--quick";
    if (mode == "--bler") {
        bler_sweep(argc > 2 ? std::atoi(argv[2]) : 200);
        return 0;
    }
    if (mode == "--speed") {
        speed_test();
        return 0;
    }
    std::printf("lifting\n");
    test_lifting();
    std::printf("crc\n");
    test_crc();
    std::printf("gold\n");
    test_gold();
    std::printf("qam\n");
    test_qam();
    std::printf("tbs\n");
    test_tbs();
    std::printf("ldpc codewords (all BG and Zc)\n");
    test_ldpc_codewords();
    std::printf("ldpc awgn\n");
    test_ldpc_awgn();
    std::printf("tb roundtrip\n");
    test_tb_roundtrip();
    if (g_failures) {
        std::printf("%d FAILURES\n", g_failures);
        return 1;
    }
    std::printf("ALL PASS\n");
    return 0;
}
