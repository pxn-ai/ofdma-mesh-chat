/* -*- c++ -*- */
/*
 * Station PHY of the OFDMA mesh. See phy_core.h for the overview.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "fft.h"
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/mcs.h>
#include <gnuradio/ofdma_mesh/phy_core.h>
#include <gnuradio/ofdma_mesh/qam.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <limits>

namespace gr {
namespace ofdma_mesh {

using namespace frame;
using detail::cmul;
using detail::cmulc;
using cf = std::complex<float>;
using cd = std::complex<double>;

namespace {

constexpr int64_t RING_MIN = int64_t(1) << 18; // shortest history of samples (136 ms)
constexpr int TXF_BITS = 16;
constexpr int64_t TXF = int64_t(1) << TXF_BITS;
constexpr int64_t TXF_MASK = TXF - 1;
constexpr int GEN_LEAD = 960;      // build a TX frame this many samples before it starts
constexpr int CAL_SEG = 16384;     // TX segment used for loop delay calibration
constexpr int MAX_ECHO_DELAY = 1 << 22; // widest loop delay search (2.2 s)
constexpr int TRACK_W = 12;        // sync tracking search half-width
constexpr double SC_THRESH = 0.3;  // Schmidl-Cox metric threshold (about 1 dB wideband SNR)
constexpr double DETECT_RHO = 0.3; // normalized correlation to accept a sync symbol
constexpr double TRACK_RHO = 0.1;  // normalized correlation to keep sync
constexpr double SLIP_RATIO = 1.3; // a half-symbol neighbour this much stronger means a slip
constexpr int SLIP_VOTES = 4;      // ... in this many frames in a row
// A follower tracks the sync with a window that starts TRACK_OFF samples into the
// sync's cyclic prefix: our own echo stops at the frame start and resumes at
// symbol 1, both much stronger than the coordinator's sync, so the window keeps
// clear of both edges (filter ringing, a sample or two of misalignment).
constexpr int TRACK_OFF = 16;
// last sample offset (from the frame start) that tracking and its slip check read
constexpr int TRACK_REACH = CP - TRACK_OFF + TRACK_W + 64 + 1 + FFT;
constexpr int CTRL_LOST_FRAMES = 100; // synced but deaf to the coordinator's control: re-acquire
// A coordinator cannot hear another coordinator's sync under its own echo, so now
// and then it stays silent for a few frames and listens like an acquiring station.
constexpr int GAP_FRAMES = 3;        // silent frames per listen gap
constexpr int GAP_FIRST_MIN = 50;    // first gap 0.5 to 1.5 s after taking over
constexpr int GAP_FIRST_SPAN = 100;
constexpr int GAP_MIN = 300;         // then every 3 to 5 s
constexpr int GAP_SPAN = 200;
constexpr int SEARCH_REACH = 40 + 64 + FFT; // samples past a plateau start a sync search reads
constexpr int ECHO_AVG = 16;       // own-echo observations averaged before adjusting D
constexpr int ECHO_LOST_FRAMES = 30; // frames sent without finding our echo before re-measuring D
constexpr int HEARD_FRAMES = 50;   // a station counts as active for this many frames
constexpr double PRESENT_SINR_DB = -8.0;
// Our own echo is far above the noise (tens of dB). A pilot estimate that only
// just clears PRESENT_SINR_DB is noise, not our echo: below this we count the
// echo as missing.
constexpr double ECHO_FOUND_DB = 10.0;
constexpr int64_t NEVER = std::numeric_limits<int64_t>::max();
constexpr double TWO_PI = 2.0 * M_PI;

//! Removes the mirror image of our own echo from the receive stream.
//!
//! IQ imbalance in the transmitter and the receiver adds to our very strong echo a
//! term in conj(tx), which lands on the mirror sub-band (0 <-> 4, 1 <-> 3) where it
//! can bury a weaker station. The echo of transmit sample m arrives at receive sample
//! m + D, so a widely linear least-squares fit of the receive samples on tx and
//! conj(tx) (TAPS taps each around m) finds the conjugate taps, which are subtracted.
//! The linear echo stays: it is in our own sub-band and tracks the loop delay.
struct echo_image_canceller {
    static constexpr int TAPS = 5;
    static constexpr int HALF = TAPS / 2;
    static constexpr int DECIM = 8; // statistics from every 8th sample
    using cd = std::complex<double>;
    // plain products (std::complex's operator* checks for NaN and is slow)
    static cd mul(cd a, cd b)
    {
        return { a.real() * b.real() - a.imag() * b.imag(), a.real() * b.imag() + a.imag() * b.real() };
    }
    static cd mulcc(cd a, cd b) // conj(a) * conj(b)
    {
        return { a.real() * b.real() - a.imag() * b.imag(), -(a.real() * b.imag() + a.imag() * b.real()) };
    }
    static cd cmul_a(cd a, cd b) // conj(a) * b
    {
        return { a.real() * b.real() + a.imag() * b.imag(), a.real() * b.imag() - a.imag() * b.real() };
    }
    cd A[TAPS][TAPS], B[TAPS][TAPS], p1[TAPS], p2[TAPS];
    double energy = 0, rx_energy = 0;
    int64_t count = 0;
    cf b[TAPS];
    bool valid = false;
    double image_db = -99;

    echo_image_canceller() { reset(); }

    void reset()
    {
        for (int k = 0; k < TAPS; k++) {
            for (int l = 0; l < TAPS; l++)
                A[k][l] = B[k][l] = 0.0;
            p1[k] = p2[k] = 0.0;
            b[k] = cf(0, 0);
        }
        energy = rx_energy = 0;
        count = 0;
        valid = false;
        image_db = -99;
    }

    //! r: received sample; v[j]: transmit sample m - HALF + j.
    cf process(cf r, const cf* v, bool stats)
    {
        if (stats) {
            double e = 0;
            for (int j = 0; j < TAPS; j++)
                e += (double)v[j].real() * v[j].real() + (double)v[j].imag() * v[j].imag();
            if (e > 0) {
                cd vc[TAPS];
                for (int j = 0; j < TAPS; j++)
                    vc[j] = cd(v[j].real(), v[j].imag());
                const cd rd(r.real(), r.imag());
                // A is Hermitian and B symmetric: accumulate the upper triangles only
                for (int k = 0; k < TAPS; k++) {
                    for (int l = k; l < TAPS; l++) {
                        A[k][l] += cmul_a(vc[k], vc[l]);
                        B[k][l] += mulcc(vc[k], vc[l]);
                    }
                    p1[k] += cmul_a(vc[k], rd);
                    p2[k] += mul(vc[k], rd);
                }
                energy += std::norm(vc[HALF]);
                rx_energy += std::norm(rd);
                count++;
            }
        }
        if (valid) {
            cf c(0, 0);
            for (int j = 0; j < TAPS; j++)
                c += detail::cmulc(b[j], v[j]); // b[j] * conj(v[j])
            r -= c;
        }
        return r;
    }

    //! Fit the taps to the statistics gathered so far, then age them by lambda.
    void solve(double lambda)
    {
        if (count < 1000 || energy <= 0)
            return;
        constexpr int N = 2 * TAPS;
        cd M[N][N + 1];
        double tr = 0;
        for (int k = 0; k < TAPS; k++)
            tr += A[k][k].real();
        const double load = 1e-7 * tr / TAPS + 1e-30;
        for (int k = 0; k < TAPS; k++) {
            for (int l = 0; l < TAPS; l++) {
                const cd a = l >= k ? A[k][l] : std::conj(A[l][k]);
                const cd bb = l >= k ? B[k][l] : B[l][k];
                M[k][l] = a;
                M[k][TAPS + l] = bb;
                M[TAPS + k][l] = std::conj(bb);
                M[TAPS + k][TAPS + l] = std::conj(a);
            }
            M[k][k] += load;
            M[TAPS + k][TAPS + k] += load;
            M[k][N] = p1[k];
            M[TAPS + k][N] = p2[k];
        }
        for (int c = 0; c < N; c++) {
            int piv = c;
            for (int r = c + 1; r < N; r++)
                if (std::abs(M[r][c]) > std::abs(M[piv][c]))
                    piv = r;
            if (std::abs(M[piv][c]) < 1e-30)
                return;
            if (piv != c)
                for (int k = c; k <= N; k++)
                    std::swap(M[c][k], M[piv][k]);
            for (int r = c + 1; r < N; r++) {
                const cd f = M[r][c] / M[c][c];
                if (f == 0.0)
                    continue;
                for (int k = c; k <= N; k++)
                    M[r][k] -= mul(f, M[c][k]);
            }
        }
        cd x[N];
        for (int r = N - 1; r >= 0; r--) {
            cd acc = M[r][N];
            for (int k = r + 1; k < N; k++)
                acc -= mul(M[r][k], x[k]);
            x[r] = acc / M[r][r];
        }
        double lin = 0, img = 0;
        for (int j = 0; j < TAPS; j++) {
            b[j] = cf((float)x[TAPS + j].real(), (float)x[TAPS + j].imag());
            lin += std::norm(x[j]);
            img += std::norm(x[TAPS + j]);
        }
        valid = true;
        image_db = lin > 0 ? 10.0 * std::log10(std::max(img, 1e-30) / lin) : -99;
        for (int k = 0; k < TAPS; k++) {
            for (int l = 0; l < TAPS; l++) {
                A[k][l] *= lambda;
                B[k][l] *= lambda;
            }
            p1[k] *= lambda;
            p2[k] *= lambda;
        }
        energy *= lambda;
        rx_energy *= lambda;
        count = (int64_t)(count * lambda);
    }
};

struct subband_fit {
    float hat[SB_WIDTH][SB_WIDTH]; // projection onto {1, x, x^2}
    int k[SB_WIDTH];
    int bin[SB_WIDTH];
    bool unit_step[SB_WIDTH]; // k[i+1] - k[i] == 1
};

struct chan_est {
    bool present = false;
    double sinr = 0;
    double sinr_db = -99;
    double noise = 1;  // per RE
    double tau = 0;    // samples
    double omega = 0;  // rad per symbol
    cf S[N_PILOT_SYM][SB_WIDTH];
};

subband_fit make_fit(int sb)
{
    subband_fit f;
    double mean = 0;
    for (int i = 0; i < SB_WIDTH; i++) {
        f.k[i] = subband_k(sb, i);
        f.bin[i] = subband_bin(sb, i);
        mean += f.k[i];
    }
    mean /= SB_WIDTH;
    for (int i = 0; i < SB_WIDTH; i++)
        f.unit_step[i] = (i + 1 < SB_WIDTH) && (f.k[i + 1] - f.k[i] == 1);
    double A[SB_WIDTH][3];
    for (int i = 0; i < SB_WIDTH; i++) {
        const double x = (f.k[i] - mean) / 6.0;
        A[i][0] = 1.0;
        A[i][1] = x;
        A[i][2] = x * x;
    }
    double M[3][3] = {};
    for (int a = 0; a < 3; a++)
        for (int b = 0; b < 3; b++)
            for (int i = 0; i < SB_WIDTH; i++)
                M[a][b] += A[i][a] * A[i][b];
    // 3x3 inverse
    const double det = M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) -
                       M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0]) +
                       M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]);
    double I[3][3];
    I[0][0] = (M[1][1] * M[2][2] - M[1][2] * M[2][1]) / det;
    I[0][1] = (M[0][2] * M[2][1] - M[0][1] * M[2][2]) / det;
    I[0][2] = (M[0][1] * M[1][2] - M[0][2] * M[1][1]) / det;
    I[1][0] = (M[1][2] * M[2][0] - M[1][0] * M[2][2]) / det;
    I[1][1] = (M[0][0] * M[2][2] - M[0][2] * M[2][0]) / det;
    I[1][2] = (M[0][2] * M[1][0] - M[0][0] * M[1][2]) / det;
    I[2][0] = (M[1][0] * M[2][1] - M[1][1] * M[2][0]) / det;
    I[2][1] = (M[0][1] * M[2][0] - M[0][0] * M[2][1]) / det;
    I[2][2] = (M[0][0] * M[1][1] - M[0][1] * M[1][0]) / det;
    for (int i = 0; i < SB_WIDTH; i++)
        for (int m = 0; m < SB_WIDTH; m++) {
            double h = 0;
            for (int a = 0; a < 3; a++)
                for (int b = 0; b < 3; b++)
                    h += A[i][a] * I[a][b] * A[m][b];
            f.hat[i][m] = (float)h;
        }
    return f;
}

inline double wrap_pi(double a)
{
    while (a > M_PI)
        a -= TWO_PI;
    while (a < -M_PI)
        a += TWO_PI;
    return a;
}

} // namespace

struct phy_core::impl {
    enum class st { off, acquire, coord, synced };

    phy_config cfg;
    int me;
    detail::fft_radix2 fft128{ FFT };
    subband_fit fits[MAX_STATIONS];
    tb_params ctrl_params;
    tb_params data_params[32];
    int data_tbs[32];

    // sample rings
    std::vector<cf> rx_ring, txh_ring, txf_ring;
    int64_t ring_len = RING_MIN, ring_mask = RING_MIN - 1; // of rx_ring and txh_ring
    // own-echo image canceller
    echo_image_canceller wl;
    int wl_D = -1;
    int64_t wl_next_solve = 0;
    int64_t n_abs = 0;
    int64_t next_event = 0;
    bool enabled = true;

    st state = st::acquire;
    int coord_id = -1;
    bool hd = false; // the network's duplex mode (the coordinator decides it)
    int coord_active_mask = 0;
    // last frame in which station j asked for half duplex (-1 = it does not)
    int64_t hd_asked[MAX_STATIONS] = { -1, -1, -1, -1, -1 };

    // The coordinator runs the network in half duplex while it, or any station it
    // still hears, asks for it (a station with a poor full-duplex link asks).
    bool network_half_duplex() const
    {
        if (cfg.half_duplex)
            return true;
        for (int j = 0; j < MAX_STATIONS; j++)
            if (j != me && hd_asked[j] >= 0 && rx_frame >= hd_asked[j] &&
                rx_frame - hd_asked[j] <= HEARD_FRAMES)
                return true;
        return false;
    }

    // acquisition (Schmidl & Cox)
    int64_t acq_deadline = NEVER;
    bool sc_on = false;
    int64_t sc_from = 0;      // first window start allowed
    bool sc_init = false;
    int64_t sc_last_full = 0;
    int64_t sc_d = -1;        // window start the sums refer to
    cd sc_P{ 0, 0 };
    double sc_E = 0; // energy of the whole 128-sample window
    bool plat = false;
    double plat_best = 0;
    int64_t plat_d = 0;
    cd plat_P{ 0, 0 };
    int plat_len = 0;
    bool fine_pending = false;
    int64_t fine_at = 0;
    int64_t fine_d = 0;
    cd fine_P{ 0, 0 };
    bool confirm_pending = false;
    int64_t confirm_at = 0;
    int confirm_root = -1;
    int64_t confirm_u = 0;
    double confirm_cfo = 0;
    int coord_ctrl_miss = 0;
    int slip_votes = 0;
    double track_rho = 0; // last sync tracking correlation (debug)
    int slip_dir = 0;
    std::vector<cf> track_ref[MAX_STATIONS]; // sync waveform as seen by the tracking window

    // coordinator listen gaps
    int64_t gap_frame = -1;          // first silent TX frame of the next gap
    int64_t listen_from = NEVER;     // receive window free of our own echo
    int64_t listen_to = NEVER;
    uint32_t rng = 1;

    // receive frame timing
    double rx_start = 0;
    int64_t rx_frame = 0;
    bool rx_frame_known = false;
    int next_sym = 0;
    double frame_len = FRAME_LEN;
    double drift_int = 0;
    double cfo = 0;
    int sync_miss = 0;
    double sync_cfo_res = 0;
    double sync_cfo_avg = 0;
    bool sync_valid = false;
    std::vector<cf> grid;

    // transmit
    bool tx_on = false;
    int64_t tx_next_start = NEVER;
    int64_t tx_next_frame = 0;
    int64_t tx_last_end = 0;
    int64_t tx_first_active = -1;
    int64_t coord_t0 = 0;
    std::deque<tx_tb> txq;
    struct tx_rec {
        int64_t frame = -1;
        bool subband = false;
    };
    std::array<tx_rec, 256> tx_frames;
    std::vector<cf> tx_buf;

    // own echo
    int D = -1;
    bool D_known = false;
    int64_t cal_next = NEVER;
    int cal_fail = 0;
    double echo_acc = 0;
    int echo_cnt = 0;
    double echo_err_last = 0;
    int echo_bad = 0;
    int echo_missing = 0;  // frames we sent whose echo was not found
    int64_t slip_seg = NEVER; // after a reported slip: start of the full-power segment to measure on
    // A follower's echo is aligned to the coordinator's timing. In half duplex the
    // coordinator is silent (sync symbol only) in our own frames, and after a
    // sample slip our misaligned echo can hide it: keep its last good timing.
    double coord_tau_ref = 0;
    bool coord_tau_ok = false;

    // neighbours
    std::array<int64_t, MAX_STATIONS> last_heard;
    std::array<double, MAX_STATIONS> sinr_last;

    // outputs
    std::vector<rx_ctrl_info> out_ctrl;
    std::vector<rx_tb_job> out_jobs;
    std::vector<tx_tick> out_ticks;
    std::vector<std::string> out_log;
    phy_status stat;
    bool debug = std::getenv("OFDMA_DEBUG") != nullptr;

    // receive statistics for take_rx_stats() (local only, never sent on air)
    struct link_acc {
        int frames = 0, data_frames = 0, mcs = MCS_NONE, qm = 2;
        double sinr_db_sum = 0;
        double err = 0, ref = 0;
        double sc_err[SB_WIDTH] = {}, sc_ref[SB_WIDTH] = {};
        double chan[SB_WIDTH] = {};
        int chan_n = 0;
        double tau = 0, cfo_res_hz = 0;
        // constellation ring: the newest points, kept across reports. Data frames of
        // the highest modulation heard win (see stats_add), so the picture shows the
        // link's own modulation even when its data is sparse.
        std::vector<cf> pts;
        size_t pts_next = 0;
        int pts_qm = 0, pts_mcs = MCS_NONE;
        bool pts_data = false;
        int pts_age = 1 << 20; // reports since the ring's kind of frame was last heard
    };
    static constexpr int PTS_DATA_HOLD = 20; // 5 s at the usual 0.25 s reports
    link_acc lacc[MAX_STATIONS];
    std::vector<double> psd_acc;
    int psd_frames = 0;
    int stats_frames = 0;
    uint32_t stats_rng = 12345;

    explicit impl(const phy_config& c) : cfg(c), me(c.station_id)
    {
        if (me < 0 || me >= MAX_STATIONS)
            throw std::invalid_argument("phy_core: station_id must be 0..4");
        rng = 0x9E3779B9u ^ (uint32_t)(me + 1) * 2654435761u;
        for (int r = 0; r < MAX_STATIONS; r++) {
            const auto& w = sync_waveform(r);
            track_ref[r].resize(FFT);
            for (int m = 0; m < FFT; m++)
                track_ref[r][m] = w[(m - TRACK_OFF + FFT) % FFT];
        }
        for (int sb = 0; sb < MAX_STATIONS; sb++)
            fits[sb] = make_fit(sb);
        ctrl_params = nr_tb_params(CTRL_BITS, 0.125, CTRL_CODED_BITS, 2, 0);
        for (int m = 0; m < 32; m++) {
            data_tbs[m] = 0;
            if (m < nr_mcs_count()) {
                const auto mi = nr_mcs(m);
                data_tbs[m] = nr_tbs_mcs(N_DATA_RE, m);
                data_params[m] =
                    nr_tb_params(data_tbs[m], mi.r1024 / 1024.0, N_DATA_RE * mi.qm, mi.qm, 0);
            }
        }
        const int reach = std::max(cfg.max_echo_delay, cfg.echo_delay);
        if (cfg.max_echo_delay < 0 || reach > MAX_ECHO_DELAY)
            throw std::invalid_argument("phy_core: the loop delay can be searched up to " +
                                        std::to_string(MAX_ECHO_DELAY) + " samples, not " +
                                        std::to_string(cfg.max_echo_delay < 0 ? cfg.max_echo_delay : reach));
        // a measurement looks back over the whole search range and one TX segment
        while (ring_len < CAL_SEG + (int64_t)reach + 1)
            ring_len <<= 1;
        ring_mask = ring_len - 1;
        rx_ring.assign(ring_len, cf(0, 0));
        txh_ring.assign(ring_len, cf(0, 0));
        txf_ring.assign(TXF, cf(0, 0));
        grid.assign((size_t)N_SYM * FFT, cf(0, 0));
        psd_acc.assign(FFT, 0.0);
        tx_buf.assign(FRAME_LEN, cf(0, 0));
        last_heard.fill(-1);
        sinr_last.fill(-99);
        if (cfg.echo_delay >= 0) {
            D = cfg.echo_delay;
            D_known = true;
        }
        stat.station_id = me;
        start_acquire();
    }

    // ------------------------------------------------------------------ utils
    cf rx(int64_t i) const { return rx_ring[i & ring_mask]; }
    cf txh(int64_t i) const { return txh_ring[i & ring_mask]; }

    void log(const char* fmt, ...) __attribute__((format(printf, 2, 3)))
    {
        char buf[512];
        va_list ap;
        va_start(ap, fmt);
        std::vsnprintf(buf, sizeof(buf), fmt, ap);
        va_end(ap);
        char head[64];
        std::snprintf(head, sizeof(head), "[st%d t=%.3fs] ", me, n_abs / cfg.fs);
        out_log.push_back(std::string(head) + buf);
    }

    uint32_t next_rand()
    {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        return rng;
    }

    bool in_gap(int64_t f) const { return gap_frame >= 0 && f >= gap_frame && f < gap_frame + GAP_FRAMES; }

    // Which of the frames after f may carry our data, as far as we know now
    // (bit k: frame f + 1 + k). The MAC uses it to build a TB just before our
    // turn in half duplex instead of several turns ahead.
    int allowed_ahead(int64_t f) const
    {
        int mask = 0;
        for (int k = 0; k < 8; k++) {
            const int64_t g = f + 1 + k;
            const bool gap = state == st::coord && D_known && in_gap(g);
            if (!gap && data_allowed(g))
                mask |= 1 << k;
        }
        return mask;
    }

    bool rx_active() const
    {
        return state == st::synced || (state == st::coord && D_known);
    }

    int64_t listen_samples() const
    {
        return (int64_t)((cfg.listen_time + cfg.listen_stagger * me) * cfg.fs);
    }

    int my_active_mask() const
    {
        int m = 1 << me;
        for (int j = 0; j < MAX_STATIONS; j++)
            if (j != me && last_heard[j] >= 0 && rx_frame - last_heard[j] <= HEARD_FRAMES)
                m |= 1 << j;
        return m;
    }

    // In half duplex every JOIN_EVERY-th frame belongs to no one in the schedule:
    // the coordinator and its members stay quiet (sync symbol only), and a station
    // the coordinator does not list yet sends there and only there. Without it a
    // coordinator that has lost everyone (a fade, a follower's sample slip) gives
    // itself every frame and could only hear a returning station under its own
    // transmission. 1024 is a multiple of 8, so the frame-number wrap keeps the rhythm.
    static constexpr int JOIN_EVERY = 8;
    static bool join_frame(int64_t f) { return (int)((f & 1023) % JOIN_EVERY) == JOIN_EVERY - 1; }

    bool data_allowed(int64_t f) const
    {
        if (!hd)
            return true;
        if (state != st::coord && !(coord_active_mask & (1 << me)))
            return join_frame(f); // not scheduled yet: say hello in the join frames
        if (join_frame(f))
            return false;
        int mask = state == st::coord ? my_active_mask() : coord_active_mask;
        mask |= 1 << me;
        int ids[MAX_STATIONS];
        int n = 0;
        for (int j = 0; j < MAX_STATIONS; j++)
            if (mask & (1 << j))
                ids[n++] = j;
        // Only the low 10 bits of the frame number are shared (control word): a
        // follower that locked later counts the high bits from its own start, so
        // the schedule must not depend on them. (1024 is not a multiple of 3 or 5:
        // at the wrap one station misses one frame, the same for everyone.) Turns
        // are counted over the frames that are not join frames, so they rotate fairly.
        const int k = (int)(f & 1023);
        return ids[(k - k / JOIN_EVERY) % n] == me;
    }

    // ----------------------------------------------------------- state changes
    void reset_sc()
    {
        sc_init = false;
        plat = false;
        fine_pending = false;
        confirm_pending = false;
        sc_from = n_abs;
    }

    void clear_tx_future()
    {
        std::fill(txf_ring.begin(), txf_ring.end(), cf(0, 0));
        tx_on = false;
        tx_next_start = NEVER;
        tx_last_end = 0;
    }

    void start_acquire()
    {
        gap_frame = -1;
        listen_from = listen_to = NEVER;
        state = st::acquire;
        coord_id = -1;
        hd = false;
        for (auto& a : hd_asked)
            a = -1;
        rx_frame_known = false;
        clear_tx_future();
        sc_on = true;
        reset_sc();
        acq_deadline = cfg.allow_coordinator ? n_abs + listen_samples() : NEVER;
        sync_miss = 0;
    }

    void become_coordinator()
    {
        state = st::coord;
        coord_id = me;
        hd = cfg.half_duplex;
        cfo = 0;
        frame_len = FRAME_LEN;
        drift_int = 0;
        coord_t0 = n_abs + GEN_LEAD + 64;
        rx_frame_known = true;
        tx_on = true;
        tx_last_end = 0;
        tx_next_frame = 0;
        tx_next_start = coord_t0;
        tx_first_active = coord_t0;
        acq_deadline = NEVER;
        reset_sc();
        sc_on = false; // our own echo hides other coordinators: listen in gaps instead
        gap_frame = GAP_FIRST_MIN + (int64_t)(next_rand() % GAP_FIRST_SPAN);
        listen_from = listen_to = NEVER;
        if (D_known)
            init_coord_rx();
        else
            cal_next = tx_first_active + CAL_SEG + cfg.max_echo_delay + 64;
        log("no coordinator heard, becoming coordinator (%s duplex)", hd ? "half" : "full");
    }

    void init_coord_rx()
    {
        rx_frame = std::max<int64_t>(0, (n_abs - coord_t0 - D) / FRAME_LEN + 1);
        rx_start = (double)(coord_t0 + rx_frame * FRAME_LEN + D);
        next_sym = 0;
    }

    void lock_to(int root, int64_t u, double cfo_est)
    {
        if (state == st::coord) {
            log("hearing coordinator %d with lower id, handing over", root);
            clear_tx_future();
        }
        state = st::synced;
        gap_frame = -1;
        listen_from = listen_to = NEVER;
        coord_id = root;
        cfo = cfo_est;
        sync_cfo_avg = 0;
        drift_int = 0;
        frame_len = FRAME_LEN * (1.0 - cfo / cfg.fc);
        rx_start = (double)(u - CP) + frame_len;
        rx_frame = 0;
        rx_frame_known = false;
        next_sym = 0;
        sync_miss = 0;
        coord_ctrl_miss = 0;
        slip_votes = 0;
        coord_tau_ok = false;
        hd = false;
        sc_on = false;
        acq_deadline = NEVER;
        log("locked to coordinator %d, CFO %.1f Hz", root, cfo);
    }

    void lose_sync()
    {
        stat.sync_losses++;
        log("lost the coordinator's sync, listening again");
        start_acquire();
    }

    // ------------------------------------------------------------ S&C search
    // Schmidl & Cox metric M = |P|^2 / (E/2)^2 with E the energy of both halves.
    // Normalising by both halves (not only the second) keeps M <= 1, so a loud
    // stretch followed by a quiet one cannot look like a repeated half symbol.
    void sc_recompute(int64_t d)
    {
        cd P(0, 0);
        double E = 0;
        for (int m = 0; m < 64; m++) {
            const cf a = rx(d + m), b = rx(d + m + 64);
            P += cd(cmulc(b, a));
            E += (double)std::norm(a) + (double)std::norm(b);
        }
        sc_P = P;
        sc_E = E;
        sc_d = d;
        sc_last_full = d;
        sc_init = true;
    }

    void sc_update()
    {
        const int64_t d = n_abs - FFT; // window start of the newest full window
        if (d < sc_from)
            return;
        if (!sc_init || d != sc_d + 1 || d - sc_last_full >= 4096) {
            sc_recompute(d);
        } else {
            const cf r_old = rx(d - 1), r_mid = rx(d + 63), r_new = rx(d + 127);
            sc_P += cd(cmulc(r_new, r_mid)) - cd(cmulc(r_mid, r_old));
            sc_E += (double)std::norm(r_new) - (double)std::norm(r_old);
            sc_d = d;
        }
        if (fine_pending || confirm_pending)
            return;
        if (state == st::coord && d + SEARCH_REACH > listen_to) {
            plat = false; // the search would read our own echo again
            return;
        }
        const double R = std::max(0.5 * sc_E, 1e-20);
        const double M = std::norm(sc_P) / (R * R);
        if (M > SC_THRESH) {
            if (!plat) {
                plat = true;
                plat_best = M;
                plat_d = d;
                plat_P = sc_P;
                plat_len = 0;
            } else if (M > plat_best) {
                plat_best = M;
                plat_d = d;
                plat_P = sc_P;
            }
            if (++plat_len > 80)
                end_plateau();
        } else if (plat) {
            end_plateau();
        }
    }

    void end_plateau()
    {
        plat = false;
        fine_pending = true;
        fine_d = plat_d;
        fine_P = plat_P;
        fine_at = plat_d + SEARCH_REACH + 1; // last sample the wide search reads
        next_event = std::min(next_event, fine_at);
    }

    // Normalized correlation search of a sync waveform over window starts
    // [u_lo, u_hi] after derotating by cfo_hz (phase referenced at u_lo).
    double sync_search(int root,
                       int64_t u_lo,
                       int64_t u_hi,
                       double cfo_hz,
                       int64_t& best_u,
                       std::vector<double>* mags = nullptr)
    {
        const auto& ref = sync_waveform(root);
        double es = 0;
        for (const auto& v : ref)
            es += std::norm(v);
        const int L = (int)(u_hi - u_lo) + FFT;
        std::vector<cf> y(L);
        const double w = -TWO_PI * cfo_hz / cfg.fs;
        for (int m = 0; m < L; m++) {
            const double ph = w * m;
            y[m] = rx(u_lo + m) * cf((float)std::cos(ph), (float)std::sin(ph));
        }
        double best = -1;
        best_u = u_lo;
        if (mags)
            mags->assign(u_hi - u_lo + 1, 0.0);
        for (int u = 0; u <= u_hi - u_lo; u++) {
            cf acc(0, 0);
            float e = 0;
            for (int m = 0; m < FFT; m++) {
                acc += cmulc(y[u + m], ref[m]);
                e += std::norm(y[u + m]);
            }
            const double rho = std::norm(acc) / (std::max((double)e, 1e-30) * es);
            if (mags)
                (*mags)[u] = std::abs(acc);
            if (rho > best) {
                best = rho;
                best_u = u_lo + u;
            }
        }
        return best;
    }

    // Frequency offset left after derotating by cfo_hz, from the sync symbol at u:
    // each half is matched to the known waveform first, so the other stations'
    // signals (which may overlap a foreign network's sync) barely affect it.
    // Unambiguous within +-fs/128 (+-15 kHz).
    double sync_residual_hz(int root, int64_t u, double cfo_hz) const
    {
        const auto& ref = sync_waveform(root);
        const double step = -TWO_PI * cfo_hz / cfg.fs;
        const cf rs((float)std::cos(step), (float)std::sin(step));
        cf rot(1, 0);
        cd c1(0, 0), c2(0, 0);
        for (int m = 0; m < FFT; m++) {
            const cf y = cmul(rx(u + m), rot);
            rot = cmul(rot, rs);
            (m < 64 ? c1 : c2) += cd(cmulc(y, ref[m]));
        }
        return std::arg(c2 * std::conj(c1)) * cfg.fs / (TWO_PI * 64.0);
    }

    // Normalised correlation with a reference waveform at one window start.
    double corr_at(const std::vector<cf>& ref, int64_t u, double cfo_hz) const
    {
        const double step = -TWO_PI * cfo_hz / cfg.fs;
        const cf rs((float)std::cos(step), (float)std::sin(step));
        cf rot(1, 0);
        cf acc(0, 0);
        double e = 0, es = 0;
        for (int m = 0; m < FFT; m++) {
            const cf y = cmul(rx(u + m), rot);
            rot = cmul(rot, rs);
            acc += cmulc(y, ref[m]);
            e += std::norm(y);
            es += std::norm(ref[m]);
        }
        return std::norm(acc) / (std::max(e, 1e-30) * es);
    }

    // The sync symbol is [CP | A | A] with A 64 samples long, so the whole symbol
    // is 64-periodic: a window one half symbol early still matches 96 of its 128
    // samples (rho ~0.56) and one half symbol late matches 64 (rho ~0.25). Every
    // search therefore also looks one half symbol either side of where the
    // Schmidl & Cox plateau points, and keeps the strongest peak.
    void fine_search()
    {
        fine_pending = false;
        stat.sync_searches++;
        const double cfo_c = std::arg(fine_P) * cfg.fs / (TWO_PI * 64.0);
        double best = -1;
        int best_root = -1;
        int64_t best_u = 0;
        for (int root = 0; root < MAX_STATIONS; root++) {
            if (state == st::coord && root == me)
                continue;
            int64_t u;
            const double rho = sync_search(root, fine_d - 8, fine_d + 40, cfo_c, u);
            if (rho > best) {
                best = rho;
                best_root = root;
                best_u = u;
            }
        }
        // a late half-symbol match peaks near 0.25, so look wider from half the threshold
        if (best > 0.5 * DETECT_RHO) {
            int64_t u;
            const double rho = sync_search(best_root, fine_d - 8 - 64, fine_d + 40 + 64, cfo_c, u);
            if (rho > best) {
                best = rho;
                best_u = u;
            }
        }
        if (debug)
            log("fine search d=%lld cfo_c=%.1f best root %d rho %.3f u=%lld", (long long)fine_d, cfo_c,
                best_root, best, (long long)best_u);
        if (best > DETECT_RHO) {
            if (state == st::coord && best_root > me)
                return; // a higher id coordinator will hand over to us
            confirm_pending = true;
            confirm_root = best_root;
            confirm_u = best_u;
            confirm_cfo = cfo_c + sync_residual_hz(best_root, best_u, cfo_c);
            confirm_at = best_u + FRAME_LEN + FFT + 8 + 64 + 1;
        }
    }

    void confirm()
    {
        confirm_pending = false;
        const int64_t u_exp = confirm_u + FRAME_LEN;
        int64_t u;
        const double rho = sync_search(confirm_root, u_exp - 8 - 64, u_exp + 8 + 64, confirm_cfo, u);
        const int64_t off = u - u_exp;
        const bool on_time = std::llabs(off) <= 8;
        const bool half_off = std::llabs(std::llabs(off) - 64) <= 8;
        if (debug)
            log("confirm root %d rho %.3f u=%lld (%+lld)", confirm_root, rho, (long long)u, (long long)off);
        if (rho <= DETECT_RHO || !(on_time || half_off))
            return;
        // average the frequency estimates of both sync symbols
        const double cfo_ref = confirm_cfo + 0.5 * sync_residual_hz(confirm_root, u, confirm_cfo);
        if (debug)
            log("confirm cfo %.1f -> %.1f", confirm_cfo, cfo_ref);
        if (state == st::coord && confirm_root > me)
            return;
        lock_to(confirm_root, u, cfo_ref);
    }

    // ------------------------------------------------------------ RX frames
    int64_t sym_ready_at() const
    {
        const int64_t base = std::llround(rx_start);
        if (next_sym == 0)
            return state == st::synced ? base + TRACK_REACH + 1 : base;
        return base + (int64_t)next_sym * SYM_LEN + CP - cfg.fft_backoff + FFT;
    }

    void fft_window(int64_t w, int64_t base, cf* out)
    {
        if (cfo != 0.0) {
            const double step = -TWO_PI * cfo / cfg.fs;
            const double ph0 = step * (double)(w - base);
            const cf rot_step((float)std::cos(step), (float)std::sin(step));
            cf rot((float)std::cos(ph0), (float)std::sin(ph0));
            for (int m = 0; m < FFT; m++) {
                out[m] = cmul(rx(w + m), rot);
                rot = cmul(rot, rot_step);
            }
        } else {
            for (int m = 0; m < FFT; m++)
                out[m] = rx(w + m);
        }
        fft128.forward(out);
    }

    void advance_frame()
    {
        rx_frame++;
        if (state == st::synced)
            rx_start += frame_len;
        else if (state == st::coord)
            rx_start = (double)(coord_t0 + rx_frame * FRAME_LEN + D);
        next_sym = 0;
    }

    void track_sync()
    {
        const int64_t base = std::llround(rx_start);
        const int64_t u0 = base + CP - TRACK_OFF;
        std::vector<double> mags;
        // derotation phase referenced at the frame start, like the data symbols
        const auto& ref = track_ref[coord_id];
        double es = 0;
        for (const auto& v : ref)
            es += std::norm(v);
        const int L = 2 * TRACK_W + FFT;
        std::vector<cf> y(L);
        const double step = -TWO_PI * cfo / cfg.fs;
        for (int m = 0; m < L; m++) {
            const double ph = step * (double)(u0 - TRACK_W + m - base);
            y[m] = rx(u0 - TRACK_W + m) * cf((float)std::cos(ph), (float)std::sin(ph));
        }
        double best = -1;
        int bi = 0;
        mags.assign(2 * TRACK_W + 1, 0);
        for (int i = 0; i <= 2 * TRACK_W; i++) {
            cf acc(0, 0);
            float e = 0;
            for (int m = 0; m < FFT; m++) {
                acc += cmulc(y[i + m], ref[m]);
                e += std::norm(y[i + m]);
            }
            mags[i] = std::abs(acc);
            const double rho = std::norm(acc) / (std::max((double)e, 1e-30) * es);
            if (rho > best) {
                best = rho;
                bi = i;
            }
        }
        track_rho = best;
        if (best < TRACK_RHO) {
            sync_valid = false;
            if (++sync_miss >= cfg.sync_lost_frames)
                lose_sync();
            return;
        }
        sync_valid = true;
        sync_miss = 0;
        // Locked one half symbol off? The true peak is then about 1.8x (or 4x)
        // stronger than ours. Act only when it is so several frames in a row.
        {
            const int64_t ub = u0 - TRACK_W + bi;
            double alt = 0;
            int dir = 0;
            for (int sgn = -1; sgn <= 1; sgn += 2)
                for (int k = -1; k <= 1; k++) {
                    const double r = corr_at(ref, ub + sgn * 64 + k, cfo);
                    if (r > alt) {
                        alt = r;
                        dir = sgn;
                    }
                }
            if (alt > SLIP_RATIO * best && alt > DETECT_RHO) {
                slip_votes = dir == slip_dir ? slip_votes + 1 : 1;
                slip_dir = dir;
            } else {
                slip_votes = 0;
            }
            if (slip_votes >= SLIP_VOTES) {
                stat.sync_slips++;
                slip_votes = 0;
                log("sync timing was %d samples off (rho %.2f vs %.2f), corrected", -dir * 64, best, alt);
                rx_start += dir * 64;
                reschedule_tx();
                return;
            }
        }
        double frac = 0;
        if (bi > 0 && bi < 2 * TRACK_W) {
            const double a = mags[bi - 1], b = mags[bi], c = mags[bi + 1];
            const double den = a - 2 * b + c;
            if (den < 0)
                frac = std::max(-0.5, std::min(0.5, 0.5 * (a - c) / den));
        }
        const double err = (bi - TRACK_W) + frac;
        // residual frequency from the matched halves (y is already derotated by cfo)
        cd c1(0, 0), c2(0, 0);
        for (int m = 0; m < FFT; m++)
            (m < 64 ? c1 : c2) += cd(cmulc(y[bi + m], ref[m]));
        sync_cfo_res = std::arg(c2 * std::conj(c1)) * cfg.fs / (TWO_PI * 64.0);
        rx_start += 0.5 * err;
        drift_int = std::max(-2.0, std::min(2.0, drift_int + 0.02 * err));
    }

    void process_symbol()
    {
        const int64_t base = std::llround(rx_start);
        if (base < n_abs - ring_len / 2) {
            // fell too far behind (should not happen); skip the frame
            log("receive pointer fell behind, skipping a frame");
            advance_frame();
            return;
        }
        const int s = next_sym;
        if (s == 0) {
            if (state == st::synced)
                track_sync();
            if (state == st::synced || state == st::coord)
                next_sym = 1;
            return;
        }
        const int64_t w = base + (int64_t)s * SYM_LEN + CP - cfg.fft_backoff;
        fft_window(w, base, &grid[(size_t)s * FFT]);
        next_sym++;
        if (next_sym == N_SYM) {
            process_frame();
            if (state == st::synced || state == st::coord)
                advance_frame();
        }
    }

    chan_est estimate(int sb)
    {
        chan_est e;
        const subband_fit& fit = fits[sb];
        cf H[N_PILOT_SYM][SB_WIDTH];
        for (int p = 0; p < N_PILOT_SYM; p++) {
            const int s = PILOT_FIRST + PILOT_STEP * p;
            for (int i = 0; i < SB_WIDTH; i++)
                H[p][i] = cmulc(grid[(size_t)s * FFT + fit.bin[i]], pilot(sb, s, i));
        }
        cd rf(0, 0), rt(0, 0);
        for (int p = 0; p < N_PILOT_SYM; p++)
            for (int i = 0; i + 1 < SB_WIDTH; i++)
                if (fit.unit_step[i])
                    rf += cd(cmulc(H[p][i + 1], H[p][i]));
        for (int p = 0; p + 1 < N_PILOT_SYM; p++)
            for (int i = 0; i < SB_WIDTH; i++)
                rt += cd(cmulc(H[p + 1][i], H[p][i]));
        e.tau = -std::arg(rf) * FFT / TWO_PI;
        e.omega = std::arg(rt) / PILOT_STEP;

        cf rotk[SB_WIDTH];
        for (int i = 0; i < SB_WIDTH; i++) {
            const double a = TWO_PI * fit.k[i] * e.tau / FFT;
            rotk[i] = cf((float)std::cos(a), (float)std::sin(a));
        }
        cf F[N_PILOT_SYM][SB_WIDTH];
        double res = 0;
        for (int p = 0; p < N_PILOT_SYM; p++) {
            const int s = PILOT_FIRST + PILOT_STEP * p;
            const double a = -e.omega * s;
            const cf rots((float)std::cos(a), (float)std::sin(a));
            cf G[SB_WIDTH];
            for (int i = 0; i < SB_WIDTH; i++)
                G[i] = cmul(cmul(H[p][i], rotk[i]), rots);
            for (int i = 0; i < SB_WIDTH; i++) {
                cf acc(0, 0);
                for (int m = 0; m < SB_WIDTH; m++)
                    acc += fit.hat[i][m] * G[m];
                F[p][i] = acc;
                res += std::norm(G[i] - acc);
            }
        }
        e.noise = std::max(res / (N_PILOT_SYM * (SB_WIDTH - 3)), 1e-30);
        double ps = 0;
        for (int p = 0; p < N_PILOT_SYM; p++) {
            for (int i = 0; i < SB_WIDTH; i++) {
                cf v;
                if (p == 0)
                    v = (2.0f * F[0][i] + F[1][i]) / 3.0f;
                else if (p == N_PILOT_SYM - 1)
                    v = (2.0f * F[p][i] + F[p - 1][i]) / 3.0f;
                else
                    v = 0.25f * F[p - 1][i] + 0.5f * F[p][i] + 0.25f * F[p + 1][i];
                e.S[p][i] = v;
                ps += std::norm(v);
            }
        }
        ps /= (N_PILOT_SYM * SB_WIDTH);
        e.sinr = ps / e.noise;
        e.sinr_db = 10.0 * std::log10(std::max(e.sinr, 1e-12));
        e.present = e.sinr_db > PRESENT_SINR_DB && ps > 0;
        return e;
    }

    // Equalized symbols and per-RE SNR of REs [re0, re0 + n) of a sub-band.
    void equalize(int sb, const chan_est& e, int re0, int n, std::vector<cf>& y, std::vector<float>& snr)
    {
        const subband_fit& fit = fits[sb];
        y.resize(n);
        snr.resize(n);
        cf rotk[SB_WIDTH];
        for (int i = 0; i < SB_WIDTH; i++) {
            const double a = -TWO_PI * fit.k[i] * e.tau / FFT;
            rotk[i] = cf((float)std::cos(a), (float)std::sin(a));
        }
        const auto& dsyms = data_symbols();
        int last_s = -1;
        cf rots(1, 0);
        int t0 = 0;
        float alpha = 0;
        for (int r = 0; r < n; r++) {
            const int re = re0 + r;
            const int s = dsyms[re / SB_WIDTH];
            const int i = re % SB_WIDTH;
            if (s != last_s) {
                last_s = s;
                const double a = e.omega * s;
                rots = cf((float)std::cos(a), (float)std::sin(a));
                const double pos = (s - PILOT_FIRST) / (double)PILOT_STEP;
                t0 = std::min(N_PILOT_SYM - 2, std::max(0, (int)std::floor(pos)));
                alpha = (float)(pos - t0);
            }
            const cf S = (1.0f - alpha) * e.S[t0][i] + alpha * e.S[t0 + 1][i];
            const cf H = cmul(cmul(S, rotk[i]), rots);
            const float g = std::norm(H);
            const cf Y = grid[(size_t)s * FFT + fit.bin[i]];
            if (g > 1e-30f) {
                y[r] = cmulc(Y, H) / g;
                snr[r] = (float)(g / e.noise);
            } else {
                y[r] = cf(0, 0);
                snr[r] = 0;
            }
        }
    }

    // Nearest point of the unit-power square QAM with qm bits per symbol.
    static cf qam_slice(cf y, int qm)
    {
        const int m = 1 << (qm / 2); // levels per axis
        const float scale = std::sqrt(2.0f * (m * m - 1) / 3.0f);
        auto axis = [&](float v) {
            float x = v * scale;
            float o = 2.0f * std::floor(x / 2.0f) + 1.0f;
            o = std::max(-(float)(m - 1), std::min((float)(m - 1), o));
            return o / scale;
        };
        return { axis(y.real()), axis(y.imag()) };
    }

    // Add one frame of one heard station to the receive statistics. y holds the
    // equalized REs [re0, re0 + n) of its sub-band, modulated with qm bits.
    void stats_add(int sb, const chan_est& e, const std::vector<cf>& y, int re0, int n, int qm,
                   int mcs)
    {
        link_acc& a = lacc[sb];
        a.frames++;
        a.sinr_db_sum += e.sinr_db;
        a.tau = e.tau;
        a.cfo_res_hz = e.omega / TWO_PI * cfg.fs / SYM_LEN;
        if (mcs != MCS_NONE) {
            a.data_frames++;
            a.mcs = mcs;
        }
        a.qm = qm;
        for (int r = 0; r < n; r++) {
            const cf ref = qam_slice(y[r], qm);
            const double ev = std::norm(y[r] - ref), rp = std::norm(ref);
            const int i = (re0 + r) % SB_WIDTH;
            a.err += ev;
            a.ref += rp;
            a.sc_err[i] += ev;
            a.sc_ref[i] += rp;
        }
        for (int i = 0; i < SB_WIDTH; i++) {
            double p = 0;
            for (int q = 0; q < N_PILOT_SYM; q++)
                p += std::norm(e.S[q][i]);
            a.chan[i] += p / N_PILOT_SYM;
        }
        a.chan_n++;
        // constellation: a spread of this frame's REs into the ring of newest points
        const int cap = std::max(0, cfg.stats_points);
        if (cap == 0 || n == 0)
            return;
        // rank: control symbols lowest, then data by modulation order. A frame of lower
        // rank than the ring's only goes in once the ring's own kind is PTS_DATA_HOLD
        // reports old, so a busy station's broadcasts at a robust MCS don't wipe the
        // picture of its unicast at 256-QAM.
        const bool data = mcs != MCS_NONE;
        const int rank = data ? qm : 0;
        const int have = a.pts.empty() ? -1 : (a.pts_data ? a.pts_qm : 0);
        if (rank < have && a.pts_age < PTS_DATA_HOLD)
            return;
        if (rank != have) {
            a.pts.clear();
            a.pts_next = 0;
            a.pts_qm = qm;
            a.pts_data = data;
        }
        a.pts_age = 0;
        a.pts_mcs = mcs;
        const int take = std::min(n, std::max(8, cap / 8));
        const int stride = std::max(1, n / take);
        stats_rng = stats_rng * 1664525u + 1013904223u; // own generator: leaves the PHY's untouched
        const int off = (int)((stats_rng >> 8) % (uint32_t)stride);
        for (int r = off, k = 0; r < n && k < take; r += stride, k++) {
            if ((int)a.pts.size() < cap)
                a.pts.push_back(y[r]);
            else
                a.pts[a.pts_next] = y[r];
            a.pts_next = (a.pts_next + 1) % (size_t)cap;
        }
    }

    phy_rx_stats take_stats()
    {
        phy_rx_stats out;
        out.frames = stats_frames;
        if (psd_frames > 0) {
            out.psd_dbfs.resize(FFT);
            const double norm = 1.0 / ((double)psd_frames * FFT * FFT);
            for (int k = -FFT / 2; k < FFT / 2; k++) {
                const double p = psd_acc[(size_t)((k + FFT) % FFT)] * norm;
                out.psd_dbfs[(size_t)(k + FFT / 2)] = (float)(10.0 * std::log10(std::max(p, 1e-15)));
            }
        }
        for (int sb = 0; sb < MAX_STATIONS; sb++) {
            link_acc& a = lacc[sb];
            if (sb == me || a.frames == 0)
                continue;
            rx_link_stats l;
            l.src = sb;
            l.frames = a.frames;
            l.data_frames = a.data_frames;
            l.mcs = a.pts.empty() ? a.mcs : a.pts_mcs; // the MCS of the points shown
            l.qm = a.pts.empty() ? a.qm : a.pts_qm; // the modulation of the points shown
            l.sinr_db = a.sinr_db_sum / a.frames;
            const double evm = a.ref > 0 ? std::sqrt(a.err / a.ref) : 0;
            l.evm_pct = 100.0 * evm;
            l.evm_db = 20.0 * std::log10(std::max(evm, 1e-6));
            l.tau = a.tau;
            l.cfo_res_hz = a.cfo_res_hz;
            l.sc_snr_db.resize(SB_WIDTH);
            l.chan_db.resize(SB_WIDTH);
            double cmean = 0;
            for (int i = 0; i < SB_WIDTH; i++)
                cmean += a.chan[i];
            cmean = std::max(cmean / SB_WIDTH, 1e-30);
            for (int i = 0; i < SB_WIDTH; i++) {
                const double snr = a.sc_err[i] > 0 ? a.sc_ref[i] / a.sc_err[i] : 1e6;
                l.sc_snr_db[i] = (float)(10.0 * std::log10(std::max(snr, 1e-6)));
                l.chan_db[i] = (float)(10.0 * std::log10(std::max(a.chan[i] / cmean, 1e-9)));
            }
            // oldest to newest
            const size_t m = a.pts.size();
            l.points.reserve(m);
            const size_t start = m < (size_t)std::max(1, cfg.stats_points) ? 0 : a.pts_next;
            for (size_t k = 0; k < m; k++)
                l.points.push_back(a.pts[(start + k) % m]);
            out.links.push_back(std::move(l));
        }
        for (auto& a : lacc) {
            link_acc fresh;
            if (a.frames == 0) { // not heard for a whole report: start the picture over
                a = std::move(fresh);
                continue;
            }
            fresh.pts.swap(a.pts); // the ring outlives the report
            fresh.pts_next = a.pts_next;
            fresh.pts_qm = a.pts_qm;
            fresh.pts_mcs = a.pts_mcs;
            fresh.pts_data = a.pts_data;
            fresh.pts_age = a.pts_age < (1 << 20) ? a.pts_age + 1 : a.pts_age;
            a = std::move(fresh);
        }
        std::fill(psd_acc.begin(), psd_acc.end(), 0.0);
        psd_frames = 0;
        stats_frames = 0;
        return out;
    }

    void process_frame()
    {
        stat.frames_rx++;
        const int64_t f = rx_frame;
        if (cfg.rx_stats) {
            stats_frames++;
            for (int s = 1; s < N_SYM; s++) {
                const cf* g = &grid[(size_t)s * FFT];
                for (int b = 0; b < FFT; b++)
                    psd_acc[(size_t)b] += std::norm(g[b]);
            }
            psd_frames += N_SYM - 1; // counts symbols: the spectrum is a per-symbol average
        }
        chan_est est[MAX_STATIONS];
        for (int sb = 0; sb < MAX_STATIONS; sb++)
            est[sb] = estimate(sb);
        std::vector<cf> y;
        std::vector<float> snr, llr;

        // ---- decode the other stations' control words
        for (int sb = 0; sb < MAX_STATIONS; sb++) {
            if (sb == me || !est[sb].present || est[sb].sinr_db < cfg.ctrl_min_sinr_db)
                continue;
            equalize(sb, est[sb], 0, N_CTRL_RE, y, snr);
            llr.resize(CTRL_CODED_BITS);
            nr_qam_llr(y.data(), snr.data(), N_CTRL_RE, 2, llr.data());
            std::vector<uint8_t> bits;
            const bool ok = nr_tb_decode(llr.data(), ctrl_params, ctrl_cinit(sb), 25, bits);
            if (!ok) {
                stat.ctrl_fail++;
                continue;
            }
            uint32_t v = 0;
            for (int b = 0; b < CTRL_BITS; b++)
                v = (v << 1) | bits[b];
            const control_word cw = unpack_control(v);
            const bool mcs_ok = cw.mcs < nr_mcs_count() || cw.mcs == MCS_NONE;
            if (cw.src != sb || !mcs_ok || cw.coord != coord_id) {
                stat.ctrl_fail++;
                continue;
            }
            stat.ctrl_ok++;
            last_heard[sb] = f;
            sinr_last[sb] = est[sb].sinr_db;
            // a coordinator's mode bit is the network's mode; anyone else's is a request
            if (sb != coord_id)
                hd_asked[sb] = cw.mode ? f : -1;

            if (state == st::synced && sb == coord_id) {
                coord_ctrl_miss = -1; // incremented to 0 below
                hd = cw.mode != 0;
                coord_active_mask = cw.active_mask;
                const int expect = (int)(f & 1023);
                if (!rx_frame_known) {
                    rx_frame = (f & ~int64_t(1023)) | cw.frame_no;
                    rx_frame_known = true;
                    start_tx_synced();
                } else if (cw.frame_no != expect) {
                    int diff = (cw.frame_no - expect) & 1023;
                    if (diff >= 512)
                        diff -= 1024;
                    log("frame number jump %d -> %d", expect, cw.frame_no);
                    rx_frame += diff;
                    reschedule_tx();
                }
            }

            rx_ctrl_info info;
            info.src = sb;
            info.frame_no = cw.frame_no;
            info.mcs = cw.mcs;
            info.dest_mask = cw.dest_mask;
            info.mode = cw.mode;
            info.coord = cw.coord;
            info.active_mask = cw.active_mask;
            info.sinr_db = est[sb].sinr_db;
            info.tau = est[sb].tau;
            info.cfo_res_hz = est[sb].omega / TWO_PI * cfg.fs / SYM_LEN;
            info.rx_time = std::llround(rx_start);
            out_ctrl.push_back(info);

            const bool has_data = cw.mcs < nr_mcs_count();
            if (cfg.rx_stats && !has_data)
                stats_add(sb, est[sb], y, 0, N_CTRL_RE, 2, MCS_NONE); // y holds the control REs
            if (cfg.rx_stats && has_data && !((cw.dest_mask >> me) & 1)) {
                equalize(sb, est[sb], N_CTRL_RE, N_DATA_RE, y, snr);
                stats_add(sb, est[sb], y, N_CTRL_RE, N_DATA_RE, nr_mcs(cw.mcs).qm, cw.mcs);
            }
            if (has_data && (cw.dest_mask >> me) & 1) {
                const int qm = nr_mcs(cw.mcs).qm;
                rx_tb_job job;
                job.src = sb;
                job.frame_no = cw.frame_no;
                job.mcs = cw.mcs;
                job.dest_mask = cw.dest_mask;
                job.tbs = data_tbs[cw.mcs];
                job.c_init = data_cinit(sb, cw.frame_no);
                job.sinr_db = est[sb].sinr_db;
                job.rx_time = info.rx_time;
                equalize(sb, est[sb], N_CTRL_RE, N_DATA_RE, y, snr);
                if (cfg.rx_stats)
                    stats_add(sb, est[sb], y, N_CTRL_RE, N_DATA_RE, qm, cw.mcs);
                job.llr.resize((size_t)N_DATA_RE * qm);
                nr_qam_llr(y.data(), snr.data(), N_DATA_RE, qm, job.llr.data());
                out_jobs.push_back(std::move(job));
                stat.jobs++;
            }
        }

        if (state == st::synced && ++coord_ctrl_miss >= CTRL_LOST_FRAMES) {
            log("coordinator's control unreadable for %d frames", coord_ctrl_miss);
            lose_sync();
            return;
        }

        // ---- frequency tracking from the coordinator
        if (debug && (f % 50) < 5) {
            char b[512];
            int o = std::snprintf(b, sizeof b, "f=%lld cfo=%.1f rho=%.2f", (long long)f, cfo,
                                  state == st::synced ? track_rho : 0.0);
            for (int sb = 0; sb < MAX_STATIONS; sb++)
                o += std::snprintf(b + o, sizeof b - o, " | sb%d %s sinr %.1f tau %.2f om %.4f",
                                   sb, est[sb].present ? "P" : "-", est[sb].sinr_db, est[sb].tau, est[sb].omega);
            log("%s", b);
        }
        if (state == st::synced) {
            const chan_est& ec = est[coord_id];
            // The pilot phase step over 6 symbols aliases every fs/960 = 2 kHz; the
            // sync symbol's repeated halves cover +-15 kHz. When the two agree on a
            // whole number of alias steps, the pilot loop sits on an alias: step back.
            // Smaller disagreements are measurement noise and are left alone.
            constexpr double ALIAS_HZ = FS / (SYM_LEN * PILOT_STEP);
            if (sync_valid)
                sync_cfo_avg += 0.1 * (sync_cfo_res - sync_cfo_avg);
            const double k_alias = std::round(sync_cfo_avg / ALIAS_HZ);
            if (k_alias != 0 && std::fabs(sync_cfo_avg - k_alias * ALIAS_HZ) < 0.25 * ALIAS_HZ) {
                log("frequency loop on an alias (%.0f Hz off), stepping %+.0f Hz", sync_cfo_avg,
                    k_alias * ALIAS_HZ);
                cfo += k_alias * ALIAS_HZ;
                sync_cfo_avg = 0;
            } else if (ec.present && ec.sinr_db > 6.0) {
                cfo += 0.5 * ec.omega / TWO_PI * cfg.fs / SYM_LEN;
            } else if (sync_valid) {
                cfo += 0.2 * sync_cfo_res;
            }
            frame_len = FRAME_LEN * (1.0 - cfo / cfg.fc) + drift_int;
        }

        // ---- own echo: keep our transmissions aligned
        const tx_rec& rec = tx_frames[f & 255];
        // A follower aligns its echo to the coordinator's timing. With the
        // coordinator missing this frame (our own half-duplex turn, a listen gap, a
        // fade, or hidden under our own misaligned echo) we check the echo against
        // the coordinator's last good timing instead, and leave the fine loop alone.
        const bool coord_ok =
            state != st::synced || (sync_valid && est[coord_id].present && est[coord_id].sinr_db > 0);
        if (state == st::synced && coord_ok) {
            coord_tau_ref = est[coord_id].tau;
            coord_tau_ok = true;
        }
        const bool echo_found = est[me].present && est[me].sinr_db > ECHO_FOUND_DB;
        // Our echo missing while we transmit means the loop delay jumped (samples lost
        // between the host and the radio, e.g. a buffer overflow): measure it again.
        if (D_known && rec.frame == f && rec.subband && !echo_found) {
            if (++echo_missing >= ECHO_LOST_FRAMES) {
                log("own echo lost for %d frames, measuring the loop delay again", echo_missing);
                remeasure_delay();
            }
        } else if (echo_found) {
            echo_missing = 0;
        }
        const bool have_target = state != st::synced || coord_ok || coord_tau_ok;
        if (D_known && rec.frame == f && rec.subband && echo_found && have_target) {
            double target = cfg.fft_backoff;
            if (state == st::synced)
                target = coord_ok ? est[coord_id].tau : coord_tau_ref;
            const double err = est[me].tau - target;
            if (std::fabs(err) > CP / 2) {
                if (++echo_bad >= 8) {
                    log("own echo is %.1f samples off, measuring the loop delay again", err);
                    remeasure_delay();
                }
            } else if (coord_ok) {
                echo_bad = 0;
                echo_acc += err;
                if (++echo_cnt >= ECHO_AVG) {
                    const double avg = echo_acc / echo_cnt;
                    echo_err_last = avg;
                    echo_acc = 0;
                    echo_cnt = 0;
                    if (std::fabs(avg) >= 0.8) {
                        const int step = (int)std::lround(avg);
                        D += step;
                        log("own echo %.2f samples late, loop delay now %d", avg, D);
                        if (state == st::synced)
                            reschedule_tx();
                    }
                }
            } else {
                echo_bad = 0;
            }
        }
        sinr_last[me] = est[me].sinr_db;
    }

    // Forget the loop delay and measure it again. A follower sends quiet pilots
    // (cal_tx_db) until the new delay is known, so a stale delay never puts its
    // sub-band on top of someone else's timing.
    void remeasure_delay()
    {
        echo_missing = 0;
        echo_bad = 0;
        D_known = false;
        cal_fail = 0;
        cal_next = n_abs + 1;
        echo_acc = 0;
        echo_cnt = 0;
        slip_seg = NEVER;
        stat.echo_remeasures++;
    }

    void slip_reported(const std::string& side)
    {
        stat.radio_slips++;
        const char* what = side == "tx" ? "a TX underflow" : side == "rx" ? "an RX overflow"
                                                                       : "lost samples";
        if (!enabled || state == st::off || state == st::acquire || !tx_on) {
            log("radio reported %s", what);
            return;
        }
        // Received samples were lost: a follower's frame timing moved by the same
        // amount, far beyond what tracking corrects. Find the coordinator again
        // straight away (it takes a few frames) and measure the loop delay after.
        if (side == "rx" && state == st::synced) {
            log("radio reported %s, finding the coordinator's timing and the loop delay again",
                what);
            remeasure_delay();
            stat.sync_losses++;
            start_acquire();
            return;
        }
        // Samples sent from now on, and their echoes, are past the slip (two frames of
        // margin cover the time the report took to reach us). Keep sending as before
        // for one calibration segment, so the measurement has a strong, unique signal
        // to find, then go quiet and measure the loop delay on that segment.
        const int64_t s0 = n_abs + 2 * FRAME_LEN;
        if (D_known) {
            if (slip_seg == NEVER)
                log("radio reported %s, measuring the loop delay again", what);
            slip_seg = s0;
        } else {
            log("radio reported %s while measuring the loop delay, starting over", what);
            cal_fail = 0;
            cal_next = s0 + CAL_SEG + cfg.max_echo_delay + 1;
        }
    }

    void slip_segment_sent()
    {
        const int64_t s0 = slip_seg;
        remeasure_delay();
        cal_next = s0 + CAL_SEG + cfg.max_echo_delay + 1;
    }

    // ------------------------------------------------------------ TX frames
    int64_t compute_tx_start(int64_t f) const
    {
        if (state == st::coord)
            return coord_t0 + f * FRAME_LEN;
        const double pred = rx_start + (double)(f - rx_frame) * frame_len;
        return std::llround(pred) - (D_known ? D : 0);
    }

    void schedule_from(int64_t f)
    {
        for (int k = 0; k < 400; k++, f++) {
            const int64_t s = compute_tx_start(f);
            if (s >= tx_last_end - 4 && s >= n_abs + 16) {
                tx_next_frame = f;
                tx_next_start = s;
                return;
            }
        }
        tx_next_start = NEVER;
        log("could not schedule a transmit frame");
    }

    void reschedule_tx()
    {
        if (tx_on)
            schedule_from(tx_next_frame);
    }

    void start_tx_synced()
    {
        tx_on = true;
        tx_last_end = 0;
        schedule_from(rx_frame + 1);
        tx_first_active = tx_next_start;
        if (!D_known)
            cal_next = tx_first_active + CAL_SEG + cfg.max_echo_delay + 64;
        log("frame numbers known (frame %d), transmitting", (int)(rx_frame & 1023));
    }

    void gen_tx()
    {
        const int64_t f = tx_next_frame;
        const int64_t start = tx_next_start;
        const int fn = (int)(f & 1023);
        const bool coord = state == st::coord;
        // A gap that went by while the loop delay was being measured was not used:
        // listen again soon, or this coordinator would never hear another network.
        if (coord && gap_frame >= 0 && f >= gap_frame + GAP_FRAMES)
            gap_frame = f + GAP_FIRST_MIN + (int64_t)(next_rand() % GAP_FIRST_SPAN);
        if (coord && D_known && in_gap(f)) {
            silent_frame(f, start);
            return;
        }
        if (coord) {
            const bool want = network_half_duplex();
            if (want != hd)
                log("network switched to %s duplex", want ? "half" : "full");
            hd = want;
        }
        const bool allowed = data_allowed(f);
        // While the loop delay is unknown we keep sending pilots so it can be measured.
        const bool send_sb = allowed || !D_known;
        // A non-coordinator whose loop delay is unknown is not aligned yet: it sends
        // its pilots and control at low power so it does not disturb the others.
        const bool calibrating = !D_known && !coord;
        const float sb_amp = calibrating ? (float)std::pow(10.0, cfg.cal_tx_db / 20.0) * RE_AMP
                                         : RE_AMP;

        tx_tb tb;
        bool have_tb = false;
        if (send_sb && allowed && !calibrating && !txq.empty()) {
            tb = std::move(txq.front());
            txq.pop_front();
            have_tb = true;
        }

        std::vector<cf> ctrl_syms(N_CTRL_RE), data_syms(N_DATA_RE);
        if (send_sb) {
            control_word cw;
            cw.src = me;
            cw.frame_no = fn;
            cw.mcs = have_tb ? tb.mcs : MCS_NONE;
            cw.dest_mask = have_tb ? tb.dest_mask : 0;
            // coordinator: the network's mode; others: whether they ask for half duplex
            cw.mode = (coord ? hd : cfg.half_duplex) ? 1 : 0;
            cw.coord = coord_id;
            cw.active_mask = my_active_mask();
            const uint32_t v = pack_control(cw);
            std::vector<uint8_t> bits(CTRL_BITS);
            for (int b = 0; b < CTRL_BITS; b++)
                bits[b] = (v >> (CTRL_BITS - 1 - b)) & 1;
            auto coded = nr_tb_encode(bits, ctrl_params, ctrl_cinit(me));
            nr_qam_map(coded.data(), N_CTRL_RE, 2, ctrl_syms.data());
            if (have_tb) {
                const int qm = nr_mcs(tb.mcs).qm;
                auto pbits = bytes_to_bits(tb.payload);
                auto dcoded = nr_tb_encode(pbits, data_params[tb.mcs], data_cinit(me, fn));
                nr_qam_map(dcoded.data(), N_DATA_RE, qm, data_syms.data());
                stat.tb_sent++;
            } else {
                std::vector<uint8_t> fb(2 * N_DATA_RE);
                nr_gold_sequence(filler_cinit(me, fn), 2 * N_DATA_RE, fb.data());
                nr_qam_map(fb.data(), N_DATA_RE, 2, data_syms.data());
            }
        }

        std::fill(tx_buf.begin(), tx_buf.end(), cf(0, 0));
        cf sym[FFT];
        const auto& dsyms = data_symbols();
        int ds = 0;
        for (int s = 0; s < N_SYM; s++) {
            std::fill(sym, sym + FFT, cf(0, 0));
            bool any = false;
            if (s == 0) {
                if (coord) {
                    const auto& sb = sync_bins(me);
                    for (int b = 0; b < FFT; b++)
                        sym[b] = SYNC_RE_AMP * sb[b];
                    any = true;
                }
            } else if (send_sb) {
                const subband_fit& fit = fits[me];
                if (is_pilot_symbol(s)) {
                    for (int i = 0; i < SB_WIDTH; i++)
                        sym[fit.bin[i]] = sb_amp * pilot(me, s, i);
                } else {
                    for (int i = 0; i < SB_WIDTH; i++) {
                        const int re = ds * SB_WIDTH + i;
                        const cf v = re < N_CTRL_RE ? ctrl_syms[re] : data_syms[re - N_CTRL_RE];
                        sym[fit.bin[i]] = sb_amp * v;
                    }
                }
                any = true;
            }
            if (s > 0 && !is_pilot_symbol(s))
                ds++;
            if (!any)
                continue;
            fft128.inverse(sym);
            cf* out = tx_buf.data() + (size_t)s * SYM_LEN;
            for (int m = 0; m < CP; m++)
                out[m] = sym[FFT - CP + m];
            for (int m = 0; m < FFT; m++)
                out[CP + m] = sym[m];
        }
        (void)dsyms;
        // frequency pre-compensation towards the coordinator's carrier
        if (!coord && cfo != 0.0) {
            const double step = TWO_PI * cfo / cfg.fs;
            const cf rs((float)std::cos(step), (float)std::sin(step));
            cf rot(1, 0);
            for (int m = 0; m < FRAME_LEN; m++) {
                tx_buf[m] = cmul(tx_buf[m], rot);
                rot = cmul(rot, rs);
                if ((m & 1023) == 1023) {
                    const double ph = step * (m + 1);
                    rot = cf((float)std::cos(ph), (float)std::sin(ph));
                }
            }
        }
        for (int m = 0; m < FRAME_LEN; m++)
            txf_ring[(start + m) & TXF_MASK] += tx_buf[m];

        tx_frames[f & 255] = { f, send_sb };
        tx_last_end = start + FRAME_LEN;
        stat.frames_tx++;

        tx_tick tick;
        tick.frame_no = fn;
        tick.data_sent = have_tb;
        tick.tb_id = have_tb ? tb.id : 0;
        tick.next_allowed = data_allowed(f + 1);
        tick.allowed_mask = allowed_ahead(f);
        tick.queue_len = (int)txq.size();
        tick.tx_time = start;
        out_ticks.push_back(tick);

        schedule_from(f + 1);
    }

    // A coordinator's listen gap: send nothing, and search the matching receive
    // window (where our own echo would have been) for other coordinators.
    void silent_frame(int64_t f, int64_t start)
    {
        if (f == gap_frame) {
            listen_from = coord_t0 + f * FRAME_LEN + D;
            listen_to = listen_from + (int64_t)GAP_FRAMES * FRAME_LEN;
            if (debug)
                log("listen gap, frames %lld to %lld", (long long)f, (long long)(f + GAP_FRAMES - 1));
        }
        if (f == gap_frame + GAP_FRAMES - 1)
            gap_frame = f + 1 + GAP_MIN + (int64_t)(next_rand() % GAP_SPAN);
        tx_frames[f & 255] = { f, false };
        tx_last_end = start + FRAME_LEN;
        tx_tick tick;
        tick.frame_no = (int)(f & 1023);
        tick.data_sent = false;
        tick.tb_id = 0;
        tick.next_allowed = !in_gap(f + 1) && data_allowed(f + 1);
        tick.allowed_mask = allowed_ahead(f);
        tick.queue_len = (int)txq.size();
        tick.tx_time = start;
        out_ticks.push_back(tick);
        schedule_from(f + 1);
    }

    // ------------------------------------------------------ loop delay
    void calibrate()
    {
        const int64_t span = CAL_SEG + (int64_t)cfg.max_echo_delay;
        if (tx_first_active < 0 || n_abs - span - 1 < tx_first_active) {
            cal_next = (tx_first_active < 0 ? n_abs : tx_first_active) + span + 1;
            return;
        }
        const int64_t t0 = n_abs - span - 1;
        int M = 1;
        while (M < span)
            M <<= 1;
        std::vector<cf> x(M, cf(0, 0)), yv(M, cf(0, 0));
        double ex = 0;
        for (int m = 0; m < CAL_SEG; m++) {
            x[m] = txh(t0 + m);
            ex += std::norm(x[m]);
        }
        // The receive window must be alive throughout: a stretch of exact zeros means
        // the radio was off or deaf, and the echo of our segment may be missing.
        constexpr int BLK = 4096;
        double blk_e = 0, blk_min = std::numeric_limits<double>::max(), tot_e = 0;
        int nblk = 0;
        for (int64_t m = 0; m < span; m++) {
            yv[m] = rx(t0 + m);
            blk_e += std::norm(yv[m]);
            if ((m + 1) % BLK == 0 || m + 1 == span) {
                blk_min = std::min(blk_min, blk_e);
                tot_e += blk_e;
                blk_e = 0;
                nblk++;
            }
        }
        if (ex <= 0) {
            cal_next = n_abs + 2 * FRAME_LEN;
            return;
        }
        if (nblk == 0 || blk_min <= 1e-6 * tot_e / nblk) {
            cal_next = n_abs + 5 * FRAME_LEN;
            return;
        }
        detail::fft_radix2 big(M);
        big.forward(x.data());
        big.forward(yv.data());
        for (int m = 0; m < M; m++)
            yv[m] = cmulc(yv[m], x[m]);
        big.inverse(yv.data());
        double best = 0, sum = 0;
        int best_d = 0;
        for (int dd = 0; dd <= cfg.max_echo_delay; dd++) {
            const double p = std::norm(yv[dd]);
            sum += p;
            if (p > best) {
                best = p;
                best_d = dd;
            }
        }
        const double mean = sum / (cfg.max_echo_delay + 1);
        const double ratio = best / std::max(mean, 1e-30);
        // Pilots and the sync symbol repeat every frame, so a segment whose echo is
        // missing still matches the echoes of other frames a whole number of frames
        // away. The true echo matches the data too and stands well above those repeats.
        double repeat = 0;
        for (int k = -12; k <= 12; k++) {
            if (k == 0)
                continue;
            const int64_t dd = (int64_t)best_d + (int64_t)k * FRAME_LEN;
            for (int64_t e = dd - 3; e <= dd + 3; e++)
                if (e >= 0 && e <= cfg.max_echo_delay)
                    repeat = std::max(repeat, (double)std::norm(yv[e]));
        }
        const bool unique = best > 6.0 * repeat;
        if (ratio > 40.0 && !unique) {
            cal_fail++;
            log("own echo ambiguous (peak only %.1f dB above its frame repeats), retrying",
                10.0 * std::log10(best / std::max(repeat, 1e-30)));
            cal_next = n_abs + 5 * FRAME_LEN;
            return;
        }
        if (ratio > 40.0) {
            D = best_d;
            D_known = true;
            cal_fail = 0;
            log("loop delay measured: %d samples (%.2f ms), peak/mean %.0f", D, D / cfg.fs * 1e3, ratio);
            if (state == st::coord)
                init_coord_rx();
            else
                reschedule_tx();
        } else {
            cal_fail++;
            log("own echo not found (peak/mean %.1f), retrying", ratio);
            if (cfg.echo_delay >= 0 && cal_fail >= 3) {
                D = cfg.echo_delay;
                D_known = true;
                if (state == st::coord)
                    init_coord_rx();
                else
                    reschedule_tx();
            } else {
                cal_next = n_abs + 5 * FRAME_LEN;
            }
        }
    }

    // ------------------------------------------------------------ driver
    int64_t compute_next_event() const
    {
        int64_t e = NEVER;
        if (state == st::acquire)
            e = std::min(e, acq_deadline);
        if (fine_pending)
            e = std::min(e, fine_at);
        if (confirm_pending)
            e = std::min(e, confirm_at);
        if (rx_active())
            e = std::min(e, sym_ready_at());
        if (tx_on && tx_next_start != NEVER)
            e = std::min(e, tx_next_start - GEN_LEAD);
        if (tx_on && !D_known)
            e = std::min(e, cal_next);
        if (slip_seg != NEVER)
            e = std::min(e, slip_seg + CAL_SEG);
        if (state == st::coord && listen_from != NEVER)
            e = std::min(e, sc_on ? listen_to : listen_from);
        return e;
    }

    void handle_events()
    {
        for (int guard = 0; guard < 10000; guard++) {
            bool did = false;
            if (state == st::acquire && n_abs >= acq_deadline) {
                become_coordinator();
                did = true;
            }
            if (fine_pending && n_abs >= fine_at) {
                fine_search();
                did = true;
            }
            if (confirm_pending && n_abs >= confirm_at) {
                confirm();
                did = true;
            }
            if (rx_active() && n_abs >= sym_ready_at()) {
                process_symbol();
                did = true;
            }
            if (tx_on && tx_next_start != NEVER && n_abs >= tx_next_start - GEN_LEAD) {
                gen_tx();
                did = true;
            }
            if (slip_seg != NEVER && n_abs >= slip_seg + CAL_SEG) {
                slip_segment_sent();
                did = true;
            }
            if (tx_on && !D_known && n_abs >= cal_next) {
                calibrate();
                did = true;
            }
            if (state == st::coord && listen_from != NEVER) {
                if (!sc_on && n_abs >= listen_from && n_abs < listen_to) {
                    reset_sc();
                    sc_from = listen_from;
                    sc_on = true;
                    did = true;
                } else if (n_abs >= listen_to) {
                    sc_on = false;
                    plat = false;
                    listen_from = listen_to = NEVER;
                    did = true;
                }
            }
            if (!did)
                break;
        }
        next_event = compute_next_event();
    }

    //! Received sample i with the image of our own echo removed.
    cf cancel_image(int64_t i, cf r)
    {
        constexpr int T = echo_image_canceller::TAPS, H = echo_image_canceller::HALF;
        if (!cfg.image_cancel || !D_known || D < H + 1) {
            if (wl_D != -1) {
                wl.reset();
                wl_D = -1;
            }
            return r;
        }
        if (wl_D != D) {
            wl.reset();
            wl_D = D;
            wl_next_solve = i + FRAME_LEN;
        }
        cf v[T];
        const int64_t m0 = i - D - H;
        for (int j = 0; j < T; j++)
            v[j] = txh(m0 + j);
        r = wl.process(r, v, (i % echo_image_canceller::DECIM) == 0);
        if (i >= wl_next_solve) {
            wl.solve(0.85);
            wl_next_solve = i + FRAME_LEN;
        }
        return r;
    }

    void work(const cf* in, cf* out, int n)
    {
        for (int k = 0; k < n; k++) {
            const int64_t i = n_abs;
            rx_ring[i & ring_mask] = enabled ? cancel_image(i, in[k]) : cf(0, 0);
            cf t = txf_ring[i & TXF_MASK];
            txf_ring[i & TXF_MASK] = cf(0, 0);
            if (!enabled)
                t = cf(0, 0);
            out[k] = t;
            txh_ring[i & ring_mask] = t;
            n_abs++;
            if (!enabled)
                continue;
            if (sc_on)
                sc_update();
            if (n_abs >= next_event)
                handle_events();
        }
    }

    phy_status get_status() const
    {
        phy_status s = stat;
        switch (state) {
        case st::off:
            s.state = "off";
            break;
        case st::acquire:
            s.state = "acquire";
            break;
        case st::coord:
            s.state = "coordinator";
            break;
        case st::synced:
            s.state = "synced";
            break;
        }
        if (!enabled)
            s.state = "off";
        s.coord_id = coord_id;
        s.frame_no = rx_frame_known ? (int)(rx_frame & 1023) : -1;
        s.cfo_hz = cfo;
        s.echo_delay = D_known ? D : -1;
        s.image_db = wl.valid ? wl.image_db : -99;
        s.echo_error = echo_err_last;
        s.tx_on = tx_on;
        s.half_duplex = hd;
        s.active_mask = my_active_mask();
        s.sinr_db.assign(sinr_last.begin(), sinr_last.end());
        s.frames_since.resize(MAX_STATIONS);
        for (int j = 0; j < MAX_STATIONS; j++)
            s.frames_since[j] = last_heard[j] < 0 ? -1 : (int)(rx_frame - last_heard[j]);
        s.samples = (uint64_t)n_abs;
        return s;
    }
};

phy_core::phy_core(const phy_config& cfg) : d(new impl(cfg)) {}
phy_core::~phy_core() = default;

void phy_core::work(const std::complex<float>* rx, std::complex<float>* tx, int n)
{
    d->work(rx, tx, n);
}

bool phy_core::push_tx_tb(const tx_tb& tb)
{
    if (tb.mcs < 0 || tb.mcs >= nr_mcs_count())
        return false;
    if ((int)tb.payload.size() * 8 != d->data_tbs[tb.mcs])
        return false;
    if ((int)d->txq.size() >= d->cfg.max_tx_queue)
        return false;
    tx_tb c = tb;
    c.dest_mask &= BROADCAST & ~(1 << d->me);
    d->txq.push_back(std::move(c));
    return true;
}

std::vector<rx_ctrl_info> phy_core::take_ctrl()
{
    std::vector<rx_ctrl_info> v;
    v.swap(d->out_ctrl);
    return v;
}
std::vector<rx_tb_job> phy_core::take_jobs()
{
    std::vector<rx_tb_job> v;
    v.swap(d->out_jobs);
    return v;
}
std::vector<tx_tick> phy_core::take_ticks()
{
    std::vector<tx_tick> v;
    v.swap(d->out_ticks);
    return v;
}
std::vector<std::string> phy_core::take_log()
{
    std::vector<std::string> v;
    v.swap(d->out_log);
    return v;
}
phy_status phy_core::status() const { return d->get_status(); }
phy_rx_stats phy_core::take_rx_stats() { return d->take_stats(); }

void phy_core::set_enabled(bool on)
{
    if (on == d->enabled)
        return;
    d->enabled = on;
    if (!on) {
        d->clear_tx_future();
        d->state = impl::st::off;
        d->sc_on = false;
        d->next_event = NEVER;
        d->txq.clear();
        d->log("radio off");
    } else {
        d->log("radio on");
        d->start_acquire();
        d->next_event = d->compute_next_event();
    }
}

void phy_core::set_half_duplex(bool hd)
{
    // a coordinator applies it from its next frame, anyone else asks the coordinator
    d->cfg.half_duplex = hd;
}

void phy_core::report_slip(const std::string& side)
{
    d->slip_reported(side);
    d->next_event = d->compute_next_event();
}

} // namespace ofdma_mesh
} // namespace gr
