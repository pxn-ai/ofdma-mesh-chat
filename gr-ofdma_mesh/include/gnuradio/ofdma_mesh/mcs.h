/* -*- c++ -*- */
/*
 * Modulation and coding schemes (3GPP TS 38.214 Table 5.1.3.1-2, the 256QAM
 * table) and transport block size determination (TS 38.214 5.1.3.2).
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_MCS_H
#define INCLUDED_OFDMA_MESH_MCS_H

#include <gnuradio/ofdma_mesh/api.h>

namespace gr {
namespace ofdma_mesh {

struct OFDMA_MESH_API mcs_info {
    int index = -1;
    int qm = 0;          //!< bits per symbol (2, 4, 6, 8)
    double r1024 = 0.0;  //!< target code rate x 1024
    double se = 0.0;     //!< spectral efficiency, bits per RE
};

//! Number of MCS entries (28, indices 0..27).
OFDMA_MESH_API int nr_mcs_count();

//! Entry of TS 38.214 Table 5.1.3.1-2; throws for an invalid index.
OFDMA_MESH_API mcs_info nr_mcs(int index);

/*!
 * \brief Transport block size per TS 38.214 5.1.3.2 for one layer.
 * \param n_re resource elements available for data
 * \param qm modulation order
 * \param r target code rate (not x 1024)
 */
OFDMA_MESH_API int nr_tbs(int n_re, int qm, double r);

//! Transport block size for an MCS index and number of REs.
OFDMA_MESH_API int nr_tbs_mcs(int n_re, int mcs_index);

} // namespace ofdma_mesh
} // namespace gr

#endif
