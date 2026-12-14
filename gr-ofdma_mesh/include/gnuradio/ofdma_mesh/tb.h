/* -*- c++ -*- */
/*
 * Transport-block coding chain modelled on 3GPP TS 38.212 / 38.211:
 * TB CRC, code block segmentation, 5G NR LDPC, rate matching (bit selection and
 * bit interleaving), concatenation and Gold-sequence scrambling.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_TB_H
#define INCLUDED_OFDMA_MESH_TB_H

#include <gnuradio/ofdma_mesh/api.h>
#include <cstdint>
#include <vector>

namespace gr {
namespace ofdma_mesh {

//! CRC over a bit vector (uint8 0/1), zero initial state, as in TS 38.212 5.1.
OFDMA_MESH_API uint32_t nr_crc24a(const uint8_t* bits, int n);
OFDMA_MESH_API uint32_t nr_crc24b(const uint8_t* bits, int n);
OFDMA_MESH_API uint32_t nr_crc16(const uint8_t* bits, int n);

//! Pseudo-random Gold sequence c(n) of TS 38.211 5.2.1.
OFDMA_MESH_API void nr_gold_sequence(uint32_t c_init, int len, uint8_t* out);

//! Bytes (MSB first) to bits and back.
OFDMA_MESH_API std::vector<uint8_t> bytes_to_bits(const std::vector<uint8_t>& bytes);
OFDMA_MESH_API std::vector<uint8_t> bits_to_bytes(const std::vector<uint8_t>& bits);

/*!
 * \brief Derived parameters for one transport block.
 */
struct OFDMA_MESH_API tb_params {
    int A = 0;       //!< payload bits
    int L = 0;       //!< TB CRC bits (16 or 24)
    int bg = 2;      //!< LDPC base graph
    int C = 1;       //!< number of code blocks
    int Lcb = 0;     //!< code block CRC bits (24 when C > 1)
    int Kprime = 0;  //!< bits per code block including its CRC
    int Zc = 2;      //!< lifting size
    int K = 0;       //!< code block length with fillers
    int F = 0;       //!< filler bits per code block
    int N = 0;       //!< codeword length after the 2*Zc puncture (= Ncb)
    int G = 0;       //!< total coded bits
    int Qm = 2;      //!< bits per modulation symbol
    int rv = 0;      //!< redundancy version
    std::vector<int> E; //!< rate-matched bits per code block
    bool valid = false;
};

/*!
 * \brief Compute TB parameters.
 * \param A payload bits (must be > 0)
 * \param R target code rate, used for base-graph selection
 * \param G number of coded bits available (multiple of Qm)
 * \param Qm modulation order
 */
OFDMA_MESH_API tb_params nr_tb_params(int A, double R, int G, int Qm, int rv = 0);

/*!
 * \brief Encode A payload bits into G scrambled coded bits.
 */
OFDMA_MESH_API std::vector<uint8_t>
nr_tb_encode(const std::vector<uint8_t>& payload_bits, const tb_params& p, uint32_t c_init);

/*!
 * \brief Decode G LLRs (positive = 0) into A payload bits.
 * \return true when every CRC passes
 */
OFDMA_MESH_API bool nr_tb_decode(const float* llr,
                                 const tb_params& p,
                                 uint32_t c_init,
                                 int max_iter,
                                 std::vector<uint8_t>& payload_bits,
                                 int* iterations = nullptr);

} // namespace ofdma_mesh
} // namespace gr

#endif
