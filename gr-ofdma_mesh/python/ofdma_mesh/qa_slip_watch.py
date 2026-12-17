#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Tests of slip_watch: the radio's underflow/overflow flags -> {"slip": ...} for
the PHY, read and cleared like gr-iio does, with a fake register reader.

slip_watch.py is loaded from the source tree; the end-to-end test (a slip report
reaching mesh_phy) needs the installed compiled module and is skipped without it.
"""

import importlib
import os
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_pkg = types.ModuleType("_ofdma_src")
_pkg.__path__ = [HERE]
sys.modules["_ofdma_src"] = _pkg
sw = importlib.import_module("_ofdma_src.slip_watch")

import pmt  # noqa: E402
from gnuradio import blocks, gr  # noqa: E402


class FakeRegs:
    """The two DMA status registers; bits stay set until written back (write 1 to clear)."""

    def __init__(self):
        self.reg = {"tx": 0, "rx": 0}
        self.reads = 0
        self.fail = False

    def read(self, side):
        self.reads += 1
        return None if self.fail else self.reg[side]

    def clear(self, side, bits):
        self.reg[side] &= ~bits

    def close(self):
        pass


class TestPoll(unittest.TestCase):
    def test_flags_become_reports_and_are_cleared(self):
        regs = FakeRegs()
        w = sw.slip_watch(reader=regs)
        self.assertEqual(w.poll_once(), [])
        regs.reg["tx"] = sw.TX_UNDERFLOW | 0x2  # other bits are left alone
        regs.reg["rx"] = sw.RX_OVERFLOW
        self.assertEqual(w.poll_once(), ["tx", "rx"])
        self.assertEqual(regs.reg["tx"], 0x2)
        self.assertEqual(regs.reg["rx"], 0)
        self.assertEqual(w.counts, {"tx": 1, "rx": 1})
        # an RX core bit 0 is not an RX overflow
        regs.reg["rx"] = sw.TX_UNDERFLOW
        self.assertEqual(w.poll_once(), [])
        self.assertEqual(w.counts, {"tx": 1, "rx": 1})

    def test_unreadable_register_is_not_a_slip(self):
        regs = FakeRegs()
        regs.fail = True
        w = sw.slip_watch(reader=regs)
        self.assertEqual(w.poll_once(), [])
        self.assertEqual(w.counts, {"tx": 0, "rx": 0})

    def test_no_radio_says_so_and_stops(self):
        w = sw.slip_watch(uri="ip:192.0.2.1:1")  # TEST-NET address, nothing answers
        w.reader = None

        class NoRadio:
            def __init__(self, uri):
                raise RuntimeError("cannot open the radio at %s" % uri)

        orig = sw.iio_status_reader
        sw.iio_status_reader = NoRadio
        try:
            tb = gr.top_block()
            dbg = blocks.message_debug()
            tb.msg_connect((w, "log"), (dbg, "store"))
            tb.start()
            for _ in range(50):
                if dbg.num_messages():
                    break
                time.sleep(0.05)
            tb.stop()
            tb.wait()
        finally:
            sw.iio_status_reader = orig
        self.assertEqual(dbg.num_messages(), 1)
        self.assertIn("slip watch off", pmt.symbol_to_string(dbg.get_message(0)))
        self.assertFalse(w.active)


class TestFlowgraph(unittest.TestCase):
    def test_reports_reach_the_control_port(self):
        regs = FakeRegs()
        regs.reg["tx"] = sw.TX_UNDERFLOW  # stale flag from start-up: cleared, not reported
        w = sw.slip_watch(interval=0.02, reader=regs)
        tb = gr.top_block()
        ctl = blocks.message_debug()
        log = blocks.message_debug()
        tb.msg_connect((w, "control"), (ctl, "store"))
        tb.msg_connect((w, "log"), (log, "store"))
        tb.start()
        t_end = time.time() + 3
        while not w.active and time.time() < t_end:
            time.sleep(0.01)
        self.assertTrue(w.active)
        self.assertEqual(regs.reg["tx"], 0)
        regs.reg["rx"] = sw.RX_OVERFLOW
        while ctl.num_messages() < 1 and time.time() < t_end:
            time.sleep(0.01)
        regs.reg["tx"] = sw.TX_UNDERFLOW
        while ctl.num_messages() < 2 and time.time() < t_end:
            time.sleep(0.01)
        tb.stop()
        tb.wait()
        self.assertEqual(ctl.num_messages(), 2)
        sides = [pmt.symbol_to_string(pmt.dict_ref(ctl.get_message(k), pmt.intern("slip"), pmt.PMT_NIL))
                 for k in range(2)]
        self.assertEqual(sides, ["rx", "tx"])
        lines = [pmt.symbol_to_string(log.get_message(k)) for k in range(log.num_messages())]
        self.assertTrue(any("RX overflow" in l for l in lines), lines)
        self.assertTrue(any("TX underflow" in l for l in lines), lines)

    def test_phy_counts_the_report(self):
        try:
            from gnuradio import ofdma_mesh
            ofdma_mesh.mesh_phy
        except (ImportError, AttributeError):
            self.skipTest("compiled ofdma_mesh module not installed")
        tb = gr.top_block()
        src = blocks.null_source(gr.sizeof_gr_complex)
        thr = blocks.throttle(gr.sizeof_gr_complex, 1.92e6)
        phy = ofdma_mesh.mesh_phy(station_id=0)
        snk = blocks.null_sink(gr.sizeof_gr_complex)
        tb.connect(src, thr, phy, snk)
        tb.start()
        msg = pmt.dict_add(pmt.make_dict(), pmt.intern("slip"), pmt.intern("tx"))
        phy.to_basic_block()._post(pmt.intern("control"), msg)
        t_end = time.time() + 3
        while phy.status().radio_slips == 0 and time.time() < t_end:
            time.sleep(0.02)
        tb.stop()
        tb.wait()
        self.assertEqual(phy.status().radio_slips, 1)


if __name__ == "__main__":
    unittest.main()
