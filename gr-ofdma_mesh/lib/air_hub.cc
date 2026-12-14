/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include <gnuradio/ofdma_mesh/air_hub.h>
#include <zmq.h>
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdarg>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <functional>
#include <mutex>
#include <stdexcept>
#include <thread>

namespace gr {
namespace ofdma_mesh {

using cf = std::complex<float>;
using clk = std::chrono::steady_clock;

struct air_hub::impl {
    air_hub_config cfg;
    int n;
    std::unique_ptr<air_core> air;

    std::thread thr;
    std::atomic<bool> run{ false };
    void* ctx = nullptr;
    std::vector<void*> tx_sock, rx_sock;
    std::vector<void*> mon_sock; // disconnect events of the TX sockets

    struct station {
        std::vector<cf> fifo; // transmit samples waiting for the air
        size_t fifo_pos = 0;
        std::vector<uint8_t> partial; // bytes of an incomplete sample
        std::vector<cf> pending;      // receive samples not yet accepted by ZeroMQ
        bool present = false;
        int hold = 0;                 // steps of silence before its samples are used
        bool blocking = false;        // the air is waiting for this station
        clk::time_point block_start;  // since when
        clk::time_point last_tx;
        bool powered = true;
        uint64_t tx_samples = 0;
        uint64_t rx_samples = 0;
        size_t avail() const { return fifo.size() - fifo_pos; }
    };
    std::vector<station> st;

    mutable std::mutex mtx; // guards cmds, log, status fields below
    std::vector<std::function<void()>> cmds;
    std::vector<std::string> logq;
    air_hub_status stat;
    std::vector<std::vector<double>> gain_db; // copy for link_gain_db() while running

    explicit impl(const air_hub_config& c) : cfg(c), n(c.air.n_stations)
    {
        if (n < 1 || n > 5)
            throw std::invalid_argument("air_hub: 1 to 5 stations");
        if (cfg.chunk < 64)
            cfg.chunk = 64;
        air.reset(new air_core(cfg.air));
        st.resize(n);
        gain_db.assign(n, std::vector<double>(n, 0.0));
        for (int i = 0; i < n; i++)
            for (int j = 0; j < n; j++)
                gain_db[i][j] = air->link_gain_db(i, j);
        stat.present.assign(n, 0);
        stat.powered.assign(n, 1);
        stat.tx_seconds.assign(n, 0.0);
        stat.rx_seconds.assign(n, 0.0);
    }

    ~impl() { stop(); }

    void log(const char* fmt, ...) __attribute__((format(printf, 2, 3)))
    {
        char b[512];
        va_list ap;
        va_start(ap, fmt);
        std::vsnprintf(b, sizeof b, fmt, ap);
        va_end(ap);
        char line[600];
        std::snprintf(line, sizeof line, "[air t=%.3fs] %s", air->air_time() / cfg.air.fs, b);
        std::lock_guard<std::mutex> lk(mtx);
        logq.emplace_back(line);
        if (logq.size() > 1000)
            logq.erase(logq.begin(), logq.begin() + 500);
    }

    void open_sockets()
    {
        ctx = zmq_ctx_new();
        tx_sock.assign(n, nullptr);
        rx_sock.assign(n, nullptr);
        for (int i = 0; i < n; i++) {
            const int linger = 0;
            const int rcvhwm = 10000;
            const int sndhwm = 400; // about 0.2 s of 960-sample messages
            tx_sock[i] = zmq_socket(ctx, ZMQ_PULL);
            rx_sock[i] = zmq_socket(ctx, ZMQ_PUSH);
            zmq_setsockopt(tx_sock[i], ZMQ_LINGER, &linger, sizeof linger);
            zmq_setsockopt(rx_sock[i], ZMQ_LINGER, &linger, sizeof linger);
            zmq_setsockopt(tx_sock[i], ZMQ_RCVHWM, &rcvhwm, sizeof rcvhwm);
            zmq_setsockopt(rx_sock[i], ZMQ_SNDHWM, &sndhwm, sizeof sndhwm);
            const std::string a_tx =
                "tcp://" + cfg.bind_host + ":" + std::to_string(cfg.base_port + 2 * i);
            const std::string a_rx =
                "tcp://" + cfg.bind_host + ":" + std::to_string(cfg.base_port + 2 * i + 1);
            if (zmq_bind(tx_sock[i], a_tx.c_str()) != 0 || zmq_bind(rx_sock[i], a_rx.c_str()) != 0) {
                const std::string err = std::string("air_hub: cannot bind ") + a_tx + " / " + a_rx +
                                        ": " + zmq_strerror(zmq_errno());
                close_sockets();
                throw std::runtime_error(err);
            }
        }
        // A station that exits closes its connection: drop it at once instead of
        // stopping the air until the stall timeout.
        mon_sock.assign(n, nullptr);
        for (int i = 0; i < n; i++) {
            char addr[96];
            std::snprintf(addr, sizeof addr, "inproc://air-hub-%p-%d", (void*)this, i);
            if (zmq_socket_monitor(tx_sock[i], addr, ZMQ_EVENT_DISCONNECTED) == 0) {
                mon_sock[i] = zmq_socket(ctx, ZMQ_PAIR);
                const int linger = 0;
                zmq_setsockopt(mon_sock[i], ZMQ_LINGER, &linger, sizeof linger);
                if (zmq_connect(mon_sock[i], addr) != 0) {
                    zmq_close(mon_sock[i]);
                    mon_sock[i] = nullptr;
                }
            }
        }
    }

    //! True when station i's transmit connection has closed since the last call.
    bool disconnected(int i)
    {
        if (mon_sock.empty() || !mon_sock[i])
            return false;
        bool gone = false;
        for (;;) {
            zmq_msg_t ev;
            zmq_msg_init(&ev);
            if (zmq_msg_recv(&ev, mon_sock[i], ZMQ_DONTWAIT) < 0) {
                zmq_msg_close(&ev);
                break;
            }
            uint16_t id = 0;
            if (zmq_msg_size(&ev) >= 2)
                std::memcpy(&id, zmq_msg_data(&ev), 2);
            const bool more = zmq_msg_more(&ev);
            zmq_msg_close(&ev);
            if (more) { // second frame: the endpoint address
                zmq_msg_t addr;
                zmq_msg_init(&addr);
                zmq_msg_recv(&addr, mon_sock[i], ZMQ_DONTWAIT);
                zmq_msg_close(&addr);
            }
            if (id == ZMQ_EVENT_DISCONNECTED)
                gone = true;
        }
        return gone;
    }

    void close_sockets()
    {
        for (size_t i = 0; i < mon_sock.size(); i++) {
            if (i < tx_sock.size() && tx_sock[i])
                zmq_socket_monitor(tx_sock[i], nullptr, 0);
            if (mon_sock[i])
                zmq_close(mon_sock[i]);
        }
        mon_sock.clear();
        for (auto* s : tx_sock)
            if (s)
                zmq_close(s);
        for (auto* s : rx_sock)
            if (s)
                zmq_close(s);
        tx_sock.clear();
        rx_sock.clear();
        if (ctx)
            zmq_ctx_term(ctx);
        ctx = nullptr;
    }

    void start()
    {
        if (run)
            return;
        open_sockets();
        run = true;
        thr = std::thread([this] { loop(); });
    }

    void stop()
    {
        if (!run)
            return;
        run = false;
        if (thr.joinable())
            thr.join();
        close_sockets();
        std::lock_guard<std::mutex> lk(mtx);
        stat.running = false;
    }

    // ------------------------------------------------------------------ air thread
    void receive(int i, const clk::time_point& now)
    {
        station& s = st[i];
        for (int guard = 0; guard < 256; guard++) {
            zmq_msg_t msg;
            zmq_msg_init(&msg);
            const int rc = zmq_msg_recv(&msg, tx_sock[i], ZMQ_DONTWAIT);
            if (rc < 0) {
                zmq_msg_close(&msg);
                break;
            }
            const uint8_t* p = (const uint8_t*)zmq_msg_data(&msg);
            size_t len = zmq_msg_size(&msg);
            if (!s.partial.empty()) {
                s.partial.insert(s.partial.end(), p, p + len);
                p = s.partial.data();
                len = s.partial.size();
            }
            const size_t ns = len / sizeof(cf);
            if (s.fifo_pos > 0 && s.fifo_pos >= s.fifo.size() / 2) {
                s.fifo.erase(s.fifo.begin(), s.fifo.begin() + s.fifo_pos);
                s.fifo_pos = 0;
            }
            const size_t old = s.fifo.size();
            s.fifo.resize(old + ns);
            std::memcpy(s.fifo.data() + old, p, ns * sizeof(cf));
            std::vector<uint8_t> rest(p + ns * sizeof(cf), p + len);
            s.partial.swap(rest);
            zmq_msg_close(&msg);
            s.tx_samples += ns;
            if (ns > 0) {
                s.last_tx = now;
                s.blocking = false;
                if (!s.present) {
                    s.present = true;
                    s.hold = (cfg.join_slack + cfg.chunk - 1) / cfg.chunk;
                    log("station %d connected", i);
                }
            }
        }
    }

    void drop_station(int i, const char* why)
    {
        station& s = st[i];
        s.present = false;
        s.blocking = false;
        s.fifo.clear();
        s.fifo_pos = 0;
        s.partial.clear();
        s.pending.clear();
        log("station %d gone (%s)", i, why);
    }

    void flush_rx(int i)
    {
        station& s = st[i];
        if (s.pending.empty())
            return;
        const int rc =
            zmq_send(rx_sock[i], s.pending.data(), s.pending.size() * sizeof(cf), ZMQ_DONTWAIT);
        if (rc >= 0) {
            s.rx_samples += s.pending.size();
            s.pending.clear();
        } else if (!s.present) {
            s.pending.clear(); // nobody listening: the samples are lost, as on a real radio
        }
        // a present station that is busy keeps its samples until it takes them
    }

    void poll_tx(long timeout_ms)
    {
        std::vector<zmq_pollitem_t> items(n);
        for (int i = 0; i < n; i++)
            items[i] = { tx_sock[i], 0, ZMQ_POLLIN, 0 };
        zmq_poll(items.data(), n, timeout_ms);
    }

    void step(std::vector<cf>& zeros, std::vector<cf>& buf)
    {
        const int C = cfg.chunk;
        for (int i = 0; i < n; i++) {
            station& s = st[i];
            if (s.present && s.hold == 0) {
                air->push_tx(i, s.fifo.data() + s.fifo_pos, C);
                s.fifo_pos += C;
            } else {
                air->push_tx(i, zeros.data(), C);
                if (s.present && s.hold > 0)
                    s.hold--;
            }
        }
        air->process();
        for (int i = 0; i < n; i++) {
            const int k = air->rx_available(i);
            if (k <= 0)
                continue;
            buf.resize(k);
            air->pull_rx(i, buf.data(), k);
            station& s = st[i];
            s.pending.insert(s.pending.end(), buf.begin(), buf.end());
            flush_rx(i);
        }
    }

    void loop()
    {
        const double fs = cfg.air.fs;
        const int C = cfg.chunk;
        std::vector<cf> zeros(C, cf(0, 0)), buf;
        auto t0 = clk::now();
        auto last_report = t0;
        double last_report_air = 0;
        int64_t steps = 0;
        uint64_t waits = 0;
        int waiting_for = -1;
        auto wait_since = t0;
        {
            std::lock_guard<std::mutex> lk(mtx);
            stat.running = true;
        }
        log("Fake Air running: %d stations, ports %d..%d, %s", n, cfg.base_port,
            cfg.base_port + 2 * n - 1, cfg.realtime ? "real time" : "as fast as possible");

        while (run) {
            const auto now = clk::now();
            for (int i = 0; i < n; i++) {
                receive(i, now);
                if (disconnected(i) && st[i].present)
                    drop_station(i, "disconnected");
            }
            {
                std::vector<std::function<void()>> todo;
                {
                    std::lock_guard<std::mutex> lk(mtx);
                    todo.swap(cmds);
                }
                for (auto& f : todo)
                    f();
            }
            for (int i = 0; i < n; i++)
                flush_rx(i);

            // every present station must have a chunk ready (it sets the pace); one that
            // keeps the air waiting for stall_timeout without sending anything is dropped
            // (only the waiting counts: while the air waits for one station, the others
            // have nothing to answer and are rightly silent)
            int slow = -1;
            for (int i = 0; i < n; i++) {
                station& s = st[i];
                if (!s.present || s.hold > 0 || s.avail() >= (size_t)C) {
                    s.blocking = false;
                    continue;
                }
                if (!s.blocking) {
                    s.blocking = true;
                    s.block_start = now;
                }
                const double idle = std::chrono::duration<double>(now - s.block_start).count();
                if (idle > cfg.stall_timeout) {
                    char why[64];
                    std::snprintf(why, sizeof why, "no samples for %.1f s", idle);
                    drop_station(i, why);
                    continue;
                }
                slow = i;
            }
            if (slow >= 0) {
                if (waiting_for != slow) {
                    waiting_for = slow;
                    wait_since = now;
                }
                waits++;
                poll_tx(1);
                continue;
            }
            if (waiting_for >= 0) {
                const double w = std::chrono::duration<double>(now - wait_since).count();
                if (w > 0.25)
                    log("waited %.2f s for station %d", w, waiting_for);
                waiting_for = -1;
            }

            if (cfg.realtime) {
                const auto due = t0 + std::chrono::duration_cast<clk::duration>(
                                          std::chrono::duration<double>((steps + 1) * (C / fs)));
                if (now < due) {
                    const long ms =
                        (long)std::chrono::duration_cast<std::chrono::milliseconds>(due - now).count();
                    if (ms >= 1)
                        poll_tx(std::min(ms, 5L));
                    else
                        std::this_thread::sleep_for(due - now);
                    continue;
                }
                // far behind real time (stalled stations, slow machine): do not burst
                if (now - due > std::chrono::milliseconds(200))
                    t0 += (now - due);
            }

            step(zeros, buf);
            steps++;

            if (now - last_report > std::chrono::seconds(1)) {
                const double air_s = air->air_time() / fs;
                const double wall = std::chrono::duration<double>(now - last_report).count();
                std::lock_guard<std::mutex> lk(mtx);
                stat.speed = (air_s - last_report_air) / wall;
                last_report = now;
                last_report_air = air_s;
            }
            {
                std::lock_guard<std::mutex> lk(mtx);
                stat.air_seconds = air->air_time() / fs;
                stat.wall_seconds = std::chrono::duration<double>(now - t0).count();
                stat.waits = waits;
                for (int i = 0; i < n; i++) {
                    stat.present[i] = st[i].present ? 1 : 0;
                    stat.powered[i] = st[i].powered ? 1 : 0;
                    stat.tx_seconds[i] = st[i].tx_samples / fs;
                    stat.rx_seconds[i] = st[i].rx_samples / fs;
                }
            }
        }
    }

    void post(std::function<void()> f)
    {
        if (!run) {
            f();
            return;
        }
        std::lock_guard<std::mutex> lk(mtx);
        cmds.push_back(std::move(f));
    }
};

air_hub::air_hub(const air_hub_config& cfg) : d(new impl(cfg)) {}
air_hub::~air_hub() = default;
void air_hub::start() { d->start(); }
void air_hub::stop() { d->stop(); }
bool air_hub::running() const { return d->run; }

void air_hub::set_power(int station, bool on)
{
    if (station < 0 || station >= d->n)
        throw std::out_of_range("air_hub::set_power: no such station");
    d->post([this, station, on] {
        d->air->set_enabled(station, on);
        d->st[station].powered = on;
        d->log("station %d antenna %s", station, on ? "on" : "off");
    });
}

void air_hub::set_link_loss_db(int i, int j, double db)
{
    if (i < 0 || j < 0 || i >= d->n || j >= d->n)
        throw std::out_of_range("air_hub::set_link_loss_db: no such station");
    {
        std::lock_guard<std::mutex> lk(d->mtx);
        d->gain_db[i][j] = d->gain_db[j][i] = -db;
    }
    d->post([this, i, j, db] {
        d->air->set_link_loss_db(i, j, db);
        d->log("path loss %d <-> %d now %.1f dB", i, j, db);
    });
}

double air_hub::link_gain_db(int i, int j) const
{
    std::lock_guard<std::mutex> lk(d->mtx);
    return d->gain_db.at(i).at(j);
}

air_hub_status air_hub::status() const
{
    std::lock_guard<std::mutex> lk(d->mtx);
    return d->stat;
}

std::string air_hub::describe() const
{
    std::string s = d->air->describe();
    char b[160];
    std::snprintf(b,
                  sizeof b,
                  "  ZeroMQ: station i sends TX to tcp://<hub>:%d+2i, receives RX from "
                  "tcp://<hub>:%d+2i+1\n",
                  d->cfg.base_port,
                  d->cfg.base_port);
    return s + b;
}

std::vector<std::string> air_hub::take_log()
{
    std::lock_guard<std::mutex> lk(d->mtx);
    std::vector<std::string> out;
    out.swap(d->logq);
    return out;
}

} // namespace ofdma_mesh
} // namespace gr
