/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_MESH_PHY_IMPL_H
#define INCLUDED_OFDMA_MESH_MESH_PHY_IMPL_H

#include <gnuradio/ofdma_mesh/mesh_phy.h>
#include <mutex>

namespace gr {
namespace ofdma_mesh {

class mesh_phy_impl : public mesh_phy
{
private:
    mutable std::mutex d_mutex;
    phy_core d_core;
    const int d_station;
    const uint64_t d_status_every; // samples, 0 = never
    const uint64_t d_stats_every;  // samples, 0 = never
    uint64_t d_next_stats = 0;
    uint64_t d_samples = 0;
    uint64_t d_next_status = 0;
    bool d_status_now = false;

    void handle_tb(const pmt::pmt_t& msg);
    void handle_control(const pmt::pmt_t& msg);
    void reject(const pmt::pmt_t& msg, const char* reason);
    void publish_status(const phy_status& s);
    void publish_stats(const phy_rx_stats& s);

public:
    mesh_phy_impl(int station_id,
                  bool half_duplex,
                  bool allow_coordinator,
                  double listen_time,
                  int echo_delay,
                  int max_echo_delay,
                  double status_interval,
                  double fc,
                  double stats_interval);
    ~mesh_phy_impl() override;

    phy_status status() const override;
    phy_rx_stats take_rx_stats() override;
    void set_enabled(bool on) override;
    void set_half_duplex(bool hd) override;

    int work(int noutput_items,
             gr_vector_const_void_star& input_items,
             gr_vector_void_star& output_items) override;
};

//! phy_status as a PMT dict (shared with the Python side through the status port).
pmt::pmt_t status_to_pmt(const phy_status& s);
//! phy_rx_stats as a PMT dict (the stats port).
pmt::pmt_t rx_stats_to_pmt(const phy_rx_stats& s);

} // namespace ofdma_mesh
} // namespace gr

#endif /* INCLUDED_OFDMA_MESH_MESH_PHY_IMPL_H */
