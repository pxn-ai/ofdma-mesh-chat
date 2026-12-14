/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "fft.h"
#include <cmath>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {
namespace detail {

fft_radix2::fft_radix2(int n) : d_n(n), d_log2(0)
{
    if (n < 2 || (n & (n - 1)))
        throw std::invalid_argument("fft_radix2: size must be a power of two");
    while ((1 << d_log2) < n)
        d_log2++;
    d_rev.resize(n);
    for (int i = 0; i < n; i++) {
        uint32_t r = 0;
        for (int b = 0; b < d_log2; b++)
            if (i & (1 << b))
                r |= 1u << (d_log2 - 1 - b);
        d_rev[i] = r;
    }
    d_tw.resize(n / 2);
    for (int k = 0; k < n / 2; k++) {
        const double a = -2.0 * M_PI * k / n;
        d_tw[k] = std::complex<float>((float)std::cos(a), (float)std::sin(a));
    }
}

void fft_radix2::transform(std::complex<float>* x, bool inv) const
{
    const int n = d_n;
    for (int i = 0; i < n; i++) {
        const uint32_t r = d_rev[i];
        if ((uint32_t)i < r)
            std::swap(x[i], x[r]);
    }
    for (int len = 2; len <= n; len <<= 1) {
        const int half = len >> 1;
        const int step = n / len;
        for (int i = 0; i < n; i += len) {
            for (int k = 0; k < half; k++) {
                std::complex<float> w = d_tw[k * step];
                if (inv)
                    w = std::conj(w);
                const std::complex<float> u = x[i + k];
                const std::complex<float> v = cmul(x[i + k + half], w);
                x[i + k] = u + v;
                x[i + k + half] = u - v;
            }
        }
    }
}

} // namespace detail
} // namespace ofdma_mesh
} // namespace gr
