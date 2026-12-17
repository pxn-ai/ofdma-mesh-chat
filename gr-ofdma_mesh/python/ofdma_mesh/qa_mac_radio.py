#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Tests of the radio stats path: the PHY's stats dict -> mac.radio_message ->
the app bridge (only to apps that asked) -> mac_client.unpack_radio.

Needs GNU Radio's Python (pmt, gr) and pyzmq, but no flowgraph and no radio.
Loads mac.py, mac_core.py and mac_client.py from the source tree, so an
installed copy of the module cannot hide the code under test.
"""

import importlib
import json
import math
import os
import socket
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_pkg = types.ModuleType("_ofdma_src")
_pkg.__path__ = [HERE]  # a package without running __init__ (no compiled bindings needed)
sys.modules["_ofdma_src"] = _pkg
mac = importlib.import_module("_ofdma_src.mac")
mac_client = importlib.import_module("_ofdma_src.mac_client")

import pmt  # noqa: E402
import zmq  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def stats_dict(n_points=40):
    """A stats dict as mesh_phy's stats port gives it, after pmt.to_python."""
    pts = [complex(math.cos(k), math.sin(0.7 * k)) * 0.9 for k in range(n_points)]
    return {
        "frames": 50,
        "psd_dbfs": [-60.0 + (k % 7) for k in range(128)],
        "links": [
            {"src": 2, "frames": 50, "data_frames": 12, "mcs": 20, "qm": 6,
             "sinr_db": 24.31, "evm_pct": 6.1, "evm_db": -24.29, "tau": 3.25,
             "cfo_res_hz": -4.44, "sc_snr_db": [24.0] * 12, "chan_db": [0.5] * 12,
             "points": pts},
            {"src": 4, "frames": 49, "data_frames": 0, "mcs": 31, "qm": 2,
             "sinr_db": float("nan"), "evm_pct": 30.0, "evm_db": -10.5, "tau": 0.0,
             "cfo_res_hz": 1.0, "sc_snr_db": [10.0] * 12, "chan_db": [0.0] * 12,
             "points": [complex(3.0, -3.0)]},  # clipped to the int8 range
        ],
    }


class RadioMessage(unittest.TestCase):
    def test_round_trip(self):
        header, payload = mac.radio_message(stats_dict(), station=1, now=12.3456)
        self.assertEqual(header["op"], "radio")
        self.assertEqual(header["station"], 1)
        self.assertEqual(header["time"], 12.346)
        self.assertEqual(len(header["psd_dbfs"]), 128)
        self.assertEqual([lk["src"] for lk in header["links"]], [2, 4])
        self.assertEqual(header["links"][0]["n_points"], 40)
        self.assertEqual(len(payload), 2 * 41)
        # the header is plain JSON (no NaN: a missing number is null)
        text = json.dumps(header, allow_nan=False)
        ev = mac_client.unpack_radio(json.loads(text), payload)
        self.assertIsNone(ev["links"][1]["sinr_db"])
        pts = ev["links"][0]["points"]
        want = stats_dict()["links"][0]["points"]
        self.assertEqual(len(pts), 40)
        for (i, q), z in zip(pts, want):
            self.assertAlmostEqual(i, z.real, delta=0.6 / mac.RADIO_SCALE)
            self.assertAlmostEqual(q, z.imag, delta=0.6 / mac.RADIO_SCALE)
        self.assertAlmostEqual(ev["links"][1]["points"][0][0], 127 / mac.RADIO_SCALE)
        self.assertAlmostEqual(ev["links"][1]["points"][0][1], -127 / mac.RADIO_SCALE)

    def test_empty_and_odd_input(self):
        header, payload = mac.radio_message({"frames": 0}, station=0)
        self.assertEqual(header["links"], [])
        self.assertEqual(payload, b"")
        header, payload = mac.radio_message({"links": ["junk", {"src": 3}]}, station=0)
        self.assertEqual(len(header["links"]), 1)
        self.assertEqual(header["links"][0]["n_points"], 0)
        # a short payload gives the points it has, never an error
        h, p = mac.radio_message(stats_dict(), station=1)
        ev = mac_client.unpack_radio(json.loads(json.dumps(h)), p[:10])
        self.assertEqual(len(ev["links"][0]["points"]), 5)
        self.assertEqual(ev["links"][1]["points"], [])


class BridgeRadio(unittest.TestCase):
    """Only apps that said hello with "radio": true get the stats."""

    def setUp(self):
        self.port = free_port()
        self.blk = mac.mac(station_id=1, app_port=self.port, status_interval=0)
        self.blk.start()
        self.clients = []

    def tearDown(self):
        for c in self.clients:
            c.close()
        self.blk.stop()

    def client(self, radio):
        c = mac_client.MacClient(port=self.port, ports=[], name="t", radio=radio)
        self.clients.append(c)
        return c

    def collect(self, clients, seconds):
        got = {id(c): [] for c in clients}
        end = time.time() + seconds
        while time.time() < end:
            for c in clients:
                for ev in c.events(timeout=0.05):
                    if ev.get("op") == "radio":
                        got[id(c)].append(ev)
        return got

    def test_only_subscribers(self):
        plain = self.client(False)
        watcher = self.client(True)
        time.sleep(0.5)  # hellos reach the bridge
        msg = pmt.to_pmt(stats_dict())
        for _ in range(3):
            self.blk._on_phy_stats(msg)
            time.sleep(0.1)
        got = self.collect([plain, watcher], 1.5)
        self.assertEqual(got[id(plain)], [])
        self.assertGreaterEqual(len(got[id(watcher)]), 3)
        ev = got[id(watcher)][-1]
        self.assertEqual(ev["station"], 1)
        self.assertEqual(len(ev["links"][0]["points"]), 40)
        self.assertAlmostEqual(ev["links"][0]["sinr_db"], 24.31, places=2)

    def test_bad_stats_ignored(self):
        watcher = self.client(True)
        time.sleep(0.5)
        self.blk._on_phy_stats(pmt.intern("not a dict"))
        self.blk._on_phy_stats(pmt.to_pmt(stats_dict()))
        got = self.collect([watcher], 1.0)
        self.assertEqual(len(got[id(watcher)]), 1)


class TestMacStart(unittest.TestCase):
    def test_duplex_mode_at_start(self):
        """A station started with --duplex on or off must not fail in the MAC's first log line."""
        for mode in ("on", "off", "auto"):
            blk = mac.mac(station_id=2, app_port=0, half_duplex=mode)
            self.assertEqual(blk.errors, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
