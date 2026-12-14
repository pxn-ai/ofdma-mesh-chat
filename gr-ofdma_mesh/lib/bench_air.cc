/* -*- c++ -*- */
/*
 * Speed of the Fake Air channel model: air seconds computed per wall second.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include <gnuradio/ofdma_mesh/air_core.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

using namespace gr::ofdma_mesh;
using cf = std::complex<float>;

int main(int argc, char** argv)
{
    int n = 5, taps = 2;
    double seconds = 5.0;
    for (int a = 1; a < argc; a++) {
        if (!std::strcmp(argv[a], "--stations") && a + 1 < argc)
            n = std::atoi(argv[++a]);
        else if (!std::strcmp(argv[a], "--taps") && a + 1 < argc)
            taps = std::atoi(argv[++a]);
        else if (!std::strcmp(argv[a], "--seconds") && a + 1 < argc)
            seconds = std::atof(argv[++a]);
    }
    air_config c;
    c.n_stations = n;
    c.multipath_taps = taps;
    c.stations.resize(n);
    for (int i = 0; i < n; i++) {
        c.stations[i].ppm = 0.4 * (i - 2);
        c.stations[i].tx_power_dbm = -10;
        c.stations[i].x = 2.5 * std::cos(2 * M_PI * i / n);
        c.stations[i].y = 2.5 * std::sin(2 * M_PI * i / n);
    }
    c.threads = std::getenv("AIR_THREADS") ? std::atoi(std::getenv("AIR_THREADS")) : 0;
    air_core air(c);
    const int C = 960;
    std::mt19937 g(1);
    std::normal_distribution<float> nd(0.0f, 0.25f / std::sqrt(2.0f));
    std::vector<cf> tx(C * 8);
    for (auto& v : tx)
        v = cf(nd(g), nd(g));
    std::vector<cf> rx(4 * C);
    const int64_t total = (int64_t)(seconds * c.fs);
    double check = 0;
    const auto t0 = std::chrono::steady_clock::now();
    int64_t done = 0;
    int k = 0;
    double t_push = 0;
    while (done < total) {
        const auto tp = std::chrono::steady_clock::now();
        for (int i = 0; i < n; i++)
            air.push_tx(i, tx.data() + (k % 8) * C, C);
        t_push += std::chrono::duration<double>(std::chrono::steady_clock::now() - tp).count();
        air.process();
        for (int j = 0; j < n; j++) {
            const int m = air.pull_rx(j, rx.data(), (int)rx.size());
            if (m > 0)
                check += std::norm(rx[m / 2]);
        }
        done += C;
        k++;
    }
    const double wall =
        std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::printf("push_tx %.0f ns per air sample\n", 1e9 * t_push / total);
    std::printf("%d stations, %d taps: %.2f air s in %.2f wall s = %.2fx real time (%.0f ns per "
                "air sample) [%g]\n",
                n,
                taps,
                total / c.fs,
                wall,
                (total / c.fs) / wall,
                1e9 * wall / total,
                check);
    return 0;
}
