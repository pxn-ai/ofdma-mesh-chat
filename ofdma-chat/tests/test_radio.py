"""Tests of the Radio stats page's data (ofdma_chat.radio): no Qt, no radio."""

import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ofdma_chat import radio  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TestHelpers(unittest.TestCase):
    def test_subbands(self):
        # 5 sub-bands of 12 subcarriers, DC skipped, inside -36..36
        seen = set()
        for sb in range(5):
            ks = [radio.subband_k(sb, i) for i in range(12)]
            self.assertNotIn(0, ks)
            self.assertEqual(ks, sorted(ks))
            self.assertTrue(all(-36 <= k <= 36 for k in ks))
            self.assertFalse(seen & set(ks))
            seen |= set(ks)
        self.assertEqual(radio.subband_k(0, 0), -34)
        self.assertEqual(radio.subband_k(4, 11), 34)  # as frame.cc: logical 69

    def test_qam_unit_power(self):
        for qm in (2, 4, 6, 8):
            lv = radio.qam_levels(qm)
            self.assertEqual(len(lv), 1 << (qm // 2))
            p = sum(a * a + b * b for a in lv for b in lv) / len(lv) ** 2
            self.assertAlmostEqual(p, 1.0, places=9)

    def test_mod_name(self):
        self.assertEqual(radio.mod_name(8, 27), "256-QAM · MCS 27")
        self.assertEqual(radio.mod_name(2, 31), "QPSK (control)")
        self.assertEqual(radio.mod_name(4), "16-QAM")


class TestRadioView(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.view = radio.RadioView(self.clock)
        self.rng = random.Random(5)

    def feed(self, sinrs, n=8):
        for _ in range(n):
            self.view.on_radio(radio.synth_stats(0, sinrs, self.rng, self.clock.t))
            self.clock.t += 0.25

    def test_view_from_stats(self):
        self.feed({1: 30.0, 3: 12.0})
        v = self.view.view(0, {1: "Nova", 3: "Mira"}, {1: 4, 3: 2},
                           report={"phy": {"state": "coordinator", "coord": 0, "echo_delay": 9584,
                                           "cfo_hz": 0.0}},
                           mcs_of={1: (27, 27), 3: (12, 10)})
        self.assertTrue(v["live"])
        self.assertEqual(v["state"], "coordinator")
        self.assertAlmostEqual(v["loopDelayUs"], 9584 / 1.92e6 * 1e6)
        self.assertEqual(len(v["psd"]), 128)
        self.assertEqual([p["station"] for p in v["peers"]], [1, 3])
        nova, mira = v["peers"]
        self.assertEqual(nova["name"], "Nova")
        self.assertEqual(nova["color"], 4)
        self.assertEqual(nova["qm"], 8)
        self.assertEqual(len(nova["points"]), 2 * 160)
        self.assertEqual(len(nova["levels"]), 16)
        self.assertEqual((mira["mcsIn"], mira["mcsOut"]), (12, 10))
        self.assertLess(mira["sinr"], nova["sinr"])
        self.assertGreater(mira["evmPct"], nova["evmPct"])
        self.assertEqual(len(nova["history"]), 8)
        bands = v["bands"]
        self.assertTrue(bands[0]["own"])
        self.assertEqual(bands[0]["name"], "You")
        self.assertTrue(bands[1]["heard"] and bands[3]["heard"])
        self.assertFalse(bands[2]["heard"])
        self.assertEqual(bands[1]["hi"] - bands[1]["lo"], 11)

    def test_goes_stale(self):
        self.feed({1: 25.0})
        self.clock.t += 5.0
        v = self.view.view(0, {}, {})
        self.assertFalse(v["live"])
        self.assertEqual(v["psd"], [])
        self.assertEqual(v["peers"], [])  # no stats and no counters: nothing to show

    def test_gap_in_history(self):
        self.feed({1: 25.0, 2: 20.0}, n=2)
        self.feed({1: 25.0}, n=2)  # station 2 not heard
        v = self.view.view(0, {}, {})
        hist2 = self.view.peers[2].hist
        self.assertEqual(list(hist2)[-2:], [-100.0, -100.0])
        two = [p for p in v["peers"] if p["station"] == 2]
        self.assertEqual(two, [])  # not heard now and no counters

    def test_rates_and_block_errors(self):
        self.feed({1: 25.0}, n=1)
        for k in range(6):
            self.view.on_status([{"station": 1, "rx_bytes": 1000 * k, "tx_bytes": 500 * k,
                                  "tb_ok": 10 * k, "tb_fail": k}])
            self.clock.t += 1.0
        self.view.on_radio(radio.synth_stats(0, {1: 25.0}, self.rng, self.clock.t))
        p = self.view.view(0, {}, {})["peers"][0]
        self.assertAlmostEqual(p["rxKbps"], 8.0, places=1)
        self.assertAlmostEqual(p["txKbps"], 4.0, places=1)
        self.assertAlmostEqual(p["bler"], 100.0 / 11, places=1)

    def test_mac_restart_counters(self):
        self.feed({1: 25.0}, n=1)
        for rx in (5000, 6000, 100):  # the MAC started again: counters fell
            self.view.on_status([{"station": 1, "rx_bytes": rx, "tx_bytes": 0, "tb_ok": rx // 100,
                                  "tb_fail": 0}])
            self.clock.t += 1.0
        self.view.on_radio(radio.synth_stats(0, {1: 25.0}, self.rng, self.clock.t))
        p = self.view.view(0, {}, {})["peers"][0]
        self.assertEqual(p["rxKbps"], -1.0)

    def test_bad_input(self):
        self.view.on_radio({"op": "radio", "links": [{"src": 9}, {"src": -1},
                                                      {"src": 2, "sinr_db": float("nan"), "points": []}]})
        v = self.view.view(0, {}, {})
        self.assertEqual([p["station"] for p in v["peers"]], [2])
        self.assertEqual(v["peers"][0]["sinr"], -100.0)
        self.view.on_status([{"station": None}, {"station": 1}])  # ignored


if __name__ == "__main__":
    unittest.main(verbosity=2)
