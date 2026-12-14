/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <gnuradio/ofdma_mesh/mcs.h>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {

namespace {

struct row {
    int qm;
    double r1024;
};

// TS 38.214 Table 5.1.3.1-2 (MCS index table 2 for PDSCH), indices 0..27.
const row k_table[] = {
    { 2, 120 },   { 2, 193 },   { 2, 308 },   { 2, 449 },   { 2, 602 },   { 4, 378 },
    { 4, 434 },   { 4, 490 },   { 4, 553 },   { 4, 616 },   { 4, 658 },   { 6, 466 },
    { 6, 517 },   { 6, 567 },   { 6, 616 },   { 6, 666 },   { 6, 719 },   { 6, 772 },
    { 6, 822 },   { 6, 873 },   { 8, 682.5 }, { 8, 711 },   { 8, 754 },   { 8, 797 },
    { 8, 841 },   { 8, 885 },   { 8, 916.5 }, { 8, 948 },
};
const int k_count = sizeof(k_table) / sizeof(k_table[0]);

// TS 38.214 Table 5.1.3.2-1: TBS for N_info <= 3824.
const int k_tbs_table[] = {
    24,   32,   40,   48,   56,   64,   72,   80,   88,   96,   104,  112,  120,  128,
    136,  144,  152,  160,  168,  176,  184,  192,  208,  224,  240,  256,  272,  288,
    304,  320,  336,  352,  368,  384,  408,  432,  456,  480,  504,  528,  552,  576,
    608,  640,  672,  704,  736,  768,  808,  848,  888,  928,  984,  1032, 1064, 1128,
    1160, 1192, 1224, 1256, 1288, 1320, 1352, 1416, 1480, 1544, 1608, 1672, 1736, 1800,
    1864, 1928, 2024, 2088, 2152, 2216, 2280, 2408, 2472, 2536, 2600, 2664, 2728, 2792,
    2856, 2976, 3104, 3240, 3368, 3496, 3624, 3752, 3824
};

long ceil_div(long a, long b) { return (a + b - 1) / b; }

} // namespace

int nr_mcs_count() { return k_count; }

mcs_info nr_mcs(int index)
{
    if (index < 0 || index >= k_count)
        throw std::out_of_range("nr_mcs: index out of range");
    mcs_info m;
    m.index = index;
    m.qm = k_table[index].qm;
    m.r1024 = k_table[index].r1024;
    m.se = m.qm * m.r1024 / 1024.0;
    return m;
}

int nr_tbs(int n_re, int qm, double r)
{
    const double n_info = (double)n_re * r * qm;
    if (n_info < 1.0)
        return 0;
    if (n_info <= 3824.0) {
        int n = 3;
        if (n_info > 512.0)
            n = (int)std::floor(std::log2(n_info)) - 6;
        const long p = 1L << n;
        const long nip = std::max(24L, p * (long)std::floor(n_info / (double)p));
        for (int v : k_tbs_table) {
            if (v >= nip)
                return v;
        }
        return 3824;
    }
    const int n = (int)std::floor(std::log2(n_info - 24.0)) - 5;
    const long p = 1L << n;
    const long nip = std::max(3840L, p * (long)std::lround((n_info - 24.0) / (double)p));
    long C = 1;
    if (r <= 0.25)
        C = ceil_div(nip + 24, 3816);
    else if (nip > 8424)
        C = ceil_div(nip + 24, 8424);
    return (int)(8 * C * ceil_div(nip + 24, 8 * C) - 24);
}

int nr_tbs_mcs(int n_re, int mcs_index)
{
    const mcs_info m = nr_mcs(mcs_index);
    return nr_tbs(n_re, m.qm, m.r1024 / 1024.0);
}

} // namespace ofdma_mesh
} // namespace gr
