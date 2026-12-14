# 5G NR LDPC base graphs

`5G_bg1.csv` and `5G_bg2.csv` hold the shift coefficients of the two 5G NR LDPC base
graphs (3GPP TS 38.212, Tables 5.3.2-2 and 5.3.2-3) for all eight lifting-size sets.

Source: NVIDIA Sionna v0.19.0, `sionna/fec/ldpc/codes/` (Apache License 2.0, see `LICENSE`).

The values were cross-checked entry by entry against the independent srsRAN 4G tables
(`lib/src/phy/fec/ldpc/base_graph.c`): 316 entries for BG1 and 197 for BG2 in every set,
zero mismatches. `tools/gen_ldpc_tables.py` turns the CSV files into
`gr-ofdma_mesh/lib/ldpc_tables.cc`.
