/* -*- c++ -*- */
/*
 * Fake Air: the radio channel between N fake ANTSDR E200s.
 *
 * Each station has its own reference oscillator error (ppm) that sets both its
 * sample clock and its LO, like the AD9361. Transmit samples go through IQ
 * imbalance, a 12-bit DAC, a Rapp power amplifier, the station's sample clock
 * (fractional resampling into air time), its TX LO (frequency error and phase
 * noise) and its transmit power. Every receiver sees the sum over all
 * transmitters (its own included, through the self-isolation) with path loss
 * from the station positions, Rician multipath and thermal noise, then its own
 * RX LO, its own sample clock, IQ imbalance, an AGC and a 12-bit ADC.
 *
 * The block is sample conserving: it returns, per station, exactly the samples
 * the station's clock produces for the air time computed so far. It is primed
 * with `priming` zeros so a station's TX can depend on its RX without deadlock.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_AIR_CORE_H
#define INCLUDED_OFDMA_MESH_AIR_CORE_H

#include <gnuradio/ofdma_mesh/api.h>
#include <complex>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace gr {
namespace ofdma_mesh {

struct OFDMA_MESH_API air_station_config {
    double ppm = 0.0;            //!< oscillator error (sample clock and LO)
    double tx_power_dbm = 0.0;   //!< power of an RMS 1.0 baseband signal at the antenna
    double noise_figure_db = 6.0;
    double x = 0.0;              //!< position in metres
    double y = 0.0;
    bool enabled = true;
};

struct OFDMA_MESH_API air_config {
    int n_stations = 2;
    double fs = 1.92e6;
    double fc = 2.45e9;
    std::vector<air_station_config> stations; //!< missing entries use defaults
    double self_isolation_db = 30.0;  //!< TX to RX coupling on the same radio
    double antenna_gain_dbi = 2.0;
    double path_loss_exp = 2.0;
    std::vector<double> link_loss_db; //!< optional n*n override in dB (NaN = geometry)
    double phase_noise_deg = 0.5;     //!< RMS phase noise of each LO
    double phase_noise_bw = 100e3;    //!< phase noise corner (PLL bandwidth)
    double iq_gain_db = 0.1;
    double iq_phase_deg = 0.5;
    double pa_sat = 1.0;              //!< Rapp saturation amplitude (full scale = 1)
    double pa_smooth = 3.0;           //!< Rapp smoothness
    int dac_bits = 12;
    int adc_bits = 12;
    bool agc = true;
    double agc_target_dbfs = -12.0;
    double agc_time = 0.05;           //!< AGC time constant in seconds
    double rx_gain_db = 60.0;         //!< gain when the AGC is off
    int multipath_taps = 1;           //!< 1 = flat
    double rician_k_db = 10.0;
    double tap_decay_db = 6.0;        //!< power drop per extra tap
    int priming = 9600;
    uint64_t seed = 1;
    int threads = 0;                  //!< worker threads (0 = automatic, 1 = run in the caller)
};

class OFDMA_MESH_API air_core
{
public:
    explicit air_core(const air_config& cfg);
    ~air_core();
    air_core(const air_core&) = delete;
    air_core& operator=(const air_core&) = delete;

    int n_stations() const;
    //! Append transmit samples of station i.
    void push_tx(int i, const std::complex<float>* x, int n);
    //! Run the channel as far as the transmit inputs allow.
    void process();
    //! Received samples ready for station j.
    int rx_available(int j) const;
    //! Take up to max received samples of station j.
    int pull_rx(int j, std::complex<float>* out, int max);
    //! Switch a station's radio on or off (off = silent and deaf).
    void set_enabled(int i, bool on);
    void set_link_loss_db(int i, int j, double db);
    double link_gain_db(int i, int j) const;
    double noise_dbm(int j) const;
    //! Human readable link budget.
    std::string describe() const;
    //! Air samples computed so far.
    int64_t air_time() const;

private:
    struct impl;
    std::unique_ptr<impl> d;
};

} // namespace ofdma_mesh
} // namespace gr

#endif
