/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_FAKE_AIR_H
#define INCLUDED_OFDMA_MESH_FAKE_AIR_H

#include <gnuradio/block.h>
#include <gnuradio/ofdma_mesh/air_hub.h>
#include <gnuradio/ofdma_mesh/api.h>

namespace gr {
namespace ofdma_mesh {

/*!
 * \brief Fake Air: the simulated radio channel between up to 5 fake ANTSDR E200s.
 * \ingroup ofdma_mesh
 *
 * Put this block alone in a flowgraph (the "air" process). Station flowgraphs
 * reach it through their e200_radio block in fake mode. See air_hub for the
 * transport and timing rules, and air_core for the channel model.
 *
 * Message ports
 *  - control (in): dict. {"station": i, "power": bool} turns an antenna on or off;
 *    {"from": i, "to": j, "loss_db": x} sets a path loss; {"status": #t} reports now.
 *  - status (out): dict every status_interval seconds.
 *  - log (out): string events (stations joining and leaving, waits).
 */
class OFDMA_MESH_API fake_air : virtual public gr::block
{
public:
    typedef std::shared_ptr<fake_air> sptr;

    /*!
     * \param n_stations 1..5
     * \param base_port station i uses base_port+2i (its TX) and base_port+2i+1 (its RX)
     * \param bind_host interface to listen on ("*" = all, "127.0.0.1" = this computer only)
     * \param realtime run the air at the sample rate (false: as fast as the stations go)
     * \param radius_m stations sit on a circle of this radius (unless xs/ys are given)
     * \param ppm_max each station's oscillator error is drawn from +-ppm_max
     * \param tx_power_dbm antenna power of a full-scale (RMS 1.0) signal
     * \param self_isolation_db coupling from a station's TX to its own RX
     * \param multipath_taps 1 = flat channel
     * \param extra_loss_db added to every link between different stations
     * \param impairments phase noise, IQ imbalance, PA, DAC/ADC and clock errors
     * \param seed random seed (oscillators, multipath, noise)
     * \param xs station x positions in metres (optional)
     * \param ys station y positions in metres (optional)
     * \param status_interval seconds between status messages
     */
    static sptr make(int n_stations = 5,
                     int base_port = 55500,
                     const std::string& bind_host = "*",
                     bool realtime = true,
                     double radius_m = 2.5,
                     double ppm_max = 2.0,
                     double tx_power_dbm = -10.0,
                     double self_isolation_db = 30.0,
                     int multipath_taps = 2,
                     double extra_loss_db = 0.0,
                     bool impairments = true,
                     int seed = 1,
                     const std::vector<double>& xs = std::vector<double>(),
                     const std::vector<double>& ys = std::vector<double>(),
                     double status_interval = 1.0);

    virtual void set_power(int station, bool on) = 0;
    virtual void set_link_loss_db(int i, int j, double db) = 0;
    virtual double link_gain_db(int i, int j) const = 0;
    virtual air_hub_status hub_status() const = 0;
    virtual std::string describe() const = 0;
};

//! The air_config the fake_air block builds from its parameters (also used by tools).
OFDMA_MESH_API air_config make_air_config(int n_stations,
                                          double radius_m,
                                          double ppm_max,
                                          double tx_power_dbm,
                                          double self_isolation_db,
                                          int multipath_taps,
                                          double extra_loss_db,
                                          bool impairments,
                                          int seed,
                                          const std::vector<double>& xs,
                                          const std::vector<double>& ys);

} // namespace ofdma_mesh
} // namespace gr

#endif /* INCLUDED_OFDMA_MESH_FAKE_AIR_H */
