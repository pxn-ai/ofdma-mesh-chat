/* -*- c++ -*- */
/*
 * 5G NR LDPC code (3GPP TS 38.212 section 5.3.2): lifted base graph,
 * structured encoder and layered normalized min-sum decoder.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_LDPC_H
#define INCLUDED_OFDMA_MESH_LDPC_H

#include <gnuradio/ofdma_mesh/api.h>
#include <cstdint>
#include <memory>
#include <vector>

namespace gr {
namespace ofdma_mesh {

/*!
 * \brief Lifting-size set index (iLS, 0..7) of a 5G NR lifting size, or -1.
 */
OFDMA_MESH_API int nr_lifting_set(int zc);

/*!
 * \brief Smallest valid lifting size Zc with kb * Zc >= kprime, or -1.
 */
OFDMA_MESH_API int nr_min_lifting(int kb, int kprime);

/*!
 * \brief One lifted 5G NR LDPC code.
 *
 * Codeword layout ("full" codeword): n_cols() * Zc bits, columns in base-graph order.
 * The first 2*Zc systematic bits are punctured by the rate matcher, not by this class.
 * Bits are uint8 0/1. LLRs are float, positive means bit 0.
 */
class OFDMA_MESH_API nr_ldpc_code
{
public:
    nr_ldpc_code(int bg, int zc);

    int bg() const { return d_bg; }
    int zc() const { return d_zc; }
    int n_sys_cols() const { return d_bg == 1 ? 22 : 10; }
    int n_rows() const { return d_bg == 1 ? 46 : 42; }
    int n_cols() const { return d_bg == 1 ? 68 : 52; }
    //! Information bits per code block (fillers included): 22*Zc or 10*Zc
    int K() const { return n_sys_cols() * d_zc; }
    //! Full codeword length n_cols * Zc
    int n_full() const { return n_cols() * d_zc; }
    //! Codeword length after the 2*Zc puncture: 66*Zc or 50*Zc
    int N() const { return n_full() - 2 * d_zc; }

    //! Encode K() info bits into n_full() codeword bits.
    void encode(const uint8_t* info, uint8_t* cw_full) const;

    /*!
     * \brief Decode a full codeword from LLRs.
     * \param llr_full n_full() channel LLRs (0 for punctured or untransmitted bits)
     * \param info_out K() hard-decided information bits
     * \param max_iter maximum layered iterations
     * \param active_cols number of leading base columns that carry any channel
     *        information; extension rows whose parity column lies beyond it are
     *        skipped (they cannot help). -1 means all.
     * \return iterations used when all active checks are satisfied, -1 otherwise
     */
    int decode(const float* llr_full,
               uint8_t* info_out,
               int max_iter,
               int active_cols = -1,
               float alpha = 0.75f) const;

    //! True when all parity checks hold for a full codeword.
    bool check(const uint8_t* cw_full) const;

private:
    struct edge {
        int col;
        int shift;
    };
    int d_bg;
    int d_zc;
    std::vector<std::vector<edge>> d_rows;
    std::vector<int> d_row_edge_offset; // offset of each row's first edge in R memory
    int d_total_edges;
    int d_core_col;    // first core parity column
    int d_core_shift;  // shift of the core column in its single-occurrence row
};

/*!
 * \brief Shared, cached code instance for (bg, zc).
 */
OFDMA_MESH_API std::shared_ptr<const nr_ldpc_code> nr_ldpc_get(int bg, int zc);

} // namespace ofdma_mesh
} // namespace gr

#endif
