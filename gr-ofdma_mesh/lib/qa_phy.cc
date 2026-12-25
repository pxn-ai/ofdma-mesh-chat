/* -*- c++ -*- */
/*
 * Lock-step simulation of N station PHYs over Fake Air, without the GNU Radio
 * scheduler. Used to test acquisition, coordinator election, loop delay
 * measurement, alignment, link quality and failover deterministically.
 *
 *   qa_phy --quick                 short regression run (exit code 0 = pass)
 *   qa_phy [options]               free run, prints statistics
 *     --stations N  --seconds T  --mcs M (or -1 adaptive by SINR)  --ideal
 *     --loss dB (extra loss on every link)  --hd  --failover  --seed S
 *     --merge (two isolated groups form two networks, joined at 3 s)
 *     --rejoin (the last station's antenna is off from 11 s to 12.5 s: it rejoins a
 *               network whose frame counter has wrapped past 1024)
 *     --ppm X (max clock error)  --taps L  --self dB  --verbose  --quiet
 *     --stats-json FILE (write station 0's receive statistics of the measurement window)
 *     --rx-delay I:N (N extra samples of receive latency at station I, like a big
 *               IIO buffer: its loop delay grows by N)
 *     --max-echo N (loop delay search range in samples, as big IIO buffers need)
 *     --late I:T (station I is switched off until T seconds)
 *     --rx-jump I:T:N (at T, station I's receive stream is delayed by N samples, or
 *       skips -N samples: like a TX underflow or an RX overflow on a real radio)
 *     --cut A:B:T0:T1 (no signal between stations A and B from T0 to T1 seconds)
 *     --hd-on I:T (station I asks for half duplex from T seconds, like the app's switch)
 *     --slip-report S (each --rx-jump is also reported to that station's PHY S seconds
 *               later, like slip_watch reading the radio's underflow/overflow flags)
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <gnuradio/ofdma_mesh/air_core.h>
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/mcs.h>
#include <gnuradio/ofdma_mesh/phy_core.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <random>
#include <string>
#include <vector>

using namespace gr::ofdma_mesh;
using cf = std::complex<float>;

struct options {
    int stations = 3;
    double seconds = 4.0;
    int mcs = 10;
    bool ideal = false;
    double loss = 0.0;
    bool hd = false;
    bool failover = false;
    bool merge = false;
    bool rejoin = false;
    uint64_t seed = 7;
    double ppm = 2.0;
    int taps = 2;
    double self_iso = 30.0;
    bool verbose = false;
    bool quiet = false;
    bool quick = false;
    double measure_from = 2.0;
    bool hub_like = false; // oscillators drawn like the Fake Air hub's (fake_air seed = seed)
    bool no_iq = false, no_pn = false, no_pa = false;
    bool no_wl = false;    // switch the own-echo image canceller off
    double agc_dbfs = 999; // override the AGC target
    int adc_bits = 0;      // override the converters' resolution
    std::string stats_json; // write station 0's receive statistics here
    std::map<int, int> rx_delay;     // station -> extra receive latency (samples)
    std::map<int, double> late;      // station -> switched on at (s)
    struct cut_t { int a, b; double t0, t1; };
    std::vector<cut_t> cuts;         // link outages
    std::map<int, double> hd_on;     // station -> asks for half duplex from (s)
    struct jump_t { int i; double t; int n; };
    std::vector<jump_t> jumps;       // receive stream shifts (sample drops/inserts)
    int max_echo = -1;               // loop delay search range (-1 = the PHY's own)
    double slip_report = -1;         // report each jump to the PHY this many seconds later
};

// SINR thresholds (dB) for 10% BLER in AWGN with 996 data REs, from qa_codec --bler 400
static const double k_thr[28] = { -5.0,  -3.25, -1.0,  0.75,  2.5,   4.5,   5.5,   6.25,  7.25,  8.25,
                                  9.0,   10.0,  11.0,  12.0,  12.75, 13.5,  14.75, 15.5,  16.25, 17.75,
                                  18.25, 19.0,  20.25, 21.0,  22.0,  23.25, 24.25, 24.75 };

static std::vector<uint8_t> make_payload(int src, uint32_t counter, int nbytes)
{
    std::vector<uint8_t> p(nbytes);
    uint64_t s = (uint64_t)src * 1000003ULL + counter * 7919ULL + 1;
    for (int i = 0; i < nbytes; i++) {
        s ^= s << 13;
        s ^= s >> 7;
        s ^= s << 17;
        p[i] = (uint8_t)s;
    }
    p[0] = (uint8_t)(counter >> 24);
    p[1] = (uint8_t)(counter >> 16);
    p[2] = (uint8_t)(counter >> 8);
    p[3] = (uint8_t)counter;
    p[4] = (uint8_t)src;
    return p;
}

struct link_stats {
    int sent = 0, ok = 0, fail = 0, wrong = 0;
    double sinr_sum = 0;
    int sinr_n = 0;
};

int main(int argc, char** argv)
{
    options o;
    for (int a = 1; a < argc; a++) {
        std::string s = argv[a];
        auto next = [&]() { return a + 1 < argc ? argv[++a] : "0"; };
        if (s == "--stations")
            o.stations = std::atoi(next());
        else if (s == "--seconds")
            o.seconds = std::atof(next());
        else if (s == "--mcs")
            o.mcs = std::atoi(next());
        else if (s == "--ideal")
            o.ideal = true;
        else if (s == "--loss")
            o.loss = std::atof(next());
        else if (s == "--hd")
            o.hd = true;
        else if (s == "--failover")
            o.failover = true;
        else if (s == "--merge")
            o.merge = true;
        else if (s == "--rejoin")
            o.rejoin = true;
        else if (s == "--seed")
            o.seed = std::strtoull(next(), nullptr, 10);
        else if (s == "--ppm")
            o.ppm = std::atof(next());
        else if (s == "--taps")
            o.taps = std::atoi(next());
        else if (s == "--self")
            o.self_iso = std::atof(next());
        else if (s == "--verbose")
            o.verbose = true;
        else if (s == "--quiet")
            o.quiet = true;
        else if (s == "--quick")
            o.quick = true;
        else if (s == "--from")
            o.measure_from = std::atof(next());
        else if (s == "--hub-like")
            o.hub_like = true;
        else if (s == "--no-iq")
            o.no_iq = true;
        else if (s == "--no-pn")
            o.no_pn = true;
        else if (s == "--no-pa")
            o.no_pa = true;
        else if (s == "--no-image-cancel")
            o.no_wl = true;
        else if (s == "--agc")
            o.agc_dbfs = std::atof(next());
        else if (s == "--bits")
            o.adc_bits = std::atoi(next());
        else if (s == "--max-echo")
            o.max_echo = std::atoi(next());
        else if (s == "--stats-json")
            o.stats_json = next();
        else if (s == "--rx-delay") {
            int i = 0, n = 0;
            if (std::sscanf(next(), "%d:%d", &i, &n) == 2)
                o.rx_delay[i] = n;
        } else if (s == "--late") {
            int i = 0;
            double t = 0;
            if (std::sscanf(next(), "%d:%lf", &i, &t) == 2)
                o.late[i] = t;
        } else if (s == "--cut") {
            options::cut_t c{};
            if (std::sscanf(next(), "%d:%d:%lf:%lf", &c.a, &c.b, &c.t0, &c.t1) == 4)
                o.cuts.push_back(c);
        } else if (s == "--rx-jump") {
            options::jump_t j{};
            if (std::sscanf(next(), "%d:%lf:%d", &j.i, &j.t, &j.n) == 3)
                o.jumps.push_back(j);
        } else if (s == "--slip-report") {
            o.slip_report = std::atof(next());
        } else if (s == "--hd-on") {
            int i = 0;
            double t = 0;
            if (std::sscanf(next(), "%d:%lf", &i, &t) == 2)
                o.hd_on[i] = t;
        }
    }
    if (o.failover && o.seconds < 9)
        o.seconds = 9;
    // in a quick failover check, judge the network after station 0 has rejoined
    if (o.failover && o.quick && o.measure_from < 7.0)
        o.measure_from = 7.0;
    if (o.merge && o.seconds < 12)
        o.seconds = 12;
    if (o.rejoin && o.seconds < 17)
        o.seconds = 17;
    if (o.rejoin && o.measure_from < 15.0)
        o.measure_from = 15.0;
    if (o.merge && o.measure_from < o.seconds - 2.5)
        o.measure_from = o.seconds - 2.5;

    const int N = o.stations;
    air_config ac;
    ac.n_stations = N;
    ac.seed = o.seed;
    ac.self_isolation_db = o.self_iso;
    ac.multipath_taps = o.taps;
    std::mt19937_64 rng(o.hub_like ? o.seed * 7919u + 17u : o.seed);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    for (int i = 0; i < N; i++) {
        air_station_config sc;
        sc.ppm = o.ideal ? 0.0 : o.ppm * u(rng);
        sc.tx_power_dbm = -10.0;
        // stations on a circle of radius 2.5 m
        sc.x = 2.5 * std::cos(2 * M_PI * i / N);
        sc.y = 2.5 * std::sin(2 * M_PI * i / N);
        ac.stations.push_back(sc);
    }
    if (o.no_iq)
        ac.iq_gain_db = ac.iq_phase_deg = 0;
    if (o.no_pn)
        ac.phase_noise_deg = 0;
    if (o.no_pa)
        ac.pa_sat = 100.0;
    if (o.agc_dbfs < 100)
        ac.agc_target_dbfs = o.agc_dbfs;
    if (o.ideal) {
        ac.phase_noise_deg = 0;
        ac.iq_gain_db = 0;
        ac.iq_phase_deg = 0;
        ac.pa_sat = 100.0;
        ac.dac_bits = 16;
        ac.adc_bits = 16;
        ac.multipath_taps = 1;
    }
    if (o.adc_bits > 0)
        ac.dac_bits = ac.adc_bits = o.adc_bits;
    if (o.loss != 0.0) {
        ac.link_loss_db.assign(N * N, std::nan(""));
        air_core tmp(ac);
        for (int i = 0; i < N; i++)
            for (int j = 0; j < N; j++)
                ac.link_loss_db[i * N + j] = -tmp.link_gain_db(i, j) + (i == j ? 0.0 : o.loss);
    }
    air_core air(ac);
    if (!o.quiet)
        std::printf("%s", air.describe().c_str());
    // --merge: stations [0, N/2) and [N/2, N) cannot hear each other until 3 s
    std::vector<double> saved_loss(N * N, 0.0);
    auto group = [&](int i) { return i < N / 2 ? 0 : 1; };
    if (o.merge)
        for (int i = 0; i < N; i++)
            for (int j = i + 1; j < N; j++)
                if (group(i) != group(j)) {
                    saved_loss[i * N + j] = -air.link_gain_db(i, j);
                    air.set_link_loss_db(i, j, 200.0);
                }
    bool merged = false;

    std::vector<std::unique_ptr<phy_core>> phy;
    for (int i = 0; i < N; i++) {
        phy_config pc;
        pc.station_id = i;
        pc.half_duplex = o.hd;
        pc.image_cancel = !o.no_wl;
        if (o.max_echo >= 0)
            pc.max_echo_delay = o.max_echo;
        phy.emplace_back(new phy_core(pc));
    }

    // --rx-delay: a FIFO of zeros in front of the station's receiver
    std::vector<std::deque<cf>> rx_fifo(N);
    for (auto& kv : o.rx_delay)
        if (kv.first >= 0 && kv.first < N)
            rx_fifo[kv.first].assign((size_t)std::max(0, kv.second), cf(0, 0));
    // --late: off until its time
    std::vector<bool> late_on(N, true);
    for (auto& kv : o.late)
        if (kv.first >= 0 && kv.first < N) {
            late_on[kv.first] = false;
            air.set_enabled(kv.first, false);
            phy[kv.first]->set_enabled(false);
        }
    std::vector<int> cut_state(o.cuts.size(), 0); // 0 before, 1 cut, 2 restored
    std::vector<double> cut_saved(o.cuts.size(), 0.0);
    std::vector<bool> hd_done(N, false);
    std::vector<bool> jump_done(o.jumps.size(), false);
    std::vector<int64_t> report_at(o.jumps.size(), -1); // when to report the jump (sample)
    std::vector<bool> use_fifo(N, false);
    std::vector<int64_t> drop_pending(N, 0);
    for (auto& kv : o.rx_delay)
        if (kv.first >= 0 && kv.first < N)
            use_fifo[kv.first] = true;
    for (auto& j : o.jumps)
        if (j.i >= 0 && j.i < N)
            use_fifo[j.i] = true;

    std::vector<uint32_t> counter(N, 1);
    std::map<uint64_t, std::pair<int, uint32_t>> tb_meta; // tb id -> (mcs, counter)
    std::map<std::pair<int, uint32_t>, bool> counted;     // (src, counter) sent in window
    std::vector<std::vector<link_stats>> ls(N, std::vector<link_stats>(N));
    std::vector<double> last_sinr(N * N, -99);
    const int CH = 960;
    std::vector<cf> rx(CH), tx(CH);
    const int64_t total = (int64_t)(o.seconds * 1.92e6);
    const int64_t meas0 = (int64_t)(o.measure_from * 1.92e6);
    const int64_t meas1 = total - (int64_t)(0.25 * 1.92e6);
    bool off_done = false, on_done = false;
    bool rj_off = false, rj_on = false;
    auto t_start = std::chrono::steady_clock::now();
    uint64_t next_id = 1;
    int false_pass = 0;
    int decode_jobs = 0;
    bool stats_reset = false;

    while (air.air_time() < total) {
        const int64_t now = air.air_time();
        if (!stats_reset && now >= meas0) {
            // receive statistics cover the measurement window only
            stats_reset = true;
            for (int i = 0; i < N; i++)
                phy[i]->take_rx_stats();
        }
        if (o.failover && !off_done && now > (int64_t)(4.0 * 1.92e6)) {
            off_done = true;
            air.set_enabled(0, false);
            phy[0]->set_enabled(false);
        }
        if (o.merge && !merged && now > (int64_t)(3.0 * 1.92e6)) {
            merged = true;
            for (int i = 0; i < N; i++)
                for (int j = i + 1; j < N; j++)
                    if (group(i) != group(j))
                        air.set_link_loss_db(i, j, saved_loss[i * N + j]);
            if (!o.quiet)
                std::printf("[air t=%.3fs] the two groups can hear each other now\n", now / 1.92e6);
        }
        if (o.failover && !on_done && now > (int64_t)(6.5 * 1.92e6)) {
            on_done = true;
            air.set_enabled(0, true);
            phy[0]->set_enabled(true);
        }
        // --rejoin: only the antenna goes; the PHY keeps running and must find the
        // network again on its own
        if (o.rejoin && !rj_off && now > (int64_t)(11.0 * 1.92e6)) {
            rj_off = true;
            air.set_enabled(N - 1, false);
        }
        if (o.rejoin && !rj_on && now > (int64_t)(12.5 * 1.92e6)) {
            rj_on = true;
            air.set_enabled(N - 1, true);
        }
        for (int i = 0; i < N; i++) {
            if (!late_on[i] && now >= (int64_t)(o.late[i] * 1.92e6)) {
                late_on[i] = true;
                air.set_enabled(i, true);
                phy[i]->set_enabled(true);
            }
            if (!hd_done[i] && o.hd_on.count(i) && now >= (int64_t)(o.hd_on[i] * 1.92e6)) {
                hd_done[i] = true;
                phy[i]->set_half_duplex(true);
                if (!o.quiet)
                    std::printf("[air t=%.3fs] station %d asks for half duplex\n", now / 1.92e6, i);
            }
        }
        for (size_t c = 0; c < o.jumps.size(); c++) {
            const auto& j = o.jumps[c];
            if (jump_done[c] || now < (int64_t)(j.t * 1.92e6) || j.i < 0 || j.i >= N)
                continue;
            jump_done[c] = true;
            if (o.slip_report >= 0)
                report_at[c] = now + (int64_t)(o.slip_report * 1.92e6);
            if (j.n > 0)
                rx_fifo[j.i].insert(rx_fifo[j.i].begin(), (size_t)j.n, cf(0, 0));
            else
                for (int m = 0; m < -j.n; m++) {
                    if (!rx_fifo[j.i].empty())
                        rx_fifo[j.i].pop_front();
                    else
                        drop_pending[j.i]++;
                }
            if (!o.quiet)
                std::printf("[air t=%.3fs] station %d receive stream %s %d samples\n",
                            now / 1.92e6, j.i, j.n > 0 ? "delayed by" : "skips", std::abs(j.n));
        }
        for (size_t c = 0; c < o.jumps.size(); c++) {
            if (report_at[c] < 0 || now < report_at[c])
                continue;
            report_at[c] = -1;
            phy[o.jumps[c].i]->report_slip(o.jumps[c].n > 0 ? "tx" : "rx");
        }
        for (size_t c = 0; c < o.cuts.size(); c++) {
            const auto& ct = o.cuts[c];
            if (cut_state[c] == 0 && now >= (int64_t)(ct.t0 * 1.92e6)) {
                cut_state[c] = 1;
                cut_saved[c] = -air.link_gain_db(ct.a, ct.b);
                air.set_link_loss_db(ct.a, ct.b, 200.0);
                if (!o.quiet)
                    std::printf("[air t=%.3fs] link %d-%d cut\n", now / 1.92e6, ct.a, ct.b);
            } else if (cut_state[c] == 1 && now >= (int64_t)(ct.t1 * 1.92e6)) {
                cut_state[c] = 2;
                air.set_link_loss_db(ct.a, ct.b, cut_saved[c]);
                if (!o.quiet)
                    std::printf("[air t=%.3fs] link %d-%d back\n", now / 1.92e6, ct.a, ct.b);
            }
        }
        for (int i = 0; i < N; i++) {
            const int k = air.pull_rx(i, rx.data(), CH);
            if (k == 0)
                continue;
            if (use_fifo[i]) {
                for (int m = 0; m < k; m++) {
                    if (drop_pending[i] > 0)
                        drop_pending[i]--;
                    else
                        rx_fifo[i].push_back(rx[m]);
                }
                for (int m = 0; m < k; m++) {
                    if (rx_fifo[i].empty()) {
                        rx[m] = cf(0, 0);
                    } else {
                        rx[m] = rx_fifo[i].front();
                        rx_fifo[i].pop_front();
                    }
                }
            }
            phy[i]->work(rx.data(), tx.data(), k);
            air.push_tx(i, tx.data(), k);

            for (auto& line : phy[i]->take_log())
                if (!o.quiet)
                    std::printf("%s\n", line.c_str());
            // traffic
            for (auto& t : phy[i]->take_ticks()) {
                if (t.data_sent) {
                    auto it = tb_meta.find(t.tb_id);
                    if (it != tb_meta.end() && now >= meas0 && now < meas1) {
                        counted[{ i, it->second.second }] = true;
                        for (int j = 0; j < N; j++)
                            if (j != i)
                                ls[i][j].sent++;
                    }
                }
                if (t.queue_len < 2) {
                    const auto stt = phy[i]->status();
                    if (stt.state != "coordinator" && stt.state != "synced")
                        continue;
                    if (stt.echo_delay < 0)
                        continue;
                    int mcs = o.mcs;
                    if (mcs < 0) {
                        // pick the MCS for the worst destination with a 2 dB margin
                        double worst = 99;
                        for (int j = 0; j < N; j++)
                            if (j != i)
                                worst = std::min(worst, last_sinr[i * N + j]);
                        mcs = 0;
                        for (int m = 27; m >= 0; m--)
                            if (worst >= k_thr[m] + 2.0) {
                                mcs = m;
                                break;
                            }
                    }
                    const int nbytes = nr_tbs_mcs(frame::N_DATA_RE, mcs) / 8;
                    tx_tb tb;
                    tb.id = next_id++;
                    tb.mcs = mcs;
                    tb.dest_mask = frame::BROADCAST & ~(1 << i);
                    tb.payload = make_payload(i, counter[i], nbytes);
                    if (phy[i]->push_tx_tb(tb)) {
                        tb_meta[tb.id] = { mcs, counter[i] };
                        counter[i]++;
                    }
                }
            }
            for (auto& c : phy[i]->take_ctrl()) {
                last_sinr[c.src * N + i] = c.sinr_db;
                if (now >= meas0 && now < meas1) {
                    ls[c.src][i].sinr_sum += c.sinr_db;
                    ls[c.src][i].sinr_n++;
                }
                if (o.verbose)
                    std::printf("  st%d ctrl from %d fn %d mcs %d sinr %.1f tau %.2f cfo %.1f\n",
                                i,
                                c.src,
                                c.frame_no,
                                c.mcs,
                                c.sinr_db,
                                c.tau,
                                c.cfo_res_hz);
            }
            for (auto& j : phy[i]->take_jobs()) {
                decode_jobs++;
                const auto mi = nr_mcs(j.mcs);
                auto p = nr_tb_params(j.tbs, mi.r1024 / 1024.0, frame::N_DATA_RE * mi.qm, mi.qm, 0);
                std::vector<uint8_t> bits;
                const bool ok = nr_tb_decode(j.llr.data(), p, j.c_init, 20, bits);
                auto bytes = bits_to_bytes(bits);
                const uint32_t cnt = ((uint32_t)bytes[0] << 24) | ((uint32_t)bytes[1] << 16) |
                                     ((uint32_t)bytes[2] << 8) | bytes[3];
                // failures are attributed by time, successes by the TB's own counter
                const bool in_window = ok ? counted.count({ j.src, cnt }) > 0
                                          : (now >= meas0 + 2 * 19200 && now < meas1);
                if (ok) {
                    const auto expect = make_payload(j.src, cnt, (int)bytes.size());
                    if (expect != bytes) {
                        false_pass++;
                        if (in_window)
                            ls[j.src][i].wrong++;
                    } else if (in_window) {
                        ls[j.src][i].ok++;
                    }
                } else if (in_window) {
                    ls[j.src][i].fail++;
                }
            }
        }
        air.process();
    }
    const double wall =
        std::chrono::duration<double>(std::chrono::steady_clock::now() - t_start).count();

    // summary
    std::printf("\nsimulated %.1f s in %.1f s wall (%.2fx real time), %d decode jobs\n",
                o.seconds,
                wall,
                o.seconds / wall,
                decode_jobs);
    for (int i = 0; i < N; i++) {
        const auto s = phy[i]->status();
        std::printf("station %d: %-11s coord %d frame %4d cfo %+8.1f Hz D %6d echo err %+.2f "
                    "ctrl ok %llu fail %llu tb sent %llu jobs %llu sync losses %llu searches %llu slips %llu "
                    "radio slips %llu re-measures %llu\n",
                    i,
                    s.state.c_str(),
                    s.coord_id,
                    s.frame_no,
                    s.cfo_hz,
                    s.echo_delay,
                    s.echo_error,
                    (unsigned long long)s.ctrl_ok,
                    (unsigned long long)s.ctrl_fail,
                    (unsigned long long)s.tb_sent,
                    (unsigned long long)s.jobs,
                    (unsigned long long)s.sync_losses,
                    (unsigned long long)s.sync_searches,
                    (unsigned long long)s.sync_slips,
                    (unsigned long long)s.radio_slips,
                    (unsigned long long)s.echo_remeasures);
    }
    std::printf("link results in the measurement window (src -> dst: decoded/sent, mean SINR):\n");
    int total_sent = 0, total_ok = 0;
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++) {
            if (i == j)
                continue;
            const auto& l = ls[i][j];
            total_sent += l.sent;
            total_ok += l.ok;
            std::printf("  %d -> %d: %4d/%4d  fail %3d  wrong %d  SINR %.1f dB\n",
                        i,
                        j,
                        l.ok,
                        l.sent,
                        l.fail,
                        l.wrong,
                        l.sinr_n ? l.sinr_sum / l.sinr_n : -99.0);
        }
    const double ratio = total_sent ? (double)total_ok / total_sent : 0.0;
    std::printf("overall %d/%d = %.4f, false CRC passes %d\n", total_ok, total_sent, ratio, false_pass);

    // receive statistics (constellation, EVM, per-subcarrier SNR, spectrum)
    bool stats_ok = true;
    std::printf("receive statistics in the measurement window (dst <- src):\n");
    for (int i = 0; i < N; i++) {
        const phy_rx_stats st = phy[i]->take_rx_stats();
        if (st.frames <= 0 || st.psd_dbfs.size() != (size_t)frame::FFT) {
            std::printf("  station %d: no statistics\n", i);
            stats_ok = false;
            continue;
        }
        // own sub-band (the loud echo) must stand above the DC bin and the band edges
        const int k_mid = frame::subband_k(i, frame::SB_WIDTH / 2);
        const double own = st.psd_dbfs[(size_t)(k_mid + frame::FFT / 2)];
        const double edge = st.psd_dbfs[(size_t)(60 + frame::FFT / 2)];
        if (!(own > edge + 15.0)) {
            std::printf("  station %d: spectrum looks wrong (own %.1f, edge %.1f dBFS)\n", i, own, edge);
            stats_ok = false;
        }
        for (const auto& l : st.links) {
            double sc_min = 99, sc_max = -99;
            for (float v : l.sc_snr_db) {
                sc_min = std::min(sc_min, (double)v);
                sc_max = std::max(sc_max, (double)v);
            }
            std::printf("  %d <- %d: frames %d (data %d) mcs %2d qm %d SINR %5.1f dB EVM %5.1f%% "
                        "(%6.1f dB) SNR per subcarrier %.1f..%.1f dB, %zu points\n",
                        i, l.src, l.frames, l.data_frames, l.mcs, l.qm, l.sinr_db, l.evm_pct,
                        l.evm_db, sc_min, sc_max, l.points.size());
            if (l.frames < 10 || l.points.size() < 64 || l.sc_snr_db.size() != (size_t)frame::SB_WIDTH)
                stats_ok = false;
            double pw = 0;
            for (const auto& p : l.points)
                pw += std::norm(p);
            pw /= std::max<size_t>(1, l.points.size());
            // noise adds power at low SINR, so only judge the scale on good links
            if (l.sinr_db > 10 && (pw < 0.7 || pw > 1.4)) {
                std::printf("    points not at unit power (%.2f)\n", pw);
                stats_ok = false;
            }
            // decision-directed EVM tracks the pilot SINR where decisions are mostly right
            if (l.sinr_db > 8 && l.sinr_db < 22 && std::fabs(-l.evm_db - l.sinr_db) > 6.0) {
                std::printf("    EVM and SINR disagree\n");
                stats_ok = false;
            }
        }
        if (i == 0 && !o.stats_json.empty()) {
            FILE* fp = std::fopen(o.stats_json.c_str(), "w");
            if (fp) {
                std::fprintf(fp, "{\"frames\": %d, \"psd_dbfs\": [", st.frames);
                for (size_t k = 0; k < st.psd_dbfs.size(); k++)
                    std::fprintf(fp, "%s%.2f", k ? ", " : "", st.psd_dbfs[k]);
                std::fprintf(fp, "], \"links\": [");
                for (size_t n = 0; n < st.links.size(); n++) {
                    const auto& l = st.links[n];
                    std::fprintf(fp, "%s{\"src\": %d, \"frames\": %d, \"mcs\": %d, \"qm\": %d, "
                                     "\"sinr_db\": %.2f, \"evm_pct\": %.2f, \"sc_snr_db\": [",
                                 n ? ", " : "", l.src, l.frames, l.mcs, l.qm, l.sinr_db, l.evm_pct);
                    for (size_t k = 0; k < l.sc_snr_db.size(); k++)
                        std::fprintf(fp, "%s%.2f", k ? ", " : "", l.sc_snr_db[k]);
                    std::fprintf(fp, "], \"chan_db\": [");
                    for (size_t k = 0; k < l.chan_db.size(); k++)
                        std::fprintf(fp, "%s%.2f", k ? ", " : "", l.chan_db[k]);
                    std::fprintf(fp, "], \"points\": [");
                    for (size_t k = 0; k < l.points.size(); k++)
                        std::fprintf(fp, "%s[%.4f, %.4f]", k ? ", " : "", l.points[k].real(),
                                     l.points[k].imag());
                    std::fprintf(fp, "]}");
                }
                std::fprintf(fp, "]}\n");
                std::fclose(fp);
            }
        }
    }
    std::printf("receive statistics %s\n", stats_ok ? "look right" : "look WRONG");

    if (o.quick) {
        bool pass = ratio > 0.97 && false_pass == 0 && total_sent > 100 && stats_ok;
        // after a failover station 1 keeps the network; station 0 rejoins it
        // with --late stations, the first station on from the start takes the role
        int expect_coord = o.failover ? 1 : 0;
        if (!o.failover)
            while (expect_coord < N - 1 && o.late.count(expect_coord))
                expect_coord++;
        for (int i = 0; i < N; i++) {
            const auto s = phy[i]->status();
            pass &= s.echo_delay >= 0;
            pass &= (s.state == "coordinator") == (i == expect_coord);
            pass &= s.coord_id == expect_coord;
            if (!o.quiet || std::getenv("QA_WHY"))
                std::printf("check station %d: state %s coord %d echo %d (expect coordinator %d)\n", i,
                            s.state.c_str(), s.coord_id, (int)s.echo_delay, expect_coord);
        }
        std::printf("%s\n", pass ? "PASS" : "FAIL");
        return pass ? 0 : 1;
    }
    return 0;
}
