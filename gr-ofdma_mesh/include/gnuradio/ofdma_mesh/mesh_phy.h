/* -*- c++ -*- */
/*
 * GNU Radio block around phy_core: one OFDMA mesh station's PHY.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_MESH_PHY_H
#define INCLUDED_OFDMA_MESH_MESH_PHY_H

#include <gnuradio/ofdma_mesh/api.h>
#include <gnuradio/ofdma_mesh/phy_core.h>
#include <gnuradio/sync_block.h>

namespace gr {
namespace ofdma_mesh {

/*!
 * \brief OFDMA mesh station PHY: received samples in, transmit samples out, one for one.
 * \ingroup ofdma_mesh
 *
 * Connect the radio's RX output to the input and the output to the radio's TX
 * input. The transmit stream is clocked by the receive stream, so the block
 * never needs a throttle: the radio (or Fake Air) sets the pace.
 *
 * Message ports
 *  - tx_tb (in): pair (meta dict, u8vector payload). meta: "mcs" (0..27),
 *    "dest" (bit mask of destination stations), "id" (optional, echoed in ticks).
 *    The payload must be exactly nr_tbs_mcs(996, mcs) / 8 bytes.
 *  - control (in): dict with "enable" (bool), "half_duplex" (bool) or
 *    "status" (any value: publish a status message now).
 *  - rx_job (out): pair (meta, f32vector LLRs) for tb_decoder.
 *  - rx_ctrl (out): dict for every control word decoded from another station.
 *  - tick (out): dict for every frame this station transmits.
 *  - tb_reject (out): the tx_tb message back, with meta "reason", when it cannot be queued.
 *  - status (out): dict, every status_interval seconds of received samples.
 *  - stats (out): dict of receive statistics, every stats_interval seconds: frames,
 *    psd_dbfs (f32vector, 128 bins), links (list of dicts: src, frames, data_frames,
 *    mcs, qm, sinr_db, evm_pct, evm_db, tau, cfo_res_hz, sc_snr_db, chan_db
 *    (f32vectors) and points (c32vector)). Local only: nothing of it goes on air.
 *  - log (out): string events (sync, coordinator changes, loop delay).
 */
class OFDMA_MESH_API mesh_phy : virtual public gr::sync_block
{
public:
    typedef std::shared_ptr<mesh_phy> sptr;

    /*!
     * \param station_id 0..4, also the sub-band this station owns
     * \param half_duplex ask for half duplex (one sender per frame); the coordinator
     *        switches the whole network while any station asks
     * \param allow_coordinator whether this station may become coordinator
     * \param listen_time seconds of listening before becoming coordinator (plus 0.5 s per id)
     * \param echo_delay known loop delay in samples, -1 to measure it
     * \param max_echo_delay loop delay search range in samples: 5 TX IIO buffers plus
     *        2 RX buffers cover the real delay (loop_delay_range() in Python)
     * \param status_interval seconds between status messages (0 = never)
     * \param fc carrier frequency in Hz (turns frequency offset into clock offset)
     * \param stats_interval seconds between receive statistics on the stats port
     *        (constellation, EVM, per-subcarrier SNR, spectrum; 0 = never)
     */
    static sptr make(int station_id,
                     bool half_duplex = false,
                     bool allow_coordinator = true,
                     double listen_time = 1.0,
                     int echo_delay = -1,
                     int max_echo_delay = 229376,
                     double status_interval = 0.5,
                     double fc = 2.45e9,
                     double stats_interval = 0.25);

    virtual phy_status status() const = 0;
    //! Receive statistics since the last call (or since the last stats message).
    virtual phy_rx_stats take_rx_stats() = 0;
    virtual void set_enabled(bool on) = 0;
    virtual void set_half_duplex(bool hd) = 0;
};

} // namespace ofdma_mesh
} // namespace gr

#endif /* INCLUDED_OFDMA_MESH_MESH_PHY_H */
