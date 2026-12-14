/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include <gnuradio/io_signature.h>
#include <gnuradio/ofdma_mesh/fake_air.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <random>
#include <thread>

namespace gr {
namespace ofdma_mesh {

air_config make_air_config(int n_stations,
                           double radius_m,
                           double ppm_max,
                           double tx_power_dbm,
                           double self_isolation_db,
                           int multipath_taps,
                           double extra_loss_db,
                           bool impairments,
                           int seed,
                           const std::vector<double>& xs,
                           const std::vector<double>& ys)
{
    air_config ac;
    ac.n_stations = n_stations;
    ac.seed = (uint64_t)seed;
    ac.self_isolation_db = self_isolation_db;
    ac.multipath_taps = std::max(1, multipath_taps);
    std::mt19937_64 rng((uint64_t)seed * 7919u + 17u);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    const bool custom = (int)xs.size() >= n_stations && (int)ys.size() >= n_stations;
    for (int i = 0; i < n_stations; i++) {
        air_station_config sc;
        sc.ppm = impairments ? ppm_max * u(rng) : 0.0;
        sc.tx_power_dbm = tx_power_dbm;
        if (custom) {
            sc.x = xs[i];
            sc.y = ys[i];
        } else {
            sc.x = radius_m * std::cos(2 * M_PI * i / n_stations);
            sc.y = radius_m * std::sin(2 * M_PI * i / n_stations);
        }
        ac.stations.push_back(sc);
    }
    if (!impairments) {
        ac.phase_noise_deg = 0;
        ac.iq_gain_db = 0;
        ac.iq_phase_deg = 0;
        ac.pa_sat = 100.0;
        ac.dac_bits = 16;
        ac.adc_bits = 16;
    }
    if (extra_loss_db != 0.0) {
        air_core tmp(ac);
        ac.link_loss_db.assign((size_t)n_stations * n_stations, std::nan(""));
        for (int i = 0; i < n_stations; i++)
            for (int j = 0; j < n_stations; j++)
                ac.link_loss_db[(size_t)i * n_stations + j] =
                    -tmp.link_gain_db(i, j) + (i == j ? 0.0 : extra_loss_db);
    }
    return ac;
}

class fake_air_impl : public fake_air
{
private:
    air_hub_config d_cfg;
    std::unique_ptr<air_hub> d_hub;
    const double d_status_interval;
    std::thread d_thr;
    std::atomic<bool> d_run{ false };
    std::atomic<bool> d_status_now{ false };

    static pmt::pmt_t ivec(const std::vector<int>& v)
    {
        pmt::pmt_t p = pmt::make_vector(v.size(), pmt::PMT_NIL);
        for (size_t i = 0; i < v.size(); i++)
            pmt::vector_set(p, i, pmt::from_long(v[i]));
        return p;
    }
    static pmt::pmt_t dvec(const std::vector<double>& v)
    {
        pmt::pmt_t p = pmt::make_vector(v.size(), pmt::PMT_NIL);
        for (size_t i = 0; i < v.size(); i++)
            pmt::vector_set(p, i, pmt::from_double(v[i]));
        return p;
    }

    void publish_status()
    {
        const auto s = d_hub->status();
        pmt::pmt_t d = pmt::make_dict();
        d = pmt::dict_add(d, pmt::mp("running"), pmt::from_bool(s.running));
        d = pmt::dict_add(d, pmt::mp("air_seconds"), pmt::from_double(s.air_seconds));
        d = pmt::dict_add(d, pmt::mp("speed"), pmt::from_double(s.speed));
        d = pmt::dict_add(d, pmt::mp("present"), ivec(s.present));
        d = pmt::dict_add(d, pmt::mp("powered"), ivec(s.powered));
        d = pmt::dict_add(d, pmt::mp("tx_seconds"), dvec(s.tx_seconds));
        d = pmt::dict_add(d, pmt::mp("rx_seconds"), dvec(s.rx_seconds));
        d = pmt::dict_add(d, pmt::mp("waits"), pmt::from_uint64(s.waits));
        message_port_pub(pmt::mp("status"), d);
    }

    void reporter()
    {
        auto next = std::chrono::steady_clock::now();
        while (d_run) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
            auto lines = d_hub->take_log();
            if (!lines.empty()) {
                // print through the GNU Radio logger only when no block takes the log port
                const bool log_taken = !pmt::is_null(message_subscribers(pmt::mp("log")));
                for (auto& line : lines) {
                    if (!log_taken)
                        d_logger->info("{}", line);
                    message_port_pub(pmt::mp("log"), pmt::mp(line));
                }
            }
            const auto now = std::chrono::steady_clock::now();
            if (d_status_now.exchange(false) ||
                (d_status_interval > 0 && now >= next)) {
                publish_status();
                next = now + std::chrono::duration_cast<std::chrono::steady_clock::duration>(
                                 std::chrono::duration<double>(std::max(0.1, d_status_interval)));
            }
        }
    }

    void handle_control(const pmt::pmt_t& msg)
    {
        if (!pmt::is_dict(msg))
            return;
        const pmt::pmt_t power = pmt::dict_ref(msg, pmt::mp("power"), pmt::PMT_NIL);
        const pmt::pmt_t station = pmt::dict_ref(msg, pmt::mp("station"), pmt::PMT_NIL);
        if (pmt::is_bool(power) && pmt::is_integer(station))
            set_power((int)pmt::to_long(station), pmt::to_bool(power));
        const pmt::pmt_t from = pmt::dict_ref(msg, pmt::mp("from"), pmt::PMT_NIL);
        const pmt::pmt_t to = pmt::dict_ref(msg, pmt::mp("to"), pmt::PMT_NIL);
        const pmt::pmt_t loss = pmt::dict_ref(msg, pmt::mp("loss_db"), pmt::PMT_NIL);
        if (pmt::is_integer(from) && pmt::is_integer(to) && pmt::is_number(loss))
            set_link_loss_db((int)pmt::to_long(from), (int)pmt::to_long(to), pmt::to_double(loss));
        if (pmt::dict_has_key(msg, pmt::mp("status")))
            d_status_now = true;
    }

public:
    fake_air_impl(int n_stations,
                  int base_port,
                  const std::string& bind_host,
                  bool realtime,
                  double radius_m,
                  double ppm_max,
                  double tx_power_dbm,
                  double self_isolation_db,
                  int multipath_taps,
                  double extra_loss_db,
                  bool impairments,
                  int seed,
                  const std::vector<double>& xs,
                  const std::vector<double>& ys,
                  double status_interval)
        : gr::block("fake_air", gr::io_signature::make(0, 0, 0), gr::io_signature::make(0, 0, 0)),
          d_status_interval(status_interval)
    {
        d_cfg.air = make_air_config(n_stations,
                                    radius_m,
                                    ppm_max,
                                    tx_power_dbm,
                                    self_isolation_db,
                                    multipath_taps,
                                    extra_loss_db,
                                    impairments,
                                    seed,
                                    xs,
                                    ys);
        d_cfg.base_port = base_port;
        d_cfg.bind_host = bind_host.empty() ? "*" : bind_host;
        d_cfg.realtime = realtime;
        d_hub.reset(new air_hub(d_cfg));
        message_port_register_in(pmt::mp("control"));
        set_msg_handler(pmt::mp("control"), [this](const pmt::pmt_t& m) { handle_control(m); });
        message_port_register_out(pmt::mp("status"));
        message_port_register_out(pmt::mp("log"));
    }

    ~fake_air_impl() override { stop(); }

    bool start() override
    {
        d_logger->info("\n{}", d_hub->describe());
        d_hub->start();
        d_run = true;
        d_thr = std::thread([this] { reporter(); });
        return block::start();
    }

    bool stop() override
    {
        if (d_run) {
            d_run = false;
            if (d_thr.joinable())
                d_thr.join();
        }
        d_hub->stop();
        return block::stop();
    }

    void set_power(int station, bool on) override { d_hub->set_power(station, on); }
    void set_link_loss_db(int i, int j, double db) override { d_hub->set_link_loss_db(i, j, db); }
    double link_gain_db(int i, int j) const override { return d_hub->link_gain_db(i, j); }
    air_hub_status hub_status() const override { return d_hub->status(); }
    std::string describe() const override { return d_hub->describe(); }
};

fake_air::sptr fake_air::make(int n_stations,
                              int base_port,
                              const std::string& bind_host,
                              bool realtime,
                              double radius_m,
                              double ppm_max,
                              double tx_power_dbm,
                              double self_isolation_db,
                              int multipath_taps,
                              double extra_loss_db,
                              bool impairments,
                              int seed,
                              const std::vector<double>& xs,
                              const std::vector<double>& ys,
                              double status_interval)
{
    return gnuradio::make_block_sptr<fake_air_impl>(n_stations,
                                                    base_port,
                                                    bind_host,
                                                    realtime,
                                                    radius_m,
                                                    ppm_max,
                                                    tx_power_dbm,
                                                    self_isolation_db,
                                                    multipath_taps,
                                                    extra_loss_db,
                                                    impairments,
                                                    seed,
                                                    xs,
                                                    ys,
                                                    status_interval);
}

} // namespace ofdma_mesh
} // namespace gr
