/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "mesh_phy_impl.h"
#include <gnuradio/io_signature.h>
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/mcs.h>

namespace gr {
namespace ofdma_mesh {

namespace {

phy_config make_cfg(int station_id,
                    bool half_duplex,
                    bool allow_coordinator,
                    double listen_time,
                    int echo_delay,
                    int max_echo_delay,
                    double fc)
{
    phy_config c;
    c.station_id = station_id;
    c.half_duplex = half_duplex;
    c.allow_coordinator = allow_coordinator;
    c.listen_time = listen_time;
    c.echo_delay = echo_delay;
    c.max_echo_delay = max_echo_delay;
    c.fc = fc;
    return c;
}

const pmt::pmt_t K_MCS = pmt::mp("mcs");
const pmt::pmt_t K_DEST = pmt::mp("dest");
const pmt::pmt_t K_ID = pmt::mp("id");

inline pmt::pmt_t num(long v) { return pmt::from_long(v); }
inline pmt::pmt_t dbl(double v) { return pmt::from_double(v); }
inline pmt::pmt_t u64(uint64_t v) { return pmt::from_uint64(v); }

} // namespace

pmt::pmt_t status_to_pmt(const phy_status& s)
{
    pmt::pmt_t d = pmt::make_dict();
    d = pmt::dict_add(d, pmt::mp("state"), pmt::mp(s.state));
    d = pmt::dict_add(d, pmt::mp("station"), num(s.station_id));
    d = pmt::dict_add(d, pmt::mp("coord"), num(s.coord_id));
    d = pmt::dict_add(d, pmt::mp("frame_no"), num(s.frame_no));
    d = pmt::dict_add(d, pmt::mp("cfo_hz"), dbl(s.cfo_hz));
    d = pmt::dict_add(d, pmt::mp("echo_delay"), num(s.echo_delay));
    d = pmt::dict_add(d, pmt::mp("echo_error"), dbl(s.echo_error));
    d = pmt::dict_add(d, pmt::mp("tx_on"), pmt::from_bool(s.tx_on));
    d = pmt::dict_add(d, pmt::mp("half_duplex"), pmt::from_bool(s.half_duplex));
    d = pmt::dict_add(d, pmt::mp("active"), num(s.active_mask));
    pmt::pmt_t sinr = pmt::make_vector(s.sinr_db.size(), pmt::PMT_NIL);
    for (size_t i = 0; i < s.sinr_db.size(); i++)
        pmt::vector_set(sinr, i, dbl(s.sinr_db[i]));
    d = pmt::dict_add(d, pmt::mp("sinr_db"), sinr);
    pmt::pmt_t since = pmt::make_vector(s.frames_since.size(), pmt::PMT_NIL);
    for (size_t i = 0; i < s.frames_since.size(); i++)
        pmt::vector_set(since, i, num(s.frames_since[i]));
    d = pmt::dict_add(d, pmt::mp("frames_since"), since);
    d = pmt::dict_add(d, pmt::mp("frames_rx"), u64(s.frames_rx));
    d = pmt::dict_add(d, pmt::mp("frames_tx"), u64(s.frames_tx));
    d = pmt::dict_add(d, pmt::mp("ctrl_ok"), u64(s.ctrl_ok));
    d = pmt::dict_add(d, pmt::mp("ctrl_fail"), u64(s.ctrl_fail));
    d = pmt::dict_add(d, pmt::mp("jobs"), u64(s.jobs));
    d = pmt::dict_add(d, pmt::mp("tb_sent"), u64(s.tb_sent));
    d = pmt::dict_add(d, pmt::mp("sync_losses"), u64(s.sync_losses));
    d = pmt::dict_add(d, pmt::mp("sync_searches"), u64(s.sync_searches));
    d = pmt::dict_add(d, pmt::mp("sync_slips"), u64(s.sync_slips));
    d = pmt::dict_add(d, pmt::mp("radio_slips"), u64(s.radio_slips));
    d = pmt::dict_add(d, pmt::mp("echo_remeasures"), u64(s.echo_remeasures));
    d = pmt::dict_add(d, pmt::mp("image_db"), dbl(s.image_db));
    d = pmt::dict_add(d, pmt::mp("samples"), u64(s.samples));
    return d;
}

pmt::pmt_t rx_stats_to_pmt(const phy_rx_stats& s)
{
    pmt::pmt_t d = pmt::make_dict();
    d = pmt::dict_add(d, pmt::mp("frames"), num(s.frames));
    d = pmt::dict_add(d, pmt::mp("psd_dbfs"), pmt::init_f32vector(s.psd_dbfs.size(), s.psd_dbfs.data()));
    pmt::pmt_t links = pmt::make_vector(s.links.size(), pmt::PMT_NIL);
    for (size_t n = 0; n < s.links.size(); n++) {
        const rx_link_stats& l = s.links[n];
        pmt::pmt_t e = pmt::make_dict();
        e = pmt::dict_add(e, pmt::mp("src"), num(l.src));
        e = pmt::dict_add(e, pmt::mp("frames"), num(l.frames));
        e = pmt::dict_add(e, pmt::mp("data_frames"), num(l.data_frames));
        e = pmt::dict_add(e, pmt::mp("mcs"), num(l.mcs));
        e = pmt::dict_add(e, pmt::mp("qm"), num(l.qm));
        e = pmt::dict_add(e, pmt::mp("sinr_db"), dbl(l.sinr_db));
        e = pmt::dict_add(e, pmt::mp("evm_pct"), dbl(l.evm_pct));
        e = pmt::dict_add(e, pmt::mp("evm_db"), dbl(l.evm_db));
        e = pmt::dict_add(e, pmt::mp("tau"), dbl(l.tau));
        e = pmt::dict_add(e, pmt::mp("cfo_res_hz"), dbl(l.cfo_res_hz));
        e = pmt::dict_add(e, pmt::mp("sc_snr_db"), pmt::init_f32vector(l.sc_snr_db.size(), l.sc_snr_db.data()));
        e = pmt::dict_add(e, pmt::mp("chan_db"), pmt::init_f32vector(l.chan_db.size(), l.chan_db.data()));
        e = pmt::dict_add(e, pmt::mp("points"), pmt::init_c32vector(l.points.size(), l.points.data()));
        pmt::vector_set(links, n, e);
    }
    d = pmt::dict_add(d, pmt::mp("links"), links);
    return d;
}

mesh_phy::sptr mesh_phy::make(int station_id,
                              bool half_duplex,
                              bool allow_coordinator,
                              double listen_time,
                              int echo_delay,
                              int max_echo_delay,
                              double status_interval,
                              double fc,
                              double stats_interval)
{
    return gnuradio::make_block_sptr<mesh_phy_impl>(station_id,
                                                    half_duplex,
                                                    allow_coordinator,
                                                    listen_time,
                                                    echo_delay,
                                                    max_echo_delay,
                                                    status_interval,
                                                    fc,
                                                    stats_interval);
}

mesh_phy_impl::mesh_phy_impl(int station_id,
                             bool half_duplex,
                             bool allow_coordinator,
                             double listen_time,
                             int echo_delay,
                             int max_echo_delay,
                             double status_interval,
                             double fc,
                             double stats_interval)
    : gr::sync_block("mesh_phy",
                     gr::io_signature::make(1, 1, sizeof(gr_complex)),
                     gr::io_signature::make(1, 1, sizeof(gr_complex))),
      d_core(make_cfg(station_id,
                      half_duplex,
                      allow_coordinator,
                      listen_time,
                      echo_delay,
                      max_echo_delay,
                      fc)),
      d_station(station_id),
      d_status_every(status_interval > 0 ? (uint64_t)(status_interval * frame::FS) : 0),
      d_stats_every(stats_interval > 0 ? (uint64_t)(stats_interval * frame::FS) : 0)
{
    message_port_register_in(pmt::mp("tx_tb"));
    message_port_register_in(pmt::mp("control"));
    set_msg_handler(pmt::mp("tx_tb"), [this](const pmt::pmt_t& m) { handle_tb(m); });
    set_msg_handler(pmt::mp("control"), [this](const pmt::pmt_t& m) { handle_control(m); });
    for (const char* p : { "rx_job", "rx_ctrl", "tick", "tb_reject", "status", "stats", "log" })
        message_port_register_out(pmt::mp(p));
    d_next_status = d_status_every;
    d_next_stats = d_stats_every;
}

mesh_phy_impl::~mesh_phy_impl() {}

phy_status mesh_phy_impl::status() const
{
    std::lock_guard<std::mutex> lk(d_mutex);
    return d_core.status();
}

void mesh_phy_impl::set_enabled(bool on)
{
    std::lock_guard<std::mutex> lk(d_mutex);
    d_core.set_enabled(on);
}

void mesh_phy_impl::set_half_duplex(bool hd)
{
    std::lock_guard<std::mutex> lk(d_mutex);
    d_core.set_half_duplex(hd);
}

void mesh_phy_impl::reject(const pmt::pmt_t& msg, const char* reason)
{
    pmt::pmt_t meta = pmt::is_pair(msg) && pmt::is_dict(pmt::car(msg)) ? pmt::car(msg)
                                                                       : pmt::make_dict();
    meta = pmt::dict_add(meta, pmt::mp("reason"), pmt::mp(reason));
    const pmt::pmt_t data = pmt::is_pair(msg) ? pmt::cdr(msg) : pmt::PMT_NIL;
    message_port_pub(pmt::mp("tb_reject"), pmt::cons(meta, data));
}

void mesh_phy_impl::handle_tb(const pmt::pmt_t& msg)
{
    if (!pmt::is_pair(msg) || !pmt::is_dict(pmt::car(msg)) || !pmt::is_u8vector(pmt::cdr(msg))) {
        reject(msg, "expected a PDU (meta dict, u8vector)");
        return;
    }
    const pmt::pmt_t meta = pmt::car(msg);
    tx_tb tb;
    tb.mcs = (int)pmt::to_long(pmt::dict_ref(meta, K_MCS, num(-1)));
    tb.dest_mask = (int)pmt::to_long(pmt::dict_ref(meta, K_DEST, num(0)));
    const pmt::pmt_t id = pmt::dict_ref(meta, K_ID, pmt::PMT_NIL);
    if (pmt::is_integer(id))
        tb.id = (uint64_t)pmt::to_long(id);
    else if (pmt::is_uint64(id))
        tb.id = pmt::to_uint64(id);
    size_t len = 0;
    const uint8_t* p = pmt::u8vector_elements(pmt::cdr(msg), len);
    tb.payload.assign(p, p + len);
    if (tb.mcs < 0 || tb.mcs >= nr_mcs_count()) {
        reject(msg, "invalid mcs");
        return;
    }
    if ((int)len * 8 != nr_tbs_mcs(frame::N_DATA_RE, tb.mcs)) {
        reject(msg, "payload size does not match the mcs");
        return;
    }
    bool ok;
    {
        std::lock_guard<std::mutex> lk(d_mutex);
        ok = d_core.push_tx_tb(tb);
    }
    if (!ok)
        reject(msg, "queue full or no destination");
}

void mesh_phy_impl::handle_control(const pmt::pmt_t& msg)
{
    if (!pmt::is_dict(msg))
        return;
    const pmt::pmt_t en = pmt::dict_ref(msg, pmt::mp("enable"), pmt::PMT_NIL);
    if (pmt::is_bool(en))
        set_enabled(pmt::to_bool(en));
    const pmt::pmt_t hd = pmt::dict_ref(msg, pmt::mp("half_duplex"), pmt::PMT_NIL);
    if (pmt::is_bool(hd))
        set_half_duplex(pmt::to_bool(hd));
    if (pmt::dict_has_key(msg, pmt::mp("status")))
        d_status_now = true;
    // {"slip": "tx" | "rx"}: the radio lost samples (from slip_watch)
    const pmt::pmt_t slip = pmt::dict_ref(msg, pmt::mp("slip"), pmt::PMT_NIL);
    if (pmt::is_symbol(slip)) {
        std::lock_guard<std::mutex> lk(d_mutex);
        d_core.report_slip(pmt::symbol_to_string(slip));
    }
}

phy_rx_stats mesh_phy_impl::take_rx_stats()
{
    std::lock_guard<std::mutex> lk(d_mutex);
    return d_core.take_rx_stats();
}

void mesh_phy_impl::publish_stats(const phy_rx_stats& s)
{
    message_port_pub(pmt::mp("stats"), rx_stats_to_pmt(s));
}

void mesh_phy_impl::publish_status(const phy_status& s)
{
    message_port_pub(pmt::mp("status"), status_to_pmt(s));
}

int mesh_phy_impl::work(int noutput_items,
                        gr_vector_const_void_star& input_items,
                        gr_vector_void_star& output_items)
{
    const gr_complex* in = (const gr_complex*)input_items[0];
    gr_complex* out = (gr_complex*)output_items[0];

    std::vector<rx_ctrl_info> ctrl;
    std::vector<rx_tb_job> jobs;
    std::vector<tx_tick> ticks;
    std::vector<std::string> logs;
    bool want_status = false;
    phy_status st;
    bool want_stats = false;
    phy_rx_stats rs;
    {
        std::lock_guard<std::mutex> lk(d_mutex);
        d_core.work(in, out, noutput_items);
        ctrl = d_core.take_ctrl();
        jobs = d_core.take_jobs();
        ticks = d_core.take_ticks();
        logs = d_core.take_log();
        d_samples += (uint64_t)noutput_items;
        if (d_status_now || (d_status_every && d_samples >= d_next_status)) {
            want_status = true;
            d_status_now = false;
            while (d_status_every && d_next_status <= d_samples)
                d_next_status += d_status_every;
            st = d_core.status();
        }
        if (d_stats_every && d_samples >= d_next_stats) {
            while (d_next_stats <= d_samples)
                d_next_stats += d_stats_every;
            rs = d_core.take_rx_stats();
            // with nobody listening they are dropped (and reset all the same)
            want_stats = !pmt::is_null(message_subscribers(pmt::mp("stats")));
        }
    }

    if (!logs.empty()) {
        // print through the GNU Radio logger only when no block takes the log port
        // (otherwise a console block would show every line twice)
        const bool log_taken = !pmt::is_null(message_subscribers(pmt::mp("log")));
        for (const auto& line : logs) {
            if (!log_taken)
                d_logger->info("{}", line);
            message_port_pub(pmt::mp("log"), pmt::mp(line));
        }
    }
    for (const auto& c : ctrl) {
        pmt::pmt_t d = pmt::make_dict();
        d = pmt::dict_add(d, pmt::mp("src"), num(c.src));
        d = pmt::dict_add(d, pmt::mp("frame_no"), num(c.frame_no));
        d = pmt::dict_add(d, K_MCS, num(c.mcs));
        d = pmt::dict_add(d, K_DEST, num(c.dest_mask));
        d = pmt::dict_add(d, pmt::mp("half_duplex"), pmt::from_bool(c.mode != 0));
        d = pmt::dict_add(d, pmt::mp("coord"), num(c.coord));
        d = pmt::dict_add(d, pmt::mp("active"), num(c.active_mask));
        d = pmt::dict_add(d, pmt::mp("sinr_db"), dbl(c.sinr_db));
        d = pmt::dict_add(d, pmt::mp("tau"), dbl(c.tau));
        d = pmt::dict_add(d, pmt::mp("cfo_res_hz"), dbl(c.cfo_res_hz));
        d = pmt::dict_add(d, pmt::mp("rx_time"), pmt::from_long(c.rx_time));
        message_port_pub(pmt::mp("rx_ctrl"), d);
    }
    for (auto& j : jobs) {
        pmt::pmt_t d = pmt::make_dict();
        d = pmt::dict_add(d, pmt::mp("src"), num(j.src));
        d = pmt::dict_add(d, pmt::mp("frame_no"), num(j.frame_no));
        d = pmt::dict_add(d, K_MCS, num(j.mcs));
        d = pmt::dict_add(d, K_DEST, num(j.dest_mask));
        d = pmt::dict_add(d, pmt::mp("tbs"), num(j.tbs));
        d = pmt::dict_add(d, pmt::mp("c_init"), num((long)j.c_init));
        d = pmt::dict_add(d, pmt::mp("sinr_db"), dbl(j.sinr_db));
        d = pmt::dict_add(d, pmt::mp("rx_time"), pmt::from_long(j.rx_time));
        message_port_pub(pmt::mp("rx_job"),
                         pmt::cons(d, pmt::init_f32vector(j.llr.size(), j.llr.data())));
    }
    for (const auto& t : ticks) {
        pmt::pmt_t d = pmt::make_dict();
        d = pmt::dict_add(d, pmt::mp("frame_no"), num(t.frame_no));
        d = pmt::dict_add(d, pmt::mp("data_sent"), pmt::from_bool(t.data_sent));
        d = pmt::dict_add(d, K_ID, u64(t.tb_id));
        d = pmt::dict_add(d, pmt::mp("next_allowed"), pmt::from_bool(t.next_allowed));
        d = pmt::dict_add(d, pmt::mp("allowed_mask"), num(t.allowed_mask));
        d = pmt::dict_add(d, pmt::mp("queue_len"), num(t.queue_len));
        d = pmt::dict_add(d, pmt::mp("tx_time"), pmt::from_long(t.tx_time));
        message_port_pub(pmt::mp("tick"), d);
    }
    if (want_status)
        publish_status(st);
    if (want_stats && rs.frames > 0)
        publish_stats(rs);
    return noutput_items;
}

} /* namespace ofdma_mesh */
} /* namespace gr */
