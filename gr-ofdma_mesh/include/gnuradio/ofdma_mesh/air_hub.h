/* -*- c++ -*- */
/*
 * Fake Air hub: runs air_core in real time and serves the stations over ZeroMQ.
 *
 * Every station flowgraph is the same one used with real radios, with its
 * e200_radio block switched to "fake": instead of the AD9361 it pushes its
 * transmit samples to tcp://hub:base_port+2*id and pulls its receive samples
 * from tcp://hub:base_port+2*id+1. Samples are raw complex float32, like the
 * gr-zeromq PUSH/PULL blocks send them.
 *
 * Stations may start and stop at any time. A station counts as present from its
 * first transmit samples; from then on the air waits for it (sample exact, like
 * a radio whose host keeps up), until it has sent nothing for stall_timeout
 * seconds. Absent stations transmit silence and their receive samples are
 * dropped.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_AIR_HUB_H
#define INCLUDED_OFDMA_MESH_AIR_HUB_H

#include <gnuradio/ofdma_mesh/air_core.h>
#include <gnuradio/ofdma_mesh/api.h>
#include <memory>
#include <string>
#include <vector>

namespace gr {
namespace ofdma_mesh {

struct OFDMA_MESH_API air_hub_config {
    air_config air;                  //!< the channel (n_stations, stations, impairments)
    std::string bind_host = "*";     //!< interface to bind, "*" = all
    int base_port = 55500;           //!< station i: TX at base+2i, RX at base+2i+1
    bool realtime = true;            //!< pace the air at fs (false: as fast as stations go)
    int chunk = 960;                 //!< air step in samples (0.5 ms)
    double stall_timeout = 1.0;      //!< seconds of silence before a station counts as gone
    int join_slack = 7680;           //!< samples of slack given to a joining station
};

struct OFDMA_MESH_API air_hub_status {
    bool running = false;
    double air_seconds = 0;
    double wall_seconds = 0;
    double speed = 0;                //!< air seconds per wall second over the last report
    std::vector<int> present;        //!< 1 when the station is connected and in step
    std::vector<int> powered;
    std::vector<double> tx_seconds;  //!< transmit samples received per station (seconds)
    std::vector<double> rx_seconds;  //!< receive samples delivered per station (seconds)
    uint64_t waits = 0;              //!< steps that had to wait for a slow station
};

class OFDMA_MESH_API air_hub
{
public:
    explicit air_hub(const air_hub_config& cfg);
    ~air_hub();
    air_hub(const air_hub&) = delete;
    air_hub& operator=(const air_hub&) = delete;

    void start(); //!< bind the sockets and start the air thread
    void stop();
    bool running() const;

    //! Antenna on or off: an unpowered station neither transmits nor receives.
    void set_power(int station, bool on);
    //! Total path loss between two stations (both directions).
    void set_link_loss_db(int i, int j, double db);
    double link_gain_db(int i, int j) const;

    air_hub_status status() const;
    std::string describe() const;
    std::vector<std::string> take_log();

private:
    struct impl;
    std::unique_ptr<impl> d;
};

} // namespace ofdma_mesh
} // namespace gr

#endif
