/* -*- c++ -*- */
/*
 * Transport-block coding chain (TS 38.212 style).
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <gnuradio/ofdma_mesh/ldpc.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {

namespace {

uint32_t crc_generic(const uint8_t* bits, int n, uint32_t poly, int len)
{
    const uint32_t mask = (len == 32) ? 0xffffffffu : ((1u << len) - 1u);
    uint32_t crc = 0;
    for (int i = 0; i < n; i++) {
        const uint32_t msb = (crc >> (len - 1)) & 1u;
        crc = (crc << 1) & mask;
        if (msb ^ (bits[i] & 1u))
            crc ^= poly;
    }
    return crc & mask;
}

void append_crc(std::vector<uint8_t>& v, uint32_t crc, int len)
{
    for (int i = len - 1; i >= 0; i--)
        v.push_back((crc >> i) & 1u);
}

uint32_t read_crc(const uint8_t* bits, int len)
{
    uint32_t v = 0;
    for (int i = 0; i < len; i++)
        v = (v << 1) | (bits[i] & 1u);
    return v;
}

int rv_k0(int bg, int rv, int N, int Zc)
{
    const int ncb = N;
    if (bg == 1) {
        switch (rv) {
        case 1:
            return (17 * ncb / (66 * Zc)) * Zc;
        case 2:
            return (33 * ncb / (66 * Zc)) * Zc;
        case 3:
            return (56 * ncb / (66 * Zc)) * Zc;
        default:
            return 0;
        }
    }
    switch (rv) {
    case 1:
        return (13 * ncb / (50 * Zc)) * Zc;
    case 2:
        return (25 * ncb / (50 * Zc)) * Zc;
    case 3:
        return (43 * ncb / (50 * Zc)) * Zc;
    default:
        return 0;
    }
}

} // namespace

uint32_t nr_crc24a(const uint8_t* bits, int n) { return crc_generic(bits, n, 0x864CFBu, 24); }
uint32_t nr_crc24b(const uint8_t* bits, int n) { return crc_generic(bits, n, 0x800063u, 24); }
uint32_t nr_crc16(const uint8_t* bits, int n) { return crc_generic(bits, n, 0x1021u, 16); }

void nr_gold_sequence(uint32_t c_init, int len, uint8_t* out)
{
    const int Nc = 1600;
    const int total = Nc + len + 31;
    std::vector<uint8_t> x1(total, 0), x2(total, 0);
    x1[0] = 1;
    for (int i = 0; i < 31; i++)
        x2[i] = (c_init >> i) & 1u;
    for (int n = 0; n + 31 < total; n++) {
        x1[n + 31] = (x1[n + 3] + x1[n]) & 1u;
        x2[n + 31] = (x2[n + 3] + x2[n + 2] + x2[n + 1] + x2[n]) & 1u;
    }
    for (int n = 0; n < len; n++)
        out[n] = (x1[n + Nc] + x2[n + Nc]) & 1u;
}

std::vector<uint8_t> bytes_to_bits(const std::vector<uint8_t>& bytes)
{
    std::vector<uint8_t> bits(bytes.size() * 8);
    for (size_t i = 0; i < bytes.size(); i++)
        for (int b = 0; b < 8; b++)
            bits[i * 8 + b] = (bytes[i] >> (7 - b)) & 1u;
    return bits;
}

std::vector<uint8_t> bits_to_bytes(const std::vector<uint8_t>& bits)
{
    std::vector<uint8_t> bytes((bits.size() + 7) / 8, 0);
    for (size_t i = 0; i < bits.size(); i++)
        if (bits[i] & 1u)
            bytes[i / 8] |= (uint8_t)(1u << (7 - (i % 8)));
    return bytes;
}

tb_params nr_tb_params(int A, double R, int G, int Qm, int rv)
{
    tb_params p;
    p.A = A;
    p.G = G;
    p.Qm = Qm;
    p.rv = rv;
    if (A <= 0 || G <= 0 || Qm <= 0 || G % Qm != 0)
        return p;
    p.L = A > 3824 ? 24 : 16;
    const int B = A + p.L;
    if (A <= 292 || (A <= 3824 && R <= 0.67) || R <= 0.25)
        p.bg = 2;
    else
        p.bg = 1;
    const int Kcb = p.bg == 1 ? 8448 : 3840;
    int Bp;
    if (B <= Kcb) {
        p.Lcb = 0;
        p.C = 1;
        Bp = B;
    } else {
        p.Lcb = 24;
        p.C = (B + (Kcb - 24) - 1) / (Kcb - 24);
        Bp = B + p.C * 24;
    }
    if (Bp % p.C != 0)
        return p;
    p.Kprime = Bp / p.C;
    int Kb;
    if (p.bg == 1)
        Kb = 22;
    else if (B > 640)
        Kb = 10;
    else if (B > 560)
        Kb = 9;
    else if (B > 192)
        Kb = 8;
    else
        Kb = 6;
    p.Zc = nr_min_lifting(Kb, p.Kprime);
    if (p.Zc < 0)
        return p;
    p.K = (p.bg == 1 ? 22 : 10) * p.Zc;
    p.F = p.K - p.Kprime;
    p.N = (p.bg == 1 ? 66 : 50) * p.Zc;
    const int Gp = G / Qm;
    if (Gp < p.C)
        return p;
    const int gamma = Gp % p.C;
    p.E.resize(p.C);
    for (int r = 0; r < p.C; r++) {
        if (r <= p.C - gamma - 1)
            p.E[r] = Qm * (Gp / p.C);
        else
            p.E[r] = Qm * ((Gp + p.C - 1) / p.C);
    }
    p.valid = true;
    return p;
}

std::vector<uint8_t>
nr_tb_encode(const std::vector<uint8_t>& payload, const tb_params& p, uint32_t c_init)
{
    if (!p.valid)
        throw std::invalid_argument("nr_tb_encode: invalid parameters");
    if ((int)payload.size() != p.A)
        throw std::invalid_argument("nr_tb_encode: payload length must equal A");

    std::vector<uint8_t> b(payload);
    const uint32_t crc = p.L == 24 ? nr_crc24a(payload.data(), p.A) : nr_crc16(payload.data(), p.A);
    append_crc(b, crc, p.L);

    auto code = nr_ldpc_get(p.bg, p.Zc);
    const int Z = p.Zc;
    const int chunk = p.Kprime - p.Lcb;
    const int k0 = rv_k0(p.bg, p.rv, p.N, Z);
    const int fill_lo = p.Kprime - 2 * Z, fill_hi = p.K - 2 * Z; // filler range in d

    std::vector<uint8_t> out;
    out.reserve(p.G);
    std::vector<uint8_t> info(p.K), cw(code->n_full()), e;
    for (int r = 0; r < p.C; r++) {
        std::fill(info.begin(), info.end(), 0);
        std::copy(b.begin() + r * chunk, b.begin() + (r + 1) * chunk, info.begin());
        if (p.Lcb) {
            const uint32_t cbcrc = nr_crc24b(info.data(), chunk);
            for (int i = 0; i < 24; i++)
                info[chunk + i] = (cbcrc >> (23 - i)) & 1u;
        }
        code->encode(info.data(), cw.data());
        const uint8_t* d = cw.data() + 2 * Z;

        const int E = p.E[r];
        e.assign(E, 0);
        int k = 0, j = 0;
        while (k < E) {
            const int idx = (k0 + j) % p.N;
            if (!(idx >= fill_lo && idx < fill_hi))
                e[k++] = d[idx];
            j++;
        }
        const int rows = E / p.Qm;
        for (int jj = 0; jj < rows; jj++)
            for (int i = 0; i < p.Qm; i++)
                out.push_back(e[i * rows + jj]);
    }

    std::vector<uint8_t> c(p.G);
    nr_gold_sequence(c_init, p.G, c.data());
    for (int i = 0; i < p.G; i++)
        out[i] ^= c[i];
    return out;
}

bool nr_tb_decode(const float* llr,
                  const tb_params& p,
                  uint32_t c_init,
                  int max_iter,
                  std::vector<uint8_t>& payload,
                  int* iterations)
{
    if (!p.valid)
        return false;
    auto code = nr_ldpc_get(p.bg, p.Zc);
    const int Z = p.Zc;
    const int chunk = p.Kprime - p.Lcb;
    const int k0 = rv_k0(p.bg, p.rv, p.N, Z);
    const int fill_lo = p.Kprime - 2 * Z, fill_hi = p.K - 2 * Z;
    const float big = 1e4f;

    std::vector<uint8_t> c(p.G);
    nr_gold_sequence(c_init, p.G, c.data());

    std::vector<uint8_t> b;
    b.reserve(p.C * chunk);
    std::vector<float> e, dllr(p.N), full(code->n_full());
    std::vector<uint8_t> info(p.K);
    int offset = 0;
    int max_it = 0;
    bool all_ok = true;
    for (int r = 0; r < p.C; r++) {
        const int E = p.E[r];
        const int rows = E / p.Qm;
        e.assign(E, 0.0f);
        for (int jj = 0; jj < rows; jj++)
            for (int i = 0; i < p.Qm; i++) {
                const int g = offset + i + jj * p.Qm;
                const float v = c[g] ? -llr[g] : llr[g];
                e[i * rows + jj] = v;
            }
        offset += E;

        std::fill(dllr.begin(), dllr.end(), 0.0f);
        int k = 0, j = 0, max_idx = 0;
        while (k < E) {
            const int idx = (k0 + j) % p.N;
            if (!(idx >= fill_lo && idx < fill_hi)) {
                dllr[idx] += e[k++];
                max_idx = std::max(max_idx, idx);
            }
            j++;
        }
        std::fill(full.begin(), full.end(), 0.0f);
        std::copy(dllr.begin(), dllr.end(), full.begin() + 2 * Z);
        for (int i = p.Kprime; i < p.K; i++)
            full[i] = big;
        const int active_cols = (max_idx + 2 * Z) / Z + 1;

        const int it = code->decode(full.data(), info.data(), max_iter, active_cols);
        if (it < 0)
            all_ok = false;
        max_it = std::max(max_it, it < 0 ? max_iter : it);
        if (p.Lcb) {
            if (nr_crc24b(info.data(), chunk) != read_crc(info.data() + chunk, 24))
                all_ok = false;
        }
        b.insert(b.end(), info.begin(), info.begin() + chunk);
    }
    if (iterations)
        *iterations = max_it;

    // TB CRC over the first A bits, the last L bits hold the parity.
    const uint32_t want = read_crc(b.data() + p.A, p.L);
    const uint32_t got = p.L == 24 ? nr_crc24a(b.data(), p.A) : nr_crc16(b.data(), p.A);
    payload.assign(b.begin(), b.begin() + p.A);
    return all_ok && want == got;
}

} // namespace ofdma_mesh
} // namespace gr
