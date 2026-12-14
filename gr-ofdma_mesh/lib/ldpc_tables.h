/* -*- c++ -*- */
/*
 * 5G NR LDPC base graph tables (internal).
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#ifndef INCLUDED_OFDMA_MESH_LDPC_TABLES_H
#define INCLUDED_OFDMA_MESH_LDPC_TABLES_H

namespace gr {
namespace ofdma_mesh {
namespace detail {

struct bg_entry {
    int row;
    int col;
    int shift[8]; // V for lifting-size set iLS = 0..7
};

extern const bg_entry bg1_entries[];
extern const int bg1_entries_count;
extern const bg_entry bg2_entries[];
extern const int bg2_entries_count;

} // namespace detail
} // namespace ofdma_mesh
} // namespace gr

#endif
