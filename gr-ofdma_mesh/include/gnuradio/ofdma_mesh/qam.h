/* -*- c++ -*- */
/*
 * Gray-mapped QPSK/16/64/256-QAM as in 3GPP TS 38.211 section 5.1, and
 * max-log soft demapping.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_QAM_H
#define INCLUDED_OFDMA_MESH_QAM_H

#include <gnuradio/ofdma_mesh/api.h>
#include <complex>
#include <cstdint>

namespace gr {
namespace ofdma_mesh {

/*!
 * \brief Map n_sym * qm bits (uint8 0/1) to unit average power symbols.
 * qm is 2, 4, 6 or 8.
 */
OFDMA_MESH_API void
nr_qam_map(const uint8_t* bits, int n_sym, int qm, std::complex<float>* out);

/*!
 * \brief Max-log LLRs (positive means bit 0) for equalized symbols.
 * \param y equalized symbols
 * \param snr per-symbol post-equalization SNR |h|^2 / noise variance (linear)
 * \param n_sym number of symbols
 * \param qm bits per symbol
 * \param llr output, n_sym * qm values
 */
OFDMA_MESH_API void nr_qam_llr(const std::complex<float>* y,
                               const float* snr,
                               int n_sym,
                               int qm,
                               float* llr);

} // namespace ofdma_mesh
} // namespace gr

#endif
