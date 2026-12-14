/* -*- c++ -*- */
/*
 * Small self-contained radix-2 FFT (internal).
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_FFT_H
#define INCLUDED_OFDMA_MESH_FFT_H

#include <complex>
#include <cstdint>
#include <vector>

namespace gr {
namespace ofdma_mesh {
namespace detail {

class fft_radix2
{
public:
    explicit fft_radix2(int n);
    int size() const { return d_n; }
    //! In place, X[k] = sum x[n] exp(-j 2 pi k n / N), unnormalized.
    void forward(std::complex<float>* x) const { transform(x, false); }
    //! In place, x[n] = sum X[k] exp(+j 2 pi k n / N), unnormalized.
    void inverse(std::complex<float>* x) const { transform(x, true); }

private:
    void transform(std::complex<float>* x, bool inv) const;
    int d_n;
    int d_log2;
    std::vector<uint32_t> d_rev;
    std::vector<std::complex<float>> d_tw; // exp(-j 2 pi k / N), k < N/2
};

inline std::complex<float> cmul(std::complex<float> a, std::complex<float> b)
{
    return { a.real() * b.real() - a.imag() * b.imag(),
             a.real() * b.imag() + a.imag() * b.real() };
}
//! a * conj(b)
inline std::complex<float> cmulc(std::complex<float> a, std::complex<float> b)
{
    return { a.real() * b.real() + a.imag() * b.imag(),
             a.imag() * b.real() - a.real() * b.imag() };
}

} // namespace detail
} // namespace ofdma_mesh
} // namespace gr

#endif
