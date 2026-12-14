/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <gnuradio/ofdma_mesh/qam.h>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {

namespace {

// Per-axis Gray PAM for m = 1..4 bits per axis (TS 38.211 5.1.3 to 5.1.5).
// Axis code bit k (k = 0 is the sign bit) is (code >> (m - 1 - k)) & 1; it carries
// b_{2k} on the I axis and b_{2k+1} on the Q axis.
struct pam_table {
    int m = 1;
    float level[16];
    pam_table() = default;
    explicit pam_table(int m_) : m(m_)
    {
        const float norms[5] = { 1.f, 2.f, 10.f, 42.f, 170.f };
        const float scale = 1.0f / std::sqrt(norms[m]);
        for (int code = 0; code < (1 << m); code++) {
            auto bit = [&](int k) { return (code >> (m - 1 - k)) & 1; };
            float w = 1.0f - 2.0f * bit(m - 1);
            for (int k = m - 2; k >= 0; k--)
                w = (1.0f - 2.0f * bit(k)) * ((float)(1 << (m - 1 - k)) - w);
            level[code] = w * scale;
        }
    }
};

const pam_table& table_for(int qm)
{
    static const pam_table t1(1), t2(2), t3(3), t4(4);
    switch (qm) {
    case 2:
        return t1;
    case 4:
        return t2;
    case 6:
        return t3;
    case 8:
        return t4;
    default:
        throw std::invalid_argument("qam: qm must be 2, 4, 6 or 8");
    }
}

// Max-log LLRs for one axis: out[k] for axis bit k, scaled by `scale`.
inline void axis_llr(const pam_table& t, float y, float scale, float* out)
{
    const int m = t.m;
    const int nlev = 1 << m;
    float d0[4], d1[4];
    for (int k = 0; k < m; k++) {
        d0[k] = std::numeric_limits<float>::max();
        d1[k] = std::numeric_limits<float>::max();
    }
    for (int code = 0; code < nlev; code++) {
        const float e = y - t.level[code];
        const float d = e * e;
        for (int k = 0; k < m; k++) {
            if ((code >> (m - 1 - k)) & 1) {
                if (d < d1[k])
                    d1[k] = d;
            } else {
                if (d < d0[k])
                    d0[k] = d;
            }
        }
    }
    for (int k = 0; k < m; k++)
        out[k] = scale * (d1[k] - d0[k]);
}

} // namespace

void nr_qam_map(const uint8_t* bits, int n_sym, int qm, std::complex<float>* out)
{
    const pam_table& t = table_for(qm);
    const int m = t.m;
    for (int s = 0; s < n_sym; s++) {
        const uint8_t* b = bits + (size_t)s * qm;
        int ci = 0, cq = 0;
        for (int k = 0; k < m; k++) {
            ci = (ci << 1) | (b[2 * k] & 1);
            cq = (cq << 1) | (b[2 * k + 1] & 1);
        }
        out[s] = std::complex<float>(t.level[ci], t.level[cq]);
    }
}

void nr_qam_llr(
    const std::complex<float>* y, const float* snr, int n_sym, int qm, float* llr)
{
    const pam_table& t = table_for(qm);
    const int m = t.m;
    float li[4], lq[4];
    for (int s = 0; s < n_sym; s++) {
        // Complex noise variance sigma^2 splits evenly over I and Q:
        // LLR = (d1^2 - d0^2) / sigma^2 per axis, with sigma^2 = 1/snr after equalization.
        const float scale = snr[s];
        axis_llr(t, y[s].real(), scale, li);
        axis_llr(t, y[s].imag(), scale, lq);
        float* o = llr + (size_t)s * qm;
        for (int k = 0; k < m; k++) {
            o[2 * k] = li[k];
            o[2 * k + 1] = lq[k];
        }
    }
}

} // namespace ofdma_mesh
} // namespace gr
