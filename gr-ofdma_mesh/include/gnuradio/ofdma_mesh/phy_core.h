/* -*- c++ -*- */
/*
 * Station PHY of the OFDMA mesh, independent of the GNU Radio scheduler.
 *
 * The core consumes received samples and produces transmit samples one for one,
 * so the transmit stream is clocked by the receive stream exactly like a real
 * AD9361 whose RX and TX share a sample clock.
 *
 * Roles: a station first listens for a coordinator's sync symbol. If none is
 * heard it becomes coordinator (station ids are staggered so the lowest id
 * wins), otherwise it locks to the coordinator's timing and frequency.
 * Every station measures its own loop delay D (TX sample index to the same
 * sample's echo in its own RX stream) by correlating its transmit history with
 * its receive history, then transmits D samples ahead of the coordinator's frame
 * boundary so all sub-bands arrive aligned inside the cyclic prefix.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_PHY_CORE_H
#define INCLUDED_OFDMA_MESH_PHY_CORE_H

#include <gnuradio/ofdma_mesh/api.h>
#include <complex>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace gr {
namespace ofdma_mesh {

struct OFDMA_MESH_API phy_config {
    int station_id = 0;          //!< 0..4, also the owned sub-band
    double fc = 2.45e9;          //!< carrier, used to turn CFO into clock offset
    double fs = 1.92e6;
    bool allow_coordinator = true;
    bool half_duplex = false;    //!< ask for half duplex (the whole network switches)
    int echo_delay = -1;         //!< known loop delay in samples, -1 = measure
    int max_echo_delay = 196608; //!< echo search range in samples
    int fft_backoff = 4;         //!< FFT window starts this many samples into the CP
    double listen_time = 1.0;    //!< seconds of listening before becoming coordinator
    double listen_stagger = 0.5; //!< extra seconds per station id
    int sync_lost_frames = 30;   //!< missed sync symbols before re-acquiring
    double ctrl_min_sinr_db = -6.0;
    int max_tx_queue = 4;        //!< transport blocks held for transmission
    double cal_tx_db = -30.0;    //!< sub-band power while the loop delay is unknown
    bool image_cancel = true;    //!< remove the IQ-imbalance image of our own echo
};

//! A transport block handed down by the MAC.
struct OFDMA_MESH_API tx_tb {
    uint64_t id = 0;
    int mcs = 0;
    int dest_mask = 0;
    std::vector<uint8_t> payload; //!< exactly nr_tbs_mcs(N_DATA_RE, mcs) / 8 bytes
};

//! One received and validated control word.
struct OFDMA_MESH_API rx_ctrl_info {
    int src = 0;
    int frame_no = 0;
    int mcs = 31;
    int dest_mask = 0;
    int mode = 0;
    int coord = 0;
    int active_mask = 0;
    double sinr_db = 0;
    double tau = 0;        //!< timing offset of that sub-band in samples
    double cfo_res_hz = 0; //!< residual frequency offset of that sub-band
    int64_t rx_time = 0;   //!< sample index of the frame start
};

//! Soft bits of a data transport block, for the decoder.
struct OFDMA_MESH_API rx_tb_job {
    int src = 0;
    int frame_no = 0;
    int mcs = 0;
    int dest_mask = 0;
    int tbs = 0;
    uint32_t c_init = 0;
    double sinr_db = 0;
    int64_t rx_time = 0;
    std::vector<float> llr;
};

//! Emitted every time a transmit frame is built.
struct OFDMA_MESH_API tx_tick {
    int frame_no = 0;
    bool data_sent = false;
    uint64_t tb_id = 0;
    bool next_allowed = true; //!< whether the next frame may carry data
    int allowed_mask = 0xFF;  //!< bit k: whether frame frame_no + 1 + k may carry data (k < 8)
    int queue_len = 0;
    int64_t tx_time = 0;
};

struct OFDMA_MESH_API phy_status {
    std::string state; //!< "off", "acquire", "coordinator", "synced"
    int station_id = 0;
    int coord_id = -1;
    int frame_no = -1;
    double cfo_hz = 0;
    int echo_delay = -1;
    double echo_error = 0;
    bool tx_on = false;
    bool half_duplex = false;
    int active_mask = 0;
    std::vector<double> sinr_db;  //!< per station, last measurement (-99 if none)
    std::vector<int> frames_since; //!< frames since heard (-1 never)
    uint64_t frames_rx = 0;
    uint64_t frames_tx = 0;
    uint64_t ctrl_ok = 0;
    uint64_t ctrl_fail = 0;
    uint64_t jobs = 0;
    uint64_t tb_sent = 0;
    uint64_t sync_losses = 0;
    uint64_t sync_searches = 0;   //!< correlation searches started by the S&C detector
    uint64_t sync_slips = 0;      //!< sync timing corrected by a whole half symbol
    double image_db = -99;        //!< own-echo image level relative to the echo (dB)
    uint64_t samples = 0;
};

class OFDMA_MESH_API phy_core
{
public:
    explicit phy_core(const phy_config& cfg);
    ~phy_core();
    phy_core(const phy_core&) = delete;
    phy_core& operator=(const phy_core&) = delete;

    //! Consume n received samples and produce n transmit samples.
    void work(const std::complex<float>* rx, std::complex<float>* tx, int n);

    //! Queue a transport block; returns false when the queue is full or the TB is invalid.
    bool push_tx_tb(const tx_tb& tb);

    std::vector<rx_ctrl_info> take_ctrl();
    std::vector<rx_tb_job> take_jobs();
    std::vector<tx_tick> take_ticks();
    std::vector<std::string> take_log();
    phy_status status() const;

    //! Radio power: when off the station is deaf and silent and forgets its sync.
    void set_enabled(bool on);
    void set_half_duplex(bool hd);

private:
    struct impl;
    std::unique_ptr<impl> d;
};

} // namespace ofdma_mesh
} // namespace gr

#endif
