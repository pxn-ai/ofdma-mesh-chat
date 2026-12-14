/* -*- c++ -*- */
/*
 * Air interface constants and helpers for the OFDMA mesh.
 *
 * Numerology: fs 1.92 MS/s, 128-point FFT (15 kHz subcarriers), 32-sample CP,
 * 120 symbols per 10 ms frame. 72 used subcarriers split into 5 station
 * sub-bands of 12 subcarriers with 2 guard subcarriers between them.
 *
 * Symbol 0 carries the coordinator's sync symbol (Zadoff-Chu on even
 * subcarriers, so its time-domain halves repeat). Pilot symbols are 1, 7, ..., 115.
 * The remaining 99 symbols carry, per station sub-band, 192 control REs followed by
 * 996 data REs (frequency first, then time).
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_FRAME_H
#define INCLUDED_OFDMA_MESH_FRAME_H

#include <gnuradio/ofdma_mesh/api.h>
#include <complex>
#include <cstdint>
#include <vector>

namespace gr {
namespace ofdma_mesh {
namespace frame {

constexpr double FS = 1.92e6;
constexpr int FFT = 128;
constexpr int CP = 32;
constexpr int SYM_LEN = FFT + CP;            // 160
constexpr int N_SYM = 120;
constexpr int FRAME_LEN = SYM_LEN * N_SYM;   // 19200 samples = 10 ms
constexpr int N_USED = 72;
constexpr int MAX_STATIONS = 5;
constexpr int SB_WIDTH = 12;
constexpr int SB_STRIDE = 14;
constexpr int SB_OFFSET = 2;
constexpr int N_PILOT_SYM = 20;
constexpr int PILOT_FIRST = 1;
constexpr int PILOT_STEP = 6;
constexpr int N_DATA_SYM = N_SYM - 1 - N_PILOT_SYM;        // 99
constexpr int N_RE = N_DATA_SYM * SB_WIDTH;                 // 1188
constexpr int N_CTRL_RE = 192;
constexpr int N_DATA_RE = N_RE - N_CTRL_RE;                 // 996
constexpr int CTRL_BITS = 32;
constexpr int CTRL_CODED_BITS = 2 * N_CTRL_RE;              // 384
constexpr int MCS_NONE = 31;
constexpr int BROADCAST = (1 << MAX_STATIONS) - 1;
//! Per-RE amplitude so one station's 12-subcarrier signal has RMS 0.25 (-12 dBFS).
constexpr float RE_AMP = 0.0721687836f;      // 0.25 / sqrt(12)
//! Per-RE amplitude of the 36-subcarrier sync symbol: RMS 0.445 (-7 dBFS), 5 dB above
//! a station's sub-band, with peaks below 0.9 for every root. Only the coordinator
//! sends in symbol 0, so the boost keeps the sync about as loud as a busy data symbol
//! and lets stations acquire at low SNR.
constexpr float SYNC_RE_AMP = 0.0741163453f; // 0.25 * 10^(5/20) / sqrt(36)

//! Subcarrier index k (-36..-1, 1..36) of logical subcarrier l (0..71).
OFDMA_MESH_API int logical_to_k(int l);
//! FFT bin (0..127) of subcarrier k.
OFDMA_MESH_API int k_to_bin(int k);
//! Subcarrier k of subcarrier i (0..11) in station sub-band sb (0..4).
OFDMA_MESH_API int subband_k(int sb, int i);
//! FFT bin of subcarrier i in sub-band sb.
OFDMA_MESH_API int subband_bin(int sb, int i);
OFDMA_MESH_API bool is_pilot_symbol(int sym);
//! Pilot symbol index (0..19) of a pilot symbol, -1 otherwise.
OFDMA_MESH_API int pilot_index(int sym);
//! The 99 non-pilot symbol indices after the sync symbol, ascending.
OFDMA_MESH_API const std::vector<int>& data_symbols();
//! Unit-magnitude QPSK pilot of a station.
OFDMA_MESH_API std::complex<float> pilot(int station, int sym, int i);
//! Zadoff-Chu root used by a coordinator.
OFDMA_MESH_API int zc_root(int coord_id);
//! Frequency-domain sync symbol (128 bins, unit power per used bin, not scaled).
OFDMA_MESH_API const std::vector<std::complex<float>>& sync_bins(int coord_id);
//! Time-domain sync symbol without CP (128 samples), scaled by SYNC_RE_AMP.
OFDMA_MESH_API const std::vector<std::complex<float>>& sync_waveform(int coord_id);

struct OFDMA_MESH_API control_word {
    int src = 0;
    int frame_no = 0;     //!< 10 bits
    int mcs = MCS_NONE;   //!< 0..27, 31 = no data
    int dest_mask = 0;    //!< bit per destination station
    int mode = 0;         //!< 0 full duplex, 1 half duplex (set by the coordinator)
    int coord = 0;        //!< coordinator id
    int active_mask = 0;  //!< stations the sender currently hears (itself included)
};

OFDMA_MESH_API uint32_t pack_control(const control_word& c);
OFDMA_MESH_API control_word unpack_control(uint32_t v);
//! Scrambling seeds.
OFDMA_MESH_API uint32_t ctrl_cinit(int src);
OFDMA_MESH_API uint32_t data_cinit(int src, int frame_no);
OFDMA_MESH_API uint32_t filler_cinit(int src, int frame_no);

} // namespace frame
} // namespace ofdma_mesh
} // namespace gr

#endif
