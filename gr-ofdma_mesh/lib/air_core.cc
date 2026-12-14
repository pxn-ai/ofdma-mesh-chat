/* -*- c++ -*- */
/*
 * Fake Air channel model. See air_core.h.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "fft.h"
#include <gnuradio/ofdma_mesh/air_core.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <functional>
#include <limits>
#include <mutex>
#include <random>
#include <sstream>
#include <stdexcept>
#include <thread>

namespace gr {
namespace ofdma_mesh {

using cf = std::complex<float>;
using detail::cmul;
using detail::cmulc;

namespace {

constexpr int NT = 16;  // resampler taps
constexpr int HALF = NT / 2;
constexpr int NPH = 512; // resampler phases

double bessel_i0(double x)
{
    double sum = 1.0, term = 1.0;
    for (int k = 1; k < 50; k++) {
        term *= (x / (2.0 * k)) * (x / (2.0 * k));
        sum += term;
        if (term < 1e-12 * sum)
            break;
    }
    return sum;
}

struct resampler_table {
    float h[NPH + 1][NT];
    alignas(16) float hd[NPH + 1][2 * NT]; // each coefficient twice: (h0 h0 h1 h1 ...)
    resampler_table()
    {
        const double beta = 6.0;
        const double i0b = bessel_i0(beta);
        for (int ph = 0; ph <= NPH; ph++) {
            const double phi = (double)ph / NPH;
            double sum = 0;
            double tmp[NT];
            for (int t = 0; t < NT; t++) {
                const double u = t - (HALF - 1) - phi;
                const double sinc = std::fabs(u) < 1e-12 ? 1.0 : std::sin(M_PI * u) / (M_PI * u);
                const double r = u / HALF;
                const double w = std::fabs(r) >= 1.0 ? 0.0 : bessel_i0(beta * std::sqrt(1.0 - r * r)) / i0b;
                tmp[t] = sinc * w;
                sum += tmp[t];
            }
            for (int t = 0; t < NT; t++) {
                h[ph][t] = (float)(tmp[t] / sum);
                hd[ph][2 * t] = hd[ph][2 * t + 1] = h[ph][t];
            }
        }
    }
};

//! sum over t of hd[t] * x[t] for NT complex samples, with four independent partial sums
//! so the compiler can keep them in one SIMD register.
inline cf fir(const float* hd, const cf* x)
{
    const float* xf = reinterpret_cast<const float*>(x);
    float a0 = 0, a1 = 0, a2 = 0, a3 = 0;
    for (int k = 0; k < 2 * NT; k += 4) {
        a0 += hd[k] * xf[k];
        a1 += hd[k + 1] * xf[k + 1];
        a2 += hd[k + 2] * xf[k + 2];
        a3 += hd[k + 3] * xf[k + 3];
    }
    return cf(a0 + a2, a1 + a3);
}

//! Shared table of standard normal numbers. Each channel reads it sequentially from a
//! random position that changes for every block, which is far cheaper than drawing
//! fresh numbers and statistically indistinguishable for the modem.
constexpr uint32_t GAUSS_BITS = 20;
constexpr uint32_t GAUSS_MASK = (1u << GAUSS_BITS) - 1;
const float* gauss_table()
{
    static const std::vector<float> t = [] {
        std::vector<float> v(1u << GAUSS_BITS);
        std::mt19937_64 g(0x5EED5EEDULL);
        std::normal_distribution<float> nd(0.0f, 1.0f);
        for (auto& x : v)
            x = nd(g);
        return v;
    }();
    return t.data();
}

struct gauss_stream {
    const float* t = gauss_table();
    uint32_t pos = 0;
    uint64_t s;
    explicit gauss_stream(uint64_t seed = 1)
        : s(seed * 0x9E3779B97F4A7C15ULL + 0x2545F4914F6CDD1DULL)
    {
        jump();
    }
    //! continue from a new random position
    void jump()
    {
        s ^= s >> 12;
        s ^= s << 25;
        s ^= s >> 27;
        pos = (uint32_t)((s * 2685821657736338717ULL) >> 40);
    }
    float operator()() { return t[pos++ & GAUSS_MASK]; }
};

//! Rapp PA gain 1 / (1 + r^(2p))^(1/(2p)) as a function of r^2, tabulated.
struct rapp_table {
    static constexpr int N = 4096;
    static constexpr float R2_MAX = 4.0f;
    double p;
    std::vector<float> g;
    explicit rapp_table(double smooth) : p(smooth), g(N + 2)
    {
        for (int k = 0; k < N + 2; k++)
            g[k] = (float)exact((double)k * R2_MAX / N);
    }
    double exact(double r2) const { return 1.0 / std::pow(1.0 + std::pow(r2, p), 1.0 / (2.0 * p)); }
    float operator()(float r2) const
    {
        if (r2 >= R2_MAX)
            return (float)exact(r2);
        const float x = r2 * (N / R2_MAX);
        const int k = (int)x;
        const float f = x - (float)k;
        return g[k] + f * (g[k + 1] - g[k]);
    }
};

const resampler_table& rtab()
{
    static const resampler_table t;
    return t;
}

//! y[t] += h * x[t], written on floats so the compiler can vectorize it.
inline void caxpy(cf* __restrict y, const cf* __restrict x, cf h, int64_t count)
{
    float* yf = reinterpret_cast<float*>(y);
    const float* xf = reinterpret_cast<const float*>(x);
    const float hr = h.real(), hi = h.imag();
    for (int64_t t = 0; t < count; t++) {
        const float xr = xf[2 * t], xi = xf[2 * t + 1];
        yf[2 * t] += hr * xr - hi * xi;
        yf[2 * t + 1] += hr * xi + hi * xr;
    }
}

//! Fork-join pool: run(k, f) calls f(0..k-1) on the workers and the caller.
class work_pool
{
public:
    explicit work_pool(int threads)
    {
        for (int t = 1; t < threads; t++)
            d_th.emplace_back([this] { worker(); });
    }
    ~work_pool()
    {
        {
            std::lock_guard<std::mutex> lk(d_mu);
            d_quit = true;
        }
        d_go.notify_all();
        for (auto& t : d_th)
            t.join();
    }
    int threads() const { return 1 + (int)d_th.size(); }
    void run(int count, const std::function<void(int)>& f)
    {
        if (d_th.empty() || count <= 1) {
            for (int k = 0; k < count; k++)
                f(k);
            return;
        }
        {
            std::lock_guard<std::mutex> lk(d_mu);
            d_job = &f;
            d_count = count;
            d_next.store(0);
            d_active = (int)d_th.size();
            d_gen++;
        }
        d_go.notify_all();
        take(f, count);
        std::unique_lock<std::mutex> lk(d_mu);
        d_done.wait(lk, [this] { return d_active == 0; });
        d_job = nullptr;
    }

private:
    void take(const std::function<void(int)>& f, int count)
    {
        for (int k = d_next.fetch_add(1); k < count; k = d_next.fetch_add(1))
            f(k);
    }
    void worker()
    {
        uint64_t seen = 0;
        for (;;) {
            const std::function<void(int)>* job;
            int count;
            {
                std::unique_lock<std::mutex> lk(d_mu);
                d_go.wait(lk, [&] { return d_quit || d_gen != seen; });
                if (d_quit)
                    return;
                seen = d_gen;
                job = d_job;
                count = d_count;
            }
            take(*job, count);
            {
                std::lock_guard<std::mutex> lk(d_mu);
                if (--d_active == 0)
                    d_done.notify_one();
            }
        }
    }
    std::vector<std::thread> d_th;
    std::mutex d_mu;
    std::condition_variable d_go, d_done;
    const std::function<void(int)>* d_job = nullptr;
    int d_count = 0;
    std::atomic<int> d_next{ 0 };
    int d_active = 0;
    uint64_t d_gen = 0;
    bool d_quit = false;
};

//! Round to the converter grid (levels steps per unit), clipping at full scale.
//! Branch free: the clamp compiles to min/max, and adding then subtracting 1.5 * 2^23
//! rounds to the nearest integer (|x| < 2^22; needs IEEE arithmetic, no -ffast-math).
inline float quantize(float v, float levels, float inv_levels)
{
    constexpr float MAGIC = 12582912.0f;
    v = std::min(1.0f, std::max(-1.0f, v));
    return ((v * levels + MAGIC) - MAGIC) * inv_levels;
}

// Growable FIFO with absolute indexing.
struct fifo {
    std::vector<cf> v;
    int64_t base = 0; // absolute index of v[0]
    int64_t end() const { return base + (int64_t)v.size(); }
    cf at(int64_t i) const { return v[(size_t)(i - base)]; }
    const cf* ptr(int64_t i) const { return v.data() + (i - base); }
    void push(cf x) { v.push_back(x); }
    void drop_before(int64_t i)
    {
        const int64_t n = i - base;
        if (n > 32768) {
            v.erase(v.begin(), v.begin() + n);
            base = i;
        }
    }
};

} // namespace

struct air_core::impl {
    struct station {
        air_station_config c;
        double e = 0;
        fifo tx;
        int64_t p_int = HALF;
        double p_frac = 0;
        cf tx_rot{ 1, 0 }, tx_step{ 1, 0 };
        cf rx_rot{ 1, 0 }, rx_step{ 1, 0 };
        double pn_tx = 0, pn_rx = 0;
        cf tx_mu{ 1, 0 }, tx_nu{ 0, 0 }, rx_mu{ 1, 0 }, rx_nu{ 0, 0 };
        double tx_amp = 1;
        double noise_var = 0;
        fifo air;               // air-domain received signal after the RX LO
        int64_t q_int = HALF;
        double q_frac = 0;
        double q_step = 1;
        std::vector<cf> rxq;
        size_t rxq_pos = 0;
        double agc_p = 0;
        float agc_gain = 1;
        int agc_count = 0;
        float noise_sd = 0; // per real dimension
        bool enabled = true;
        int64_t rot_count = 0;
        gauss_stream gtx, grx;  // own noise streams: results do not depend on threading
        std::vector<cf> ab;     // air-domain transmit block, taps-1 older samples in front
        std::vector<cf> yb;     // air-domain receive block
    };

    air_config cfg;
    int n;
    std::vector<station> st;
    std::vector<std::vector<std::vector<cf>>> h; // h[i][j][tap], includes path gain
    std::vector<std::vector<double>> gain_db;
    rapp_table pa;
    std::unique_ptr<work_pool> pool;
    double pn_a = 0, pn_b = 0;
    int taps;
    std::vector<cf> hall; // hall[j*n*taps + i*taps + l] = h[i][j][l]
    float dac_levels, adc_levels, dac_inv, adc_inv;
    double agc_target_p, agc_alpha_up, agc_alpha_down, manual_gain;
    int64_t m = 0; // next air sample

    explicit impl(const air_config& c)
        : cfg(c), n(c.n_stations), pa(c.pa_smooth)
    {
        if (n < 1 || n > 8)
            throw std::invalid_argument("air_core: 1..8 stations");
        taps = std::max(1, cfg.multipath_taps);
        st.resize(n);
        std::mt19937_64 rng(cfg.seed);
        std::normal_distribution<double> nd(0.0, 1.0);
        std::uniform_real_distribution<double> ud(0.0, 2.0 * M_PI);

        const double ktb = -174.0 + 10.0 * std::log10(cfg.fs);
        const double iq_g = std::pow(10.0, cfg.iq_gain_db / 20.0);
        const double iq_p = cfg.iq_phase_deg * M_PI / 180.0;
        // y = mu x + nu conj(x), amplitude imbalance g and phase imbalance p
        const cf mu((float)(0.5 * (1.0 + iq_g * std::cos(iq_p))), (float)(-0.5 * iq_g * std::sin(iq_p)));
        const cf nu((float)(0.5 * (1.0 - iq_g * std::cos(iq_p))), (float)(-0.5 * iq_g * std::sin(iq_p)));
        for (int i = 0; i < n; i++) {
            station& s = st[i];
            if (i < (int)cfg.stations.size())
                s.c = cfg.stations[i];
            s.e = s.c.ppm * 1e-6;
            s.enabled = s.c.enabled;
            const double f_lo = cfg.fc * s.e;
            const double w = 2.0 * M_PI * f_lo / cfg.fs;
            s.tx_step = cf((float)std::cos(w), (float)std::sin(w));
            s.rx_step = s.tx_step;
            s.tx_rot = cf(1, 0);
            const double ph0 = ud(rng);
            s.rx_rot = cf((float)std::cos(ph0), (float)std::sin(ph0));
            s.tx_mu = mu;
            s.tx_nu = nu;
            s.rx_mu = mu;
            s.rx_nu = nu;
            s.tx_amp = std::pow(10.0, s.c.tx_power_dbm / 20.0);
            s.noise_var = std::pow(10.0, (ktb + s.c.noise_figure_db) / 10.0);
            s.noise_sd = (float)std::sqrt(s.noise_var * 0.5);
            s.gtx = gauss_stream(cfg.seed * 1000003ULL + 2 * i + 1);
            s.grx = gauss_stream(cfg.seed * 1000003ULL + 2 * i + 2);
            s.q_step = 1.0 / (1.0 + s.e);
            s.agc_p = s.noise_var * 10.0;
            // priming: the first samples a station receives are thermal noise only
            for (int k = 0; k < cfg.priming; k++)
                s.rxq.push_back(cf(0, 0));
        }
        // phase noise as an Ornstein-Uhlenbeck process
        const double sigma = cfg.phase_noise_deg * M_PI / 180.0;
        pn_a = std::exp(-2.0 * M_PI * cfg.phase_noise_bw / cfg.fs);
        pn_b = sigma * std::sqrt(1.0 - pn_a * pn_a);

        dac_levels = (float)((1 << (cfg.dac_bits - 1)) - 1);
        adc_levels = (float)((1 << (cfg.adc_bits - 1)) - 1);
        dac_inv = 1.0f / dac_levels;
        adc_inv = 1.0f / adc_levels;
        agc_target_p = std::pow(10.0, cfg.agc_target_dbfs / 10.0);
        agc_alpha_up = 1.0 / std::max(1.0, cfg.agc_time * cfg.fs);
        agc_alpha_down = 1.0 / std::max(1.0, 0.0005 * cfg.fs);
        manual_gain = std::pow(10.0, cfg.rx_gain_db / 20.0);

        // links
        const double lambda = 299792458.0 / cfg.fc;
        const double pl1 = 20.0 * std::log10(4.0 * M_PI / lambda);
        const double K = std::pow(10.0, cfg.rician_k_db / 10.0);
        gain_db.assign(n, std::vector<double>(n, 0.0));
        h.assign(n, std::vector<std::vector<cf>>(n, std::vector<cf>(taps, cf(0, 0))));
        for (int i = 0; i < n; i++) {
            for (int j = i; j < n; j++) {
                double loss;
                if (i == j) {
                    loss = cfg.self_isolation_db;
                } else {
                    const double dx = st[i].c.x - st[j].c.x, dy = st[i].c.y - st[j].c.y;
                    const double dist = std::max(1.0, std::sqrt(dx * dx + dy * dy));
                    loss = pl1 + 10.0 * cfg.path_loss_exp * std::log10(dist) - 2.0 * cfg.antenna_gain_dbi;
                }
                const size_t idx = (size_t)i * n + j;
                if (idx < cfg.link_loss_db.size() && !std::isnan(cfg.link_loss_db[idx]))
                    loss = cfg.link_loss_db[idx];
                gain_db[i][j] = gain_db[j][i] = -loss;
                // tap powers
                std::vector<double> pw(taps);
                double tot = 0;
                for (int l = 0; l < taps; l++) {
                    pw[l] = std::pow(10.0, -cfg.tap_decay_db * l / 10.0);
                    tot += pw[l];
                }
                std::vector<cf> tv(taps);
                const double amp = std::pow(10.0, -loss / 20.0);
                for (int l = 0; l < taps; l++) {
                    std::complex<double> v = 0.0;
                    if (i == j) {
                        // self coupling: one strong path with a random phase
                        if (l == 0)
                            v = std::polar(1.0, ud(rng));
                    } else {
                        const double p = pw[l] / tot;
                        const std::complex<double> diffuse =
                            std::complex<double>(nd(rng), nd(rng)) / std::sqrt(2.0);
                        if (l == 0)
                            v = std::sqrt(p) * (std::sqrt(K / (K + 1)) * std::polar(1.0, ud(rng)) +
                                                std::sqrt(1.0 / (K + 1)) * diffuse);
                        else
                            v = std::sqrt(p) * diffuse;
                    }
                    tv[l] = cf((float)(v.real() * amp), (float)(v.imag() * amp));
                }
                h[i][j] = tv;
                h[j][i] = tv;
            }
        }
        rebuild_hall();
        for (auto& s : st)
            s.ab.assign(taps - 1, cf(0, 0));
        int threads = cfg.threads;
        if (threads <= 0) {
            const int hw = (int)std::thread::hardware_concurrency();
            threads = std::max(1, std::min({ n, 4, hw / 2 }));
        }
        pool.reset(new work_pool(threads));
    }

    void rebuild_hall()
    {
        hall.assign((size_t)n * n * taps, cf(0, 0));
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
                for (int l = 0; l < taps; l++)
                    hall[((size_t)j * n + i) * taps + l] = h[i][j][l];
    }

    void push_tx(int i, const cf* x, int count)
    {
        station& s = st[i];
        const float inv_sat2 = (float)(1.0 / (cfg.pa_sat * cfg.pa_sat));
        const cf mu = s.tx_mu, nu = s.tx_nu;
        const size_t old = s.tx.v.size();
        s.tx.v.resize(old + count);
        cf* out = s.tx.v.data() + old;
        for (int k = 0; k < count; k++) {
            cf v(quantize(x[k].real(), dac_levels, dac_inv),
                 quantize(x[k].imag(), dac_levels, dac_inv));
            v = cmul(mu, v) + cmul(nu, std::conj(v));
            const float r2 = (v.real() * v.real() + v.imag() * v.imag()) * inv_sat2;
            if (r2 > 0.0f)
                v *= pa(r2);
            out[k] = v;
        }
    }

    // the resampler reads p_int-(HALF-1) .. p_int+HALF+1 (one more when the phase rounds up)
    bool tx_ready(const station& s) const { return s.p_int + HALF + 1 < s.tx.end(); }

    static constexpr int64_t MAX_BLOCK = 1 << 15;

    //! Air samples station s can supply with the transmit samples it has pushed.
    int64_t steps_available(const station& s) const
    {
        int64_t pi = s.p_int, k = 0;
        double pf = s.p_frac;
        const int64_t end = s.tx.end();
        while (k < MAX_BLOCK && pi + HALF + 1 < end) {
            pf += 1.0 + s.e;
            const int64_t whole = (int64_t)pf;
            pi += whole;
            pf -= (double)whole;
            k++;
        }
        return k;
    }

    //! S air samples of station i's transmitter: its clock, LO, phase noise and power.
    void tx_block(int i, int64_t S)
    {
        station& s = st[i];
        const auto& R = rtab();
        const int L = taps;
        s.ab.resize((size_t)(L - 1 + S));
        cf* out = s.ab.data() + (L - 1);
        const cf* x0 = s.tx.v.data();
        const int64_t base = s.tx.base;
        int64_t p_int = s.p_int;
        double p_frac = s.p_frac, pn_state = s.pn_tx;
        const double step = 1.0 + s.e;
        cf rot = s.tx_rot;
        const cf rot_step = s.tx_step;
        const float amp = s.enabled ? (float)s.tx_amp : 0.0f;
        int64_t rc = s.rot_count;
        for (int64_t t = 0; t < S; t++) {
            int ph = (int)(p_frac * NPH + 0.5);
            int64_t pi = p_int;
            if (ph >= NPH) {
                ph = 0;
                pi++;
            }
            const cf acc = fir(R.hd[ph], x0 + (pi - (HALF - 1) - base));
            pn_state = pn_a * pn_state + pn_b * s.gtx();
            const float pn = (float)pn_state;
            const cf pnr(1.0f - 0.5f * pn * pn, pn);
            out[t] = cmul(cmul(acc, rot), pnr) * amp;
            rot = cmul(rot, rot_step);
            if ((++rc & 4095) == 0)
                rot /= std::abs(rot);
            p_frac += step;
            const int64_t whole = (int64_t)p_frac;
            p_int += whole;
            p_frac -= (double)whole;
        }
        s.p_int = p_int;
        s.p_frac = p_frac;
        s.pn_tx = pn_state;
        s.tx_rot = rot;
        s.rot_count = rc;
        s.tx.drop_before(s.p_int - HALF - 2);
    }

    //! S air samples at receiver j: all transmitters through their links, thermal noise,
    //! then the receiver's LO (frequency error and phase noise).
    void rx_block(int j, int64_t S)
    {
        station& r = st[j];
        const int L = taps;
        r.yb.resize((size_t)S);
        cf* y = r.yb.data();
        for (int64_t t = 0; t < S; t++)
            y[t] = cf(r.noise_sd * r.grx(), r.noise_sd * r.grx());
        for (int i = 0; i < n; i++) {
            const cf* a = st[i].ab.data() + (L - 1);
            for (int l = 0; l < L; l++) {
                const cf hv = hall[((size_t)j * n + i) * L + l];
                if (hv.real() != 0.0f || hv.imag() != 0.0f)
                    caxpy(y, a - l, hv, S);
            }
        }
        const size_t old = r.air.v.size();
        r.air.v.resize(old + (size_t)S);
        cf* out = r.air.v.data() + old;
        double pn_state = r.pn_rx;
        cf rot = r.rx_rot;
        const cf rot_step = r.rx_step;
        int64_t rc = r.rot_count;
        for (int64_t t = 0; t < S; t++) {
            pn_state = pn_a * pn_state + pn_b * r.grx();
            const float pn = (float)pn_state;
            const cf pnr(1.0f - 0.5f * pn * pn, -pn);
            out[t] = cmul(cmulc(y[t], rot), pnr);
            rot = cmul(rot, rot_step);
            if ((++rc & 4095) == 0)
                rot /= std::abs(rot);
        }
        r.pn_rx = pn_state;
        r.rx_rot = rot;
        r.rot_count = rc;
    }

    void resample_rx(station& r)
    {
        const auto& R = rtab();
        const int64_t end = r.air.end();
        if (r.q_int + HALF + 1 >= end)
            return;
        // at most this many outputs (the clock runs at most a few ppm fast)
        const int64_t bound = (int64_t)((double)(end - r.q_int) / r.q_step) + 4;
        const size_t old = r.rxq.size();
        r.rxq.resize(old + (size_t)bound);
        cf* out = r.rxq.data() + old;
        const cf* x0 = r.air.v.data();
        const int64_t base = r.air.base;
        int64_t q_int = r.q_int, k = 0;
        double q_frac = r.q_frac, agc_p = r.agc_p;
        const double q_step = r.q_step;
        float gain = r.agc_gain;
        int agc_count = r.agc_count;
        const cf mu = r.rx_mu, nu = r.rx_nu;
        const bool agc = cfg.agc;
        const float out_scale = r.enabled ? 1.0f : 0.0f;
        if (!agc)
            gain = (float)manual_gain;
        while (q_int + HALF + 1 < end && k < bound) {
            int ph = (int)(q_frac * NPH + 0.5);
            int64_t qi = q_int;
            if (ph >= NPH) {
                ph = 0;
                qi++;
            }
            cf acc = fir(R.hd[ph], x0 + (qi - (HALF - 1) - base));
            acc = cmul(mu, acc) + cmul(nu, std::conj(acc));
            if (agc) {
                const double p = (double)acc.real() * acc.real() + (double)acc.imag() * acc.imag();
                agc_p += (p > agc_p ? agc_alpha_down : agc_alpha_up) * (p - agc_p);
                if ((agc_count++ & 7) == 0)
                    gain = (float)std::sqrt(agc_target_p / std::max(agc_p, 1e-30));
            }
            acc *= gain;
            out[k++] = cf(quantize(acc.real(), adc_levels, adc_inv),
                          quantize(acc.imag(), adc_levels, adc_inv)) *
                       out_scale;
            q_frac += q_step;
            const int64_t whole = (int64_t)q_frac;
            q_int += whole;
            q_frac -= (double)whole;
        }
        r.rxq.resize(old + (size_t)k);
        r.q_int = q_int;
        r.q_frac = q_frac;
        r.agc_p = agc_p;
        r.agc_gain = gain;
        r.agc_count = agc_count;
        r.air.drop_before(r.q_int - HALF - 2);
    }

    void process()
    {
        int64_t S = MAX_BLOCK;
        for (int i = 0; i < n; i++)
            S = std::min(S, steps_available(st[i]));
        if (S > 0) {
            for (auto& s : st) {
                s.gtx.jump();
                s.grx.jump();
            }
            pool->run(n, [this, S](int i) { tx_block(i, S); });
            pool->run(n, [this, S](int j) {
                rx_block(j, S);
                resample_rx(st[j]);
            });
            // keep the last taps-1 transmit samples for the next block's multipath
            const int L = taps;
            for (auto& s : st)
                if (L > 1)
                    std::copy(s.ab.end() - (L - 1), s.ab.end(), s.ab.begin());
            m += S;
        }
    }

    int pull(int j, cf* out, int max)
    {
        station& r = st[j];
        const int avail = (int)(r.rxq.size() - r.rxq_pos);
        const int k = std::min(avail, max);
        std::copy(r.rxq.begin() + r.rxq_pos, r.rxq.begin() + r.rxq_pos + k, out);
        r.rxq_pos += k;
        if (r.rxq_pos > 65536) {
            r.rxq.erase(r.rxq.begin(), r.rxq.begin() + r.rxq_pos);
            r.rxq_pos = 0;
        }
        return k;
    }
};

air_core::air_core(const air_config& cfg) : d(new impl(cfg)) {}
air_core::~air_core() = default;
int air_core::n_stations() const { return d->n; }
void air_core::push_tx(int i, const std::complex<float>* x, int n) { d->push_tx(i, x, n); }
void air_core::process() { d->process(); }
int air_core::rx_available(int j) const
{
    return (int)(d->st[j].rxq.size() - d->st[j].rxq_pos);
}
int air_core::pull_rx(int j, std::complex<float>* out, int max) { return d->pull(j, out, max); }
void air_core::set_enabled(int i, bool on) { d->st[i].enabled = on; }
void air_core::set_link_loss_db(int i, int j, double db)
{
    const double old = d->gain_db[i][j];
    const float scale = (float)std::pow(10.0, (-db - old) / 20.0);
    for (auto& v : d->h[i][j])
        v *= scale;
    if (i != j)
        d->h[j][i] = d->h[i][j];
    d->gain_db[i][j] = d->gain_db[j][i] = -db;
    d->rebuild_hall();
}
double air_core::link_gain_db(int i, int j) const { return d->gain_db[i][j]; }
double air_core::noise_dbm(int j) const { return 10.0 * std::log10(d->st[j].noise_var); }
int64_t air_core::air_time() const { return d->m; }

std::string air_core::describe() const
{
    std::ostringstream o;
    char buf[256];
    o << "Fake Air: " << d->n << " stations, fc " << d->cfg.fc / 1e9 << " GHz, fs "
      << d->cfg.fs / 1e6 << " MS/s\n";
    for (int i = 0; i < d->n; i++) {
        const auto& s = d->st[i];
        std::snprintf(buf,
                      sizeof(buf),
                      "  station %d at (%.1f, %.1f) m, clock %+.2f ppm (CFO %+.0f Hz), "
                      "TX %.1f dBm full scale, noise %.1f dBm\n",
                      i,
                      s.c.x,
                      s.c.y,
                      s.c.ppm,
                      d->cfg.fc * s.e,
                      s.c.tx_power_dbm,
                      10.0 * std::log10(s.noise_var));
        o << buf;
    }
    o << "  per-subcarrier SNR (dB) of transmitter (row) at receiver (column), signal at -12 dBFS:\n";
    for (int i = 0; i < d->n; i++) {
        o << "   ";
        for (int j = 0; j < d->n; j++) {
            const double prx = d->st[i].c.tx_power_dbm - 12.0 + d->gain_db[i][j];
            const double snr = prx - 10.0 * std::log10(12.0) -
                               (10.0 * std::log10(d->st[j].noise_var) - 10.0 * std::log10(128.0));
            std::snprintf(buf, sizeof(buf), " %6.1f%s", snr, i == j ? "*" : " ");
            o << buf;
        }
        o << "\n";
    }
    o << "  (* = own echo through the self-isolation)\n";
    return o.str();
}

} // namespace ofdma_mesh
} // namespace gr
