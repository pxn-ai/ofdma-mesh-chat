/* -*- c++ -*- */
/*
 * 5G NR LDPC code: lifting, structured encoding, layered normalized min-sum decoding.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "ldpc_tables.h"
#include <gnuradio/ofdma_mesh/ldpc.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <stdexcept>

namespace gr {
namespace ofdma_mesh {

namespace {
const int k_set_base[8] = { 2, 3, 5, 7, 9, 11, 13, 15 };
} // namespace

int nr_lifting_set(int zc)
{
    if (zc < 2 || zc > 384)
        return -1;
    for (int i = 0; i < 8; i++) {
        int a = k_set_base[i];
        for (int z = a; z <= 384; z *= 2) {
            if (z == zc)
                return i;
        }
    }
    return -1;
}

int nr_min_lifting(int kb, int kprime)
{
    int best = -1;
    for (int i = 0; i < 8; i++) {
        for (int z = k_set_base[i]; z <= 384; z *= 2) {
            if (kb * z >= kprime && (best < 0 || z < best))
                best = z;
        }
    }
    return best;
}

nr_ldpc_code::nr_ldpc_code(int bg, int zc) : d_bg(bg), d_zc(zc)
{
    if (bg != 1 && bg != 2)
        throw std::invalid_argument("nr_ldpc_code: bg must be 1 or 2");
    const int ils = nr_lifting_set(zc);
    if (ils < 0)
        throw std::invalid_argument("nr_ldpc_code: invalid lifting size");

    const detail::bg_entry* tab = bg == 1 ? detail::bg1_entries : detail::bg2_entries;
    const int count = bg == 1 ? detail::bg1_entries_count : detail::bg2_entries_count;

    d_rows.assign(n_rows(), {});
    for (int i = 0; i < count; i++) {
        const auto& e = tab[i];
        d_rows[e.row].push_back({ e.col, e.shift[ils] % zc });
    }
    for (auto& r : d_rows)
        std::sort(r.begin(), r.end(), [](const edge& a, const edge& b) { return a.col < b.col; });

    d_row_edge_offset.resize(n_rows());
    int off = 0;
    for (int r = 0; r < n_rows(); r++) {
        d_row_edge_offset[r] = off;
        off += (int)d_rows[r].size();
    }
    d_total_edges = off;

    // Core parity structure: the first core column appears in three of the four core
    // rows (shifts a, b, a); summing the four rows leaves P_b * p1.
    d_core_col = n_sys_cols();
    std::map<int, int> shift_count;
    for (int r = 0; r < 4; r++) {
        for (const auto& e : d_rows[r]) {
            if (e.col == d_core_col)
                shift_count[e.shift]++;
        }
    }
    d_core_shift = -1;
    for (const auto& kv : shift_count) {
        if (kv.second % 2 == 1)
            d_core_shift = kv.first;
    }
    if (d_core_shift < 0)
        throw std::runtime_error("nr_ldpc_code: unexpected core structure");
}

void nr_ldpc_code::encode(const uint8_t* info, uint8_t* cw) const
{
    const int Z = d_zc;
    const int ks = n_sys_cols();
    std::fill(cw, cw + n_full(), 0);
    std::copy(info, info + ks * Z, cw);

    // known[col] marks columns already computed
    std::vector<char> known(n_cols(), 0);
    for (int c = 0; c < ks; c++)
        known[c] = 1;

    // lambda for core rows: contribution of systematic columns
    std::vector<uint8_t> total(Z, 0);
    for (int r = 0; r < 4; r++) {
        for (const auto& e : d_rows[r]) {
            if (e.col >= ks)
                continue;
            const uint8_t* v = cw + e.col * Z;
            for (int z = 0; z < Z; z++) {
                int idx = z + e.shift;
                if (idx >= Z)
                    idx -= Z;
                total[z] ^= v[idx];
            }
        }
    }
    // P_b * p1 = total  ->  p1[(z + b) % Z] = total[z]
    uint8_t* p1 = cw + d_core_col * Z;
    for (int z = 0; z < Z; z++) {
        int idx = z + d_core_shift;
        if (idx >= Z)
            idx -= Z;
        p1[idx] = total[z];
    }
    known[d_core_col] = 1;

    // Solve remaining parity columns row by row: each row with exactly one unknown.
    std::vector<uint8_t> acc(Z);
    bool progress = true;
    std::vector<char> row_done(n_rows(), 0);
    while (progress) {
        progress = false;
        for (int r = 0; r < n_rows(); r++) {
            if (row_done[r])
                continue;
            int unknown = -1, unknown_shift = 0, n_unknown = 0;
            for (const auto& e : d_rows[r]) {
                if (!known[e.col]) {
                    n_unknown++;
                    unknown = e.col;
                    unknown_shift = e.shift;
                }
            }
            if (n_unknown == 0) {
                row_done[r] = 1;
                continue;
            }
            if (n_unknown > 1)
                continue;
            std::fill(acc.begin(), acc.end(), 0);
            for (const auto& e : d_rows[r]) {
                if (e.col == unknown)
                    continue;
                const uint8_t* v = cw + e.col * Z;
                for (int z = 0; z < Z; z++) {
                    int idx = z + e.shift;
                    if (idx >= Z)
                        idx -= Z;
                    acc[z] ^= v[idx];
                }
            }
            uint8_t* u = cw + unknown * Z;
            for (int z = 0; z < Z; z++) {
                int idx = z + unknown_shift;
                if (idx >= Z)
                    idx -= Z;
                u[idx] = acc[z];
            }
            known[unknown] = 1;
            row_done[r] = 1;
            progress = true;
        }
    }
    for (int c = 0; c < n_cols(); c++) {
        if (!known[c])
            throw std::runtime_error("nr_ldpc_code: encoder could not solve all parity columns");
    }
}

bool nr_ldpc_code::check(const uint8_t* cw) const
{
    const int Z = d_zc;
    std::vector<uint8_t> acc(Z);
    for (int r = 0; r < n_rows(); r++) {
        std::fill(acc.begin(), acc.end(), 0);
        for (const auto& e : d_rows[r]) {
            const uint8_t* v = cw + e.col * Z;
            for (int z = 0; z < Z; z++) {
                int idx = z + e.shift;
                if (idx >= Z)
                    idx -= Z;
                acc[z] ^= v[idx];
            }
        }
        for (int z = 0; z < Z; z++) {
            if (acc[z])
                return false;
        }
    }
    return true;
}

namespace {

inline uint32_t f2u(float f)
{
    uint32_t u;
    std::memcpy(&u, &f, 4);
    return u;
}
inline float u2f(uint32_t u)
{
    float f;
    std::memcpy(&f, &u, 4);
    return f;
}

// Scratch memory reused across decodes on the same thread.
struct decode_scratch {
    std::vector<float> L, R, Q, min1, min2;
    std::vector<int32_t> pos;
    std::vector<uint32_t> sgn;
    std::vector<uint8_t> hd, acc;
};

} // namespace

int nr_ldpc_code::decode(const float* llr_full,
                         uint8_t* info_out,
                         int max_iter,
                         int active_cols,
                         float alpha) const
{
    const int Z = d_zc;
    const int ncols = n_cols();
    if (active_cols < 0 || active_cols > ncols)
        active_cols = ncols;

    // Active rows: the four core rows plus every extension row whose own parity
    // column carries information. Columns beyond active_cols only appear in rows
    // that are skipped, so they stay at their (zero) channel LLR.
    int rows[64];
    int n_active = 0;
    int max_deg = 0;
    for (int r = 0; r < n_rows(); r++) {
        if (r < 4 || (n_sys_cols() + r) < active_cols) {
            rows[n_active++] = r;
            max_deg = std::max(max_deg, (int)d_rows[r].size());
        }
    }

    thread_local decode_scratch S;
    S.L.assign(llr_full, llr_full + n_full());
    S.R.assign((size_t)d_total_edges * Z, 0.0f);
    S.Q.resize((size_t)max_deg * Z);
    S.min1.resize(Z);
    S.min2.resize(Z);
    S.pos.resize(Z);
    S.sgn.resize(Z);
    S.hd.resize(n_full());
    S.acc.resize(Z);

    float* __restrict L = S.L.data();
    float* __restrict min1 = S.min1.data();
    float* __restrict min2 = S.min2.data();
    int32_t* __restrict pos = S.pos.data();
    uint32_t* __restrict sgn = S.sgn.data();
    const float big = 1e30f;
    const uint32_t signmask = 0x80000000u;

    int it = 0;
    bool ok = false;
    for (it = 1; it <= max_iter; it++) {
        for (int ri = 0; ri < n_active; ri++) {
            const int r = rows[ri];
            const auto& edges = d_rows[r];
            const int deg = (int)edges.size();
            float* Rrow = S.R.data() + (size_t)d_row_edge_offset[r] * Z;

            for (int z = 0; z < Z; z++) {
                min1[z] = big;
                min2[z] = big;
                pos[z] = 0;
                sgn[z] = 0;
            }
            for (int e = 0; e < deg; e++) {
                const float* __restrict Lc = L + edges[e].col * Z;
                const int s = edges[e].shift;
                float* __restrict q = S.Q.data() + (size_t)e * Z;
                const float* __restrict re = Rrow + (size_t)e * Z;
                const int n1 = Z - s;
                for (int z = 0; z < n1; z++)
                    q[z] = Lc[z + s] - re[z];
                for (int z = n1; z < Z; z++)
                    q[z] = Lc[z + s - Z] - re[z];
                for (int z = 0; z < Z; z++) {
                    const uint32_t qu = f2u(q[z]);
                    const float a = u2f(qu & ~signmask);
                    const float m1 = min1[z];
                    const int32_t lt = -(int32_t)(a < m1); // all ones when a < m1
                    min2[z] = std::min(min2[z], std::max(m1, a));
                    min1[z] = std::min(m1, a);
                    pos[z] = (pos[z] & ~lt) | (e & lt);
                    sgn[z] ^= qu & signmask;
                }
            }
            for (int e = 0; e < deg; e++) {
                float* __restrict Lc = L + edges[e].col * Z;
                const int s = edges[e].shift;
                const float* __restrict q = S.Q.data() + (size_t)e * Z;
                float* __restrict re = Rrow + (size_t)e * Z;
                for (int z = 0; z < Z; z++) {
                    const int32_t eq = -(int32_t)(pos[z] == e);
                    const uint32_t mu = (f2u(min2[z]) & (uint32_t)eq) |
                                        (f2u(min1[z]) & ~(uint32_t)eq);
                    const uint32_t sg = sgn[z] ^ (f2u(q[z]) & signmask);
                    re[z] = u2f(f2u(alpha * u2f(mu)) | sg);
                }
                const int n1 = Z - s;
                for (int z = 0; z < n1; z++)
                    Lc[z + s] = q[z] + re[z];
                for (int z = n1; z < Z; z++)
                    Lc[z + s - Z] = q[z] + re[z];
            }
        }

        // Syndrome check over the active rows using hard decisions.
        const int ncheck = std::min(active_cols, ncols) * Z;
        uint8_t* __restrict hd = S.hd.data();
        for (int i = 0; i < ncheck; i++)
            hd[i] = (uint8_t)(f2u(L[i]) >> 31);
        for (int i = ncheck; i < n_full(); i++)
            hd[i] = 0;
        bool all_ok = true;
        for (int ri = 0; ri < n_active && all_ok; ri++) {
            const auto& edges = d_rows[rows[ri]];
            uint8_t* __restrict acc = S.acc.data();
            std::fill(acc, acc + Z, 0);
            for (const auto& e : edges) {
                const uint8_t* __restrict v = hd + e.col * Z;
                const int n1 = Z - e.shift;
                for (int z = 0; z < n1; z++)
                    acc[z] ^= v[z + e.shift];
                for (int z = n1; z < Z; z++)
                    acc[z] ^= v[z + e.shift - Z];
            }
            uint8_t any = 0;
            for (int z = 0; z < Z; z++)
                any |= acc[z];
            if (any)
                all_ok = false;
        }
        if (all_ok) {
            ok = true;
            break;
        }
    }

    const int K = this->K();
    for (int i = 0; i < K; i++)
        info_out[i] = (uint8_t)(f2u(L[i]) >> 31);
    return ok ? it : -1;
}

std::shared_ptr<const nr_ldpc_code> nr_ldpc_get(int bg, int zc)
{
    static std::mutex mtx;
    static std::map<std::pair<int, int>, std::shared_ptr<const nr_ldpc_code>> cache;
    std::lock_guard<std::mutex> lock(mtx);
    auto key = std::make_pair(bg, zc);
    auto it = cache.find(key);
    if (it != cache.end())
        return it->second;
    auto code = std::make_shared<const nr_ldpc_code>(bg, zc);
    cache[key] = code;
    return code;
}

} // namespace ofdma_mesh
} // namespace gr
