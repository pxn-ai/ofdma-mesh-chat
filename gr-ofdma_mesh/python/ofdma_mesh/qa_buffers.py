#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Tests of the station's IIO buffer settings: the defaults are the same everywhere, and
the PHY always searches far enough for the loop delay the buffers cause.

Needs GNU Radio's Python, but no flowgraph and no radio. Loads the source tree's files,
so an installed copy of the module cannot hide the code under test. qa_phy checks that
the PHY finds its echo at such a range (ctest ofdma_mesh_qa_phy_big_buffers).
"""

import contextlib
import importlib
import importlib.util
import inspect
import io
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
_pkg = types.ModuleType("_ofdma_src")
_pkg.__path__ = [HERE]  # a package without running __init__ (no compiled bindings needed)
sys.modules["_ofdma_src"] = _pkg
e200 = importlib.import_module("_ofdma_src.e200_radio")


def load_station():
    """apps/ofdma_station.py with just enough of gnuradio.ofdma_mesh to read its options."""
    mesh = types.ModuleType("gnuradio.ofdma_mesh")
    mesh.frame = types.SimpleNamespace(MAX_STATIONS=5, BROADCAST=31)
    mesh.loop_delay_range = e200.loop_delay_range
    link = types.ModuleType("gnuradio.ofdma_mesh.link_test")
    link.link_test = None
    names = {"gnuradio.ofdma_mesh": mesh, "gnuradio.ofdma_mesh.link_test": link}
    before = {n: sys.modules.get(n) for n in names}
    sys.modules.update(names)
    try:
        spec = importlib.util.spec_from_file_location("_station", os.path.join(ROOT, "apps", "ofdma_station.py"))
        station = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(station)
    finally:
        for n, m in before.items():
            if m is None:
                del sys.modules[n]
            else:
                sys.modules[n] = m
    station.ofdma_mesh = mesh
    return station


def numbers(path, pattern):
    """The numbers a pattern finds in a source file."""
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return [int(x) for x in re.findall(pattern, f.read())]


class Buffers(unittest.TestCase):
    def options(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            a = load_station().parse_args(["--id", "0"] + list(argv))
        return a.tx_buffer, a.rx_buffer, a.max_echo_delay

    def test_search_range(self):
        self.assertEqual(self.options("--radio", "real"), (32768, 32768, 229376))
        self.assertEqual(self.options("--radio", "real", "--buffer", "65536"), (65536, 65536, 458752))
        self.assertEqual(self.options("--radio", "real", "--rx-buffer", "65536"), (32768, 65536, 294912))
        # a wider range asked for stays, and small buffers do not narrow it
        self.assertEqual(self.options("--radio", "real", "--max-echo-delay", "300000"), (32768, 32768, 300000))
        self.assertEqual(self.options("--radio", "real", "--buffer", "8192"), (8192, 8192, 229376))
        # the fake radio has no IIO buffers
        self.assertEqual(self.options("--radio", "fake", "--buffer", "65536"), (65536, 65536, 229376))
        # a TX size of 0 means the same as RX, as in the e200_radio block
        self.assertEqual(e200.loop_delay_range(0, 32768), e200.loop_delay_range(32768, 32768))

    def test_defaults_agree(self):
        init = inspect.signature(e200.e200_radio.__init__).parameters
        rx, tx = init["buffer_size"].default, init["tx_buffer_size"].default
        reach = e200.loop_delay_range(tx, rx)
        self.assertEqual((rx, tx, reach), (32768, 32768, 229376))
        block = r"-   id: %s\n    label: .*\n    dtype: int\n    default: '(-?\d+)'"
        for path, pattern, value in (
                ("grc/ofdma_mesh_e200_radio.block.yml", block % "buffer_size", rx),
                ("grc/ofdma_mesh_e200_radio.block.yml", block % "tx_buffer_size", tx),
                ("grc/ofdma_mesh_mesh_phy.block.yml", block % "max_echo_delay", reach),
                ("examples/ofdma_mesh_station.grc", r"[ {]buffer_size: '(\d+)'", rx),
                ("examples/ofdma_mesh_station.grc", r"tx_buffer_size: '(\d+)'", tx),
                ("examples/ofdma_mesh_station.grc", r"max_echo_delay: '(\d+)'", reach),
                ("examples/ofdma_mesh_chat_station.grc", r"[ {]buffer_size: '(\d+)'", rx),
                ("examples/ofdma_mesh_chat_station.grc", r"tx_buffer_size: '(\d+)'", tx),
                ("examples/ofdma_mesh_chat_station.grc", r"max_echo_delay: '(\d+)'", reach),
                ("include/gnuradio/ofdma_mesh/phy_core.h", r"int max_echo_delay = (\d+);", reach),
                ("include/gnuradio/ofdma_mesh/mesh_phy.h", r"int max_echo_delay = (\d+),", reach),
                ("python/ofdma_mesh/bindings/blocks_python.cc", r'"max_echo_delay"\) = (\d+)', reach)):
            self.assertEqual(numbers(path, pattern), [value], (path, pattern))


if __name__ == "__main__":
    unittest.main()
