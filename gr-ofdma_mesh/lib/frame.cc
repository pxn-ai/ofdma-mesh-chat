/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "fft.h"
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <array>
#include <cmath>
#include <mutex>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {
namespace frame {

int logical_to_k(int l) { return l < 36 ? l - 36 : l - 35; }

int k_to_bin(int k) { return (k + FFT) % FFT; }

int subband_k(int sb, int i) { return logical_to_k(SB_OFFSET + SB_STRIDE * sb + i); }

int subband_bin(int sb, int i) { return k_to_bin(subband_k(sb, i)); }

bool is_pilot_symbol(int sym)
{
    return sym >= PILOT_FIRST && (sym - PILOT_FIRST) % PILOT_STEP == 0 &&
           (sym - PILOT_FIRST) / PILOT_STEP < N_PILOT_SYM;
}

int pilot_index(int sym) { return is_pilot_symbol(sym) ? (sym - PILOT_FIRST) / PILOT_STEP : -1; }

const std::vector<int>& data_symbols()
{
    static const std::vector<int> syms = [] {
        std::vector<int> v;
        for (int s = 1; s < N_SYM; s++)
            if (!is_pilot_symbol(s))
                v.push_back(s);
        return v;
    }();
    return syms;
}

namespace {

struct pilot_table {
    // [station][pilot index][subcarrier]
    std::complex<float> v[MAX_STATIONS][N_PILOT_SYM][SB_WIDTH];
    pilot_table()
    {
        const float a = 1.0f / std::sqrt(2.0f);
        uint8_t c[2 * SB_WIDTH];
        for (int st = 0; st < MAX_STATIONS; st++)
            for (int p = 0; p < N_PILOT_SYM; p++) {
                const int sym = PILOT_FIRST + PILOT_STEP * p;
                nr_gold_sequence(0x5000u + 256u * st + sym, 2 * SB_WIDTH, c);
                for (int i = 0; i < SB_WIDTH; i++)
                    v[st][p][i] = std::complex<float>(a * (1 - 2 * c[2 * i]),
                                                      a * (1 - 2 * c[2 * i + 1]));
            }
    }
};

const pilot_table& pilots()
{
    static const pilot_table t;
    return t;
}

const int k_roots[MAX_STATIONS] = { 5, 11, 17, 23, 29 };

struct sync_tables {
    std::vector<std::complex<float>> bins[MAX_STATIONS];
    std::vector<std::complex<float>> wave[MAX_STATIONS];
    sync_tables()
    {
        detail::fft_radix2 f(FFT);
        for (int id = 0; id < MAX_STATIONS; id++) {
            const int u = k_roots[id];
            bins[id].assign(FFT, 0.0f);
            int n = 0;
            for (int k = -36; k <= 36; k += 2) {
                if (k == 0)
                    continue;
                const double ph = -M_PI * u * n * (n + 1) / 37.0;
                bins[id][k_to_bin(k)] =
                    std::complex<float>((float)std::cos(ph), (float)std::sin(ph));
                n++;
            }
            wave[id] = bins[id];
            for (auto& x : wave[id])
                x *= SYNC_RE_AMP;
            f.inverse(wave[id].data());
        }
    }
};

const sync_tables& syncs()
{
    static const sync_tables t;
    return t;
}

} // namespace

std::complex<float> pilot(int station, int sym, int i)
{
    const int p = pilot_index(sym);
    if (station < 0 || station >= MAX_STATIONS || p < 0 || i < 0 || i >= SB_WIDTH)
        throw std::out_of_range("pilot: bad index");
    return pilots().v[station][p][i];
}

int zc_root(int coord_id) { return k_roots[coord_id]; }

const std::vector<std::complex<float>>& sync_bins(int coord_id)
{
    if (coord_id < 0 || coord_id >= MAX_STATIONS)
        throw std::out_of_range("sync_bins: bad id");
    return syncs().bins[coord_id];
}

const std::vector<std::complex<float>>& sync_waveform(int coord_id)
{
    if (coord_id < 0 || coord_id >= MAX_STATIONS)
        throw std::out_of_range("sync_waveform: bad id");
    return syncs().wave[coord_id];
}

uint32_t pack_control(const control_word& c)
{
    uint32_t v = 0;
    v |= (uint32_t)(c.src & 0x7) << 29;
    v |= (uint32_t)(c.frame_no & 0x3FF) << 19;
    v |= (uint32_t)(c.mcs & 0x1F) << 14;
    v |= (uint32_t)(c.dest_mask & 0x1F) << 9;
    v |= (uint32_t)(c.mode & 0x1) << 8;
    v |= (uint32_t)(c.coord & 0x7) << 5;
    v |= (uint32_t)(c.active_mask & 0x1F);
    return v;
}

control_word unpack_control(uint32_t v)
{
    control_word c;
    c.src = (v >> 29) & 0x7;
    c.frame_no = (v >> 19) & 0x3FF;
    c.mcs = (v >> 14) & 0x1F;
    c.dest_mask = (v >> 9) & 0x1F;
    c.mode = (v >> 8) & 0x1;
    c.coord = (v >> 5) & 0x7;
    c.active_mask = v & 0x1F;
    return c;
}

uint32_t ctrl_cinit(int src) { return (0x2Du << 16) | ((uint32_t)src << 8) | 0x55u; }
uint32_t data_cinit(int src, int frame_no)
{
    return ((uint32_t)(src + 1) << 16) | (uint32_t)(frame_no & 0x3FF);
}
uint32_t filler_cinit(int src, int frame_no)
{
    return ((uint32_t)(src + 1) << 16) | (1u << 12) | (uint32_t)(frame_no & 0x3FF);
}

} // namespace frame
} // namespace ofdma_mesh
} // namespace gr
