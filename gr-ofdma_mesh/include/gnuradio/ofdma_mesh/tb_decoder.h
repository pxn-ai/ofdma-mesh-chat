/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_TB_DECODER_H
#define INCLUDED_OFDMA_MESH_TB_DECODER_H

#include <gnuradio/block.h>
#include <gnuradio/ofdma_mesh/api.h>

namespace gr {
namespace ofdma_mesh {

/*!
 * \brief Decodes the data transport blocks found by mesh_phy (5G NR LDPC).
 * \ingroup ofdma_mesh
 *
 * Runs in its own scheduler thread so LDPC decoding never delays the sample path.
 *
 * Message ports
 *  - job (in): pair (meta, f32vector LLRs) from mesh_phy's rx_job port.
 *  - pdu (out): pair (meta, u8vector payload) for every TB whose CRC passed.
 *    meta keeps the job's keys and adds "iterations".
 *  - fail (out): meta of every TB that did not decode (for link statistics).
 */
class OFDMA_MESH_API tb_decoder : virtual public gr::block
{
public:
    typedef std::shared_ptr<tb_decoder> sptr;

    //! \param max_iterations LDPC decoder iteration limit
    static sptr make(int max_iterations = 20);

    virtual uint64_t decoded() const = 0;
    virtual uint64_t failed() const = 0;
};

} // namespace ofdma_mesh
} // namespace gr

#endif /* INCLUDED_OFDMA_MESH_TB_DECODER_H */
