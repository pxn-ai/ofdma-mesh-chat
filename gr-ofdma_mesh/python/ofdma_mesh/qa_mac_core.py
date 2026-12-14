#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Tests of the MAC core over a simulated lossy channel (no radio needed).

The channel model: every frame each station's control word reaches the others
(SINR measured with noise and an optional bias), and its TB is decoded by each
station in its destination mask with a block error rate that is 10% at the
MCS's threshold SINR and falls/rises steeply around it. TBs wait 2 frames in a
PHY queue, like the real PHY.
"""

import collections
import math
import os
import random
import sys
import unittest

if __package__:  # imported as gnuradio.ofdma_mesh.qa_mac_core
    from . import mac_core as mc
else:  # run as a script: test the source tree next to this file, not an installed copy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mac_core as mc


def bler(sinr, mcs, slope=2.5):
    x = slope * (sinr - mc.MCS_THRESH_DB[mcs]) + math.log(9.0)
    if x > 50:
        return 0.0
    return 1.0 / (1.0 + math.exp(x))


class SimNet:
    """N MAC cores over a simulated air interface."""

    def __init__(self, n, sinr=20.0, seed=1, depth=2, bias=0.0, noise=0.5, cfg=None, hd_sinr=None):
        self.n = n
        self.rng = random.Random(seed)
        self.cfgs = cfg or {}
        self.macs = [mc.MacCore(i, mc.MacConfig(**self.cfgs), seed=seed * 100 + i) for i in range(n)]
        # sinr[i][j]: SINR of i's sub-band at receiver j (full duplex); hd_sinr likewise in half duplex
        self.sinr = [[sinr] * n for _ in range(n)] if not isinstance(sinr, list) else sinr
        self.hd_sinr = hd_sinr
        self.bias = bias  # measurement bias (dB) of the receivers' SINR estimates
        self.noise = noise
        self.depth = depth
        self.queues = [[] for _ in range(n)]
        self.alive = [True] * n
        self.t = 0.0
        self.frame = 0
        self.events = [[] for _ in range(n)]
        self.tb_count = [0] * n
        self.tb_fail = 0
        self.tb_total = 0
        self.hd = False
        self.hd_requests = [False] * n
        self.mcs_used = []
        self.drop = None  # drop(i, j, tb) -> True: the TB from i is lost at j

    def link(self, i, j):
        m = self.hd_sinr if (self.hd and self.hd_sinr is not None) else self.sinr
        return m[i][j]

    def replace(self, i, seed):
        self.macs[i] = mc.MacCore(i, mc.MacConfig(**self.cfgs), seed=seed)
        self.queues[i] = []

    def step(self):
        self.t = round(self.t + 0.01, 6)
        self.frame += 1
        # half duplex: the network follows the requests (coordinator = 0) after 2 frames
        for i, m in enumerate(self.macs):
            req = m.phy_requests()
            if "half_duplex" in req:
                self.hd_requests[i] = req["half_duplex"]
        if self.frame % 2 == 0:
            want = any(r for i, r in enumerate(self.hd_requests) if self.alive[i])
            if want != self.hd:
                self.hd = want
            for i, m in enumerate(self.macs):
                if self.alive[i]:
                    m.on_phy_status(self.t, half_duplex=self.hd)
        sending = []
        # half duplex: the active stations take turns, one frame each, and only the
        # frame's owner sends anything (control word included), as in the PHY
        active = [i for i in range(self.n) if self.alive[i]]
        owner = active[self.frame % len(active)] if active else -1
        for i, m in enumerate(self.macs):
            if not self.alive[i]:
                continue
            allowed = (not self.hd) or i == owner
            q = self.queues[i]
            while len(q) < self.depth:
                tb = m.build_tb(self.t)
                if tb is None:
                    break
                q.append(tb)
            if not allowed:
                continue
            tb = q.pop(0) if q else None
            sending.append((i, tb))
        for i, tb in sending:
            mcs, dest = (tb[0], tb[1]) if tb else (31, 0)
            for j, r in enumerate(self.macs):
                if j == i or not self.alive[j]:
                    continue
                s = self.link(i, j)
                if s < -4.0:
                    continue  # control word not heard
                meas = s + self.bias + self.rng.gauss(0.0, self.noise)
                r.on_ctrl(self.t, i, mcs, dest, meas, half_duplex=self.hd, coord=0 if i == 0 else None)
                if tb and (dest >> j) & 1:
                    self.tb_total += 1
                    if self.rng.random() < bler(s, mcs) or (self.drop and self.drop(i, j, tb)):
                        self.tb_fail += 1
                        r.on_tb_fail(self.t, i, mcs)
                    else:
                        r.on_tb(self.t, i, mcs, tb[2])
            if tb:
                self.tb_count[i] += 1
                self.mcs_used.append((i, mcs))
        for i, m in enumerate(self.macs):
            if self.alive[i]:
                m.run_timers(self.t)
                self.events[i].extend(m.events())

    def run(self, seconds):
        for _ in range(int(round(seconds / 0.01))):
            self.step()

    def run_until(self, cond, limit):
        end = self.t + limit
        while self.t < end:
            self.step()
            if cond():
                return True
        return False

    def received(self, j, src=None, reliable=None):
        return [e for e in self.events[j] if e[0] == "rx" and (src is None or e[1] == src)
                and (reliable is None or e[4] == reliable)]

    def ev(self, i, kind):
        return [e for e in self.events[i] if e[0] == kind]


def payloads(rng, count, lo, hi, tag):
    out = []
    for k in range(count):
        n = rng.randrange(lo, hi + 1)
        head = ("%s:%d:" % (tag, k)).encode()
        body = bytes(rng.getrandbits(8) for _ in range(max(0, n - len(head))))
        out.append((head + body)[:max(n, len(head))])
    return out


class TestTbFormat(unittest.TestCase):
    def test_tbs_table(self):
        try:
            from gnuradio import ofdma_mesh
        except ImportError:
            self.skipTest("compiled module not available")
        for m in range(mc.MCS_COUNT):
            bits = ofdma_mesh.nr_tbs_mcs(996, m)
            self.assertEqual(bits % 8, 0)
            self.assertEqual(bits // 8, mc.TBS_BYTES[m])

    def test_garbage_never_crashes(self):
        rng = random.Random(5)
        m = mc.MacCore(0)
        m.on_ctrl(0.0, 1, 5, 1, 10.0)
        for k in range(3000):
            n = rng.choice([0, 1, 2, 3, 30, 111, 912])
            data = bytes(rng.getrandbits(8) for _ in range(n))
            if k % 2 and n >= 2:
                data = bytes([0x10, data[1]]) + data[2:]  # valid version
            m.on_tb(0.01 * k, 1, 5, data)
            m.run_timers(0.01 * k)
            m.build_tb(0.01 * k)

    def test_roundtrip_all_subpdus(self):
        net = SimNet(2, sinr=25.0)
        a, b = net.macs
        net.run(1.0)
        sid = a.send(1, b"hello", port=3)
        a.send(1, b"x" * 2000, port=4)
        a.send("all", b"voice", port=7, reliable=False)
        net.run(1.0)
        got = [(e[2], e[3][:5], e[4]) for e in net.received(1)]
        self.assertIn((3, b"hello", True), got)
        self.assertIn((7, b"voice", False), got)
        self.assertIn((4, b"xxxxx", True), got)
        self.assertIn(("done", sid), net.events[0])


class TestReliable(unittest.TestCase):
    def check_all(self, net, sent, dests_of):
        """sent: list of (src, id, payload, port); every destination got each payload once."""
        for src, sid, data, port in sent:
            for d in dests_of(src, sid):
                got = [e for e in net.received(d, src, True) if e[3] == data]
                self.assertEqual(len(got), 1, "SDU %d from %d to %d: %d copies" % (sid, src, d, len(got)))

    def test_unicast_clean(self):
        net = SimNet(2, sinr=22.0)
        net.run(0.6)
        rng = random.Random(2)
        sent = []
        for k, p in enumerate(payloads(rng, 200, 0, 5000, "u")):
            sent.append((0, net.macs[0].send(1, p, port=k % 16), p, k % 16))
        ok = net.run_until(lambda: len(net.ev(0, "done")) == 200, 60)
        self.assertTrue(ok, "only %d of 200 done" % len(net.ev(0, "done")))
        self.check_all(net, sent, lambda s, i: [1])
        self.assertEqual(net.ev(0, "failed"), [])

    def test_unicast_lossy_with_bias(self):
        # receivers think the link is 4 dB better than it is: OLLA must pull it down
        net = SimNet(2, sinr=12.0, bias=4.0, noise=1.0, seed=3)
        net.run(0.6)
        rng = random.Random(3)
        sent = [(0, net.macs[0].send(1, p), p, 0) for p in payloads(rng, 300, 1, 3000, "l")]
        ok = net.run_until(lambda: len(net.ev(0, "done")) == 300, 120)
        self.assertTrue(ok, "only %d of 300 done" % len(net.ev(0, "done")))
        self.check_all(net, sent, lambda s, i: [1])
        olla = net.macs[1].peers[0].olla
        self.assertLess(olla, -2.0, "OLLA did not correct the bias (%.2f dB)" % olla)

    def test_both_directions_and_many_stations(self):
        sinr = [[25, 18, 9, 14, 21],
                [18, 25, 16, 6, 12],
                [9, 16, 25, 19, 11],
                [14, 6, 19, 25, 22],
                [21, 12, 11, 22, 25]]
        net = SimNet(5, sinr=sinr, seed=4, noise=0.8)
        net.run(1.0)
        rng = random.Random(4)
        sent = []
        dests = {}
        for k in range(400):
            src = rng.randrange(5)
            if rng.random() < 0.4:
                ds = [d for d in range(5) if d != src]
                sid = net.macs[src].send("all", payloads(rng, 1, 1, 1500, "m%d" % k)[0])
            else:
                d = rng.choice([x for x in range(5) if x != src])
                ds = [d]
                sid = net.macs[src].send(d, payloads(rng, 1, 1, 1500, "m%d" % k)[0])
            dests[(src, sid)] = ds
            sent.append((src, sid, None, 0))
            if k % 10 == 0:
                net.run(0.05)
        total = len(sent)
        ok = net.run_until(lambda: sum(len(net.ev(i, "done")) for i in range(5)) == total, 120)
        self.assertTrue(ok)
        # each SDU arrived exactly once at each destination
        for (src, sid), ds in dests.items():
            q = [e for e in net.events[src] if e[0] == "done" and e[1] == sid]
            self.assertEqual(len(q), 1)
        for j in range(5):
            seen = set()
            for e in net.received(j, reliable=True):
                key = (e[1], e[3])
                self.assertNotIn(key, seen, "duplicate delivery")
                seen.add(key)
        for i in range(5):
            self.assertEqual(net.ev(i, "failed"), [])

    def test_resegmentation_when_link_drops(self):
        net = SimNet(2, sinr=28.0, seed=6, noise=0.3)
        net.run(1.0)
        rng = random.Random(6)
        sent = [(0, net.macs[0].send(1, p), p, 0) for p in payloads(rng, 40, 20000, 40000, "r")]
        net.run(0.3)
        # the link drops by 18 dB in the middle of the transfer
        net.sinr = [[8.0, 8.0], [8.0, 8.0]]
        ok = net.run_until(lambda: len(net.ev(0, "done")) == 40, 300)
        self.assertTrue(ok, "only %d of 40 done" % len(net.ev(0, "done")))
        self.check_all(net, sent, lambda s, i: [1])
        self.assertGreater(net.macs[0].counters["retx_bytes"], 0)
        low = [m for i, m in net.mcs_used[-200:] if i == 0]
        self.assertLessEqual(max(low), 12)

    def test_sequence_number_wrap(self):
        net = SimNet(2, sinr=26.0, seed=7, noise=0.3)
        net.run(0.6)
        n = 5000
        for k in range(n):
            net.macs[0].send(1, b"%d" % k)
        ok = net.run_until(lambda: len(net.ev(0, "done")) == n, 300)
        self.assertTrue(ok, "only %d of %d done" % (len(net.ev(0, "done")), n))
        got = sorted(int(e[3]) for e in net.received(1, 0, True))
        self.assertEqual(got, list(range(n)))

    def test_peer_away_then_back(self):
        net = SimNet(3, sinr=20.0, seed=8)
        net.run(1.0)
        a = net.macs[0]
        net.alive[2] = False  # station 2 is switched off (silent and deaf)
        ids = [a.send([1, 2], b"group %d" % k) for k in range(20)]
        net.run(13.0)
        failed = {(e[1], e[2]) for e in net.ev(0, "failed")}
        for sid in ids:
            self.assertIn((sid, 2), failed)
        self.assertEqual(len([e for e in net.received(1, 0) if e[3].startswith(b"group")]), 20)
        net.alive[2] = True  # it comes back with its old state
        ids2 = [a.send([1, 2], b"again %d" % k) for k in range(20)]
        ok = net.run_until(lambda: all(("done", i) in net.events[0] for i in ids2), 20)
        self.assertTrue(ok)
        self.assertEqual(len([e for e in net.received(2, 0) if e[3].startswith(b"again")]), 20)

    def test_window_not_followed_yet(self):
        """Station 0 gives up 15 SDUs for station 1 (down for 10 s), then sends it a
        new one while its WINDOWs are lost. Station 1's report NACKs exactly 15 SNs
        and ends at the new window start: station 0 must not take that as station 1
        following the window, or station 1 waits for those SNs forever."""
        net = SimNet(2, sinr=20.0, seed=24)
        net.run(1.0)
        a = net.macs[0]
        net.sinr[0][1] = net.sinr[1][0] = -10.0  # they cannot hear each other
        lost = [a.send(1, b"lost %d" % k) for k in range(15)]
        net.run(12.0)
        self.assertTrue({(i, 1) for i in lost} <= {(e[1], e[2]) for e in net.ev(0, "failed")})
        net.sinr[0][1] = net.sinr[1][0] = 20.0
        net.drop = lambda i, j, tb: i == 0 and any(sp[0] == mc.WINDOW for sp in mc.parse_tb(tb[2])[1])
        a.send(1, b"new while the WINDOWs are lost")
        net.run(1.0)
        net.drop = None
        ok = net.run_until(lambda: net.macs[1].rx[0].next == a.tx[1].low_sn, 3.0)
        self.assertTrue(ok, "station 1 still waits at SN %d, window starts at %d" % (
            net.macs[1].rx[0].next, a.tx[1].low_sn))
        ids = [a.send(1, b"after %d" % k) for k in range(20)]
        ok = net.run_until(lambda: all(("done", i) in net.events[0] for i in ids), 10)
        self.assertTrue(ok)

    def test_one_way_link(self):
        """Station 0 hears station 1, but station 1 does not hear station 0: reliable
        SDUs from 0 to 1 must fail after a while instead of waiting forever."""
        net = SimNet(2, sinr=20.0, seed=30)
        net.run(1.0)
        a = net.macs[0]
        net.sinr[0][1] = -10.0
        ids = [a.send(1, b"into the void %d" % k) for k in range(5)]
        net.run(12.0)
        why = {e[1]: e[3] for e in net.ev(0, "failed")}
        for i in ids:
            self.assertEqual(why.get(i), "station does not hear us")
        self.assertTrue(a.peers[1].up)
        net.sinr[0][1] = 20.0
        ids = [a.send(1, b"heard again %d" % k) for k in range(5)]
        ok = net.run_until(lambda: all(("done", i) in net.events[0] for i in ids), 5)
        self.assertTrue(ok)

    def test_peer_restart(self):
        net = SimNet(2, sinr=20.0, seed=9)
        net.run(1.0)
        a = net.macs[0]
        for k in range(50):
            a.send(1, b"old %d " % k + bytes(3000))
        net.run(0.3)
        net.replace(1, seed=999)  # station 1 restarts: new epoch, empty state
        net.events[1] = []
        net.run(2.0)
        self.assertTrue(net.ev(0, "peer_restart"))
        for e in net.received(1):
            self.assertFalse(e[3].startswith(b"old"), "data of the old session delivered")
        ids = [a.send(1, b"new %d" % k) for k in range(30)]
        ok = net.run_until(lambda: all(("done", i) in net.events[0] for i in ids), 20)
        self.assertTrue(ok)
        got = [e[3] for e in net.received(1, 0) if e[3].startswith(b"new")]
        self.assertEqual(sorted(got), sorted(b"new %d" % k for k in range(30)))
        # and the restarted station can send to the old one
        b = net.macs[1]
        ids = [b.send(0, b"back %d" % k) for k in range(10)]
        ok = net.run_until(lambda: all(("done", i) in net.events[1] for i in ids), 20)
        self.assertTrue(ok)


class TestUnreliable(unittest.TestCase):
    def test_um_delivery_and_lifetime(self):
        net = SimNet(3, sinr=15.0, seed=10)
        net.run(1.0)
        a = net.macs[0]
        n = 300
        for k in range(n):
            a.send("all", b"v%03d" % k + bytes(60), port=9, reliable=False)
            net.step()
        net.run(1.0)
        for j in (1, 2):
            got = net.received(j, 0, False)
            self.assertGreater(len(got), 0.8 * n, "station %d got %d of %d" % (j, len(got), n))
            self.assertLessEqual(len(got), n)
        # a segmented unreliable SDU
        big = bytes(range(256)) * 20
        a.send([1], big, port=10, reliable=False)
        net.run(0.5)
        self.assertTrue(any(e[3] == big for e in net.received(1, 0, False)))
        # nobody up: unreliable SDUs expire
        net.alive[1] = net.alive[2] = False
        net.run(1.5)
        ids = [a.send("all", b"lost", reliable=False) for _ in range(5)]
        net.run(1.0)
        failed = {e[1] for e in net.ev(0, "failed")}
        self.assertTrue(set(ids) <= failed)


class TestLinkAdaptation(unittest.TestCase):
    def test_bler_near_target(self):
        for s in (7.0, 15.0, 23.0):
            net = SimNet(2, sinr=s, seed=int(s), noise=1.0, bias=-2.0)
            net.run(1.0)
            a = net.macs[0]
            for _ in range(3000):
                a.send(1, bytes(900))
            net.run(15.0)
            fails0, total0 = net.tb_fail, net.tb_total
            net.run(20.0)
            rate = (net.tb_fail - fails0) / max(1, net.tb_total - total0)
            self.assertGreater(rate, 0.03, "SINR %.0f dB: BLER %.3f" % (s, rate))
            self.assertLess(rate, 0.2, "SINR %.0f dB: BLER %.3f" % (s, rate))

    def test_light_traffic_uses_robust_mcs(self):
        net = SimNet(2, sinr=25.0, seed=12)
        net.run(1.0)
        net.mcs_used = []
        for k in range(20):
            net.macs[0].send(1, b"hi %d" % k)
            net.run(0.2)
        used = [m for i, m in net.mcs_used if i == 0]
        self.assertTrue(used)
        self.assertLessEqual(max(used), 5, used)


    def test_real_time_data_gets_robust_mcs(self):
        # voice-like traffic (20 ms frames, 0.15 s lifetime) while a file fills the TBs
        res = {}
        for life in (0.15, 0.5):
            net = SimNet(2, sinr=16.0, seed=21, noise=1.0, bias=-1.0)
            net.run(2.0)
            a = net.macs[0]
            for _ in range(400):
                a.send(1, bytes(1500))  # 600 kB: busy for the whole test
            net.run(5.0)  # link adaptation settles on the 10% target
            got0 = len(net.received(1, 0, False))
            n = 0
            for k in range(1000):  # 10 s
                if k % 2 == 0:
                    a.send(1, b"v%04d" % k + bytes(70), port=4, reliable=False, lifetime=life)
                    n += 1
                net.step()
            net.run(0.5)
            got = len(net.received(1, 0, False)) - got0
            res[life] = 1.0 - got / float(n)
        # 10% block errors with the normal lifetime, far fewer for real-time data
        self.assertGreater(res[0.5], 0.04, res)
        self.assertLess(res[0.15], 0.025, res)


class TestHalfDuplex(unittest.TestCase):
    def test_asks_when_it_helps_and_retries(self):
        # sinr[i][j] = SINR of station i at station j: station 1 hears 2 poorly in full duplex
        fd = [[30, 20, 20], [20, 30, 20], [20, -2.0, 30]]
        hd = [[40, 30, 30], [30, 40, 30], [30, 25.0, 40]]  # and fine in half duplex
        cfg = {"hd_retry": 10.0, "hd_retry_max": 10.0}
        net = SimNet(3, sinr=fd, hd_sinr=hd, seed=13, cfg=cfg)
        net.run(5.0)
        self.assertTrue(net.hd, "station 1 did not ask for half duplex")
        self.assertTrue(net.macs[1].hd_request)
        net.run(5.0)
        self.assertTrue(net.hd, "half duplex dropped although it helps")
        # after hd_retry it tries full duplex, finds the link still poor and asks again
        net.run(8.0)
        self.assertTrue(net.hd)
        # the link heals: after the next trial the network stays in full duplex
        net.sinr = [[30, 20, 20], [20, 30, 20], [20, 20, 30]]
        net.run(20.0)
        self.assertFalse(net.hd)
        # data still flows both ways over the formerly poor link
        ids = [net.macs[2].send(1, b"x%d" % k) for k in range(20)]
        ok = net.run_until(lambda: all(("done", i) in net.events[2] for i in ids), 10)
        self.assertTrue(ok)

    def test_releases_when_it_does_not_help(self):
        fd = [[30, 20, 20], [20, 30, 20], [20, -2.0, 30]]
        hd = [[40, 30, 30], [30, 40, 30], [30, -1.0, 40]]  # far away: half duplex does not help
        net = SimNet(3, sinr=fd, hd_sinr=hd, seed=14)
        net.run(4.0)
        net.run(4.0)
        self.assertFalse(net.hd, "kept half duplex that does not help")
        self.assertFalse(net.macs[1].hd_request)


class TestDuplexChoice(unittest.TestCase):
    """The weakest receive link decides: half duplex gives better SINR but 1/n of the frames."""

    @staticmethod
    def matrix(n, value, diag=40.0):
        return [[diag if i == j else value for j in range(n)] for i in range(n)]

    def test_five_stations_with_weak_full_duplex(self):
        # as on the Fake Air with 28 dB more path loss: self-interference caps full
        # duplex at a few dB, half duplex gives about 15 dB
        fd = self.matrix(5, 2.0)
        fd[3][1] = 0.5
        hd = self.matrix(5, 15.0)
        net = SimNet(5, sinr=fd, hd_sinr=hd, seed=21)
        net.run(8.0)
        self.assertTrue(net.hd, "did not switch to half duplex")
        net.run(30.0)
        self.assertTrue(net.hd, "left half duplex although it is better")
        ids = [net.macs[1].send("all", bytes(300)) for _ in range(30)]
        ok = net.run_until(lambda: all(("done", i) in net.events[1] for i in ids), 20)
        self.assertTrue(ok)

    def test_five_stations_moderate_links_stay_full(self):
        # 10 dB in full duplex (MCS 11, 341 B) beats even perfect half duplex (912/5 B)
        net = SimNet(5, sinr=self.matrix(5, 10.0), hd_sinr=self.matrix(5, 30.0), seed=22)
        net.run(20.0)
        self.assertFalse(net.hd)
        self.assertFalse(any(m.hd_request for m in net.macs), "asked although it cannot help")

    def test_two_stations_switch_earlier(self):
        # with two stations half duplex keeps half the frames: 912/2 B beats MCS 9 (301 B)
        net = SimNet(2, sinr=self.matrix(2, 8.0), hd_sinr=self.matrix(2, 30.0), seed=23)
        net.run(10.0)
        self.assertTrue(net.hd)

    def test_back_to_full_duplex_when_links_improve(self):
        cfg = {"hd_retry": 5.0, "hd_retry_max": 5.0}
        net = SimNet(3, sinr=self.matrix(3, 1.0), hd_sinr=self.matrix(3, 20.0), seed=24, cfg=cfg)
        net.run(6.0)  # asked at 2 s; the first full-duplex try comes at 7 s
        self.assertTrue(net.hd)
        net.sinr = self.matrix(3, 25.0)  # e.g. the stations moved closer together
        net.run(25.0)
        self.assertFalse(net.hd)


class TestScheduling(unittest.TestCase):
    def test_message_passes_file(self):
        """A chat message sent during a file transfer goes out at once."""
        net = SimNet(2, sinr=12.0, seed=21)
        net.run(1.0)
        a = net.macs[0]
        files = [bytes([k]) * 30000 for k in range(4)]
        fids = [a.send(1, f, port=3) for f in files]
        net.run(0.3)
        t0 = net.t
        msg = b"hello while a file is on its way"
        a.send(1, msg, port=1)
        ok = net.run_until(lambda: any(e[3] == msg for e in net.received(1, 0, True)), 2.0)
        self.assertTrue(ok, "the message did not arrive within 2 s")
        self.assertLess(net.t - t0, 0.15, "the message took %.2f s" % (net.t - t0))
        done = net.ev(0, "done")
        self.assertFalse(any(e[1] in fids[1:] for e in done), "files finished first")
        # the files still arrive, intact
        ok = net.run_until(lambda: len([e for e in net.ev(0, "done") if e[1] in fids]) == 4, 60)
        self.assertTrue(ok)
        got = [e[3] for e in net.received(1, 0, True)]
        for f in files:
            self.assertEqual(got.count(f), 1)

    def test_files_not_starved(self):
        """A stream of messages that fills every TB still lets a file through."""
        net = SimNet(2, sinr=12.0, seed=22, cfg={"bulk_starve": 0.2})
        net.run(1.0)
        a = net.macs[0]
        for k in range(600):
            a.send(1, bytes([k & 0xFF]) * 1000, port=1)
        big = bytes(range(256)) * 32
        fid = a.send(1, big, port=3)
        ok = net.run_until(lambda: any(e[1] == fid for e in net.ev(0, "done")), 12.0)
        self.assertTrue(ok, "the file was starved")
        short_done = len(net.ev(0, "done")) - 1
        self.assertLess(short_done, 600, "the messages were done before the file anyway")
        self.assertEqual([e[3] for e in net.received(1, 0, True)].count(big), 1)


    def test_long_file_between_messages_is_not_given_up(self):
        """While a long SDU is interleaved with messages, the receiver reports its
        unsent or in-flight tail as missing; that must not count as resends."""
        net = SimNet(2, sinr=6.0, seed=23, noise=1.0)
        net.run(1.0)
        a = net.macs[0]
        rng = random.Random(5)
        big = bytes(rng.getrandbits(8) for _ in range(60000))
        fid = a.send(1, big, port=3)
        for k in range(100):
            a.send(1, b"m%d:" % k + bytes(200), port=1)
            net.run(0.05)
        ok = net.run_until(lambda: any(e[1] == fid for e in net.ev(0, "done")), 60)
        self.assertEqual(net.ev(0, "failed"), [])
        self.assertTrue(ok, "the file was not done")
        self.assertEqual([e[3] for e in net.received(1, 0, True)].count(big), 1)
        self.assertEqual(len(net.received(1, 0, True)), 101)


class TestStress(unittest.TestCase):
    """Random traffic, outages, restarts and SINR changes; checks the invariants:
    reliable SDUs arrive intact and at most once, "acked" means the station really
    got it, an SDU is never both acked and failed for a station, and once the air
    is calm again every reliable SDU to a station that stayed reachable arrives."""

    def run_seed(self, seed, seconds=40.0, n=5):
        rng = random.Random(seed)
        base = [[rng.uniform(4.0, 28.0) for _ in range(n)] for _ in range(n)]
        net = SimNet(n, sinr=[row[:] for row in base], seed=seed, noise=rng.uniform(0.3, 1.5),
                     bias=rng.uniform(-3.0, 3.0), depth=rng.choice([1, 2, 3]))
        sent = {}  # (src, id) -> (payload, dests, reliable, session of each dest)
        session = [0] * n  # bumped when a station restarts
        counter = [0]
        net.run(1.0)
        t_end = net.t + seconds
        calm_from = t_end - 15.0
        while net.t < t_end:
            stormy = net.t < calm_from
            if stormy and rng.random() < 0.004:
                i = rng.randrange(n)
                if net.alive[i] and sum(net.alive) > 2:
                    net.alive[i] = False
                elif not net.alive[i]:
                    net.alive[i] = True
            if stormy and rng.random() < 0.001:
                i = rng.randrange(n)
                if net.alive[i]:
                    net.replace(i, seed=rng.randrange(1 << 30))
                    session[i] += 1
                    net.events[i].append(("restart",))
            if stormy and rng.random() < 0.01:
                i, j = rng.randrange(n), rng.randrange(n)
                net.sinr[i][j] = min(30.0, max(-3.0, base[i][j] + rng.uniform(-10.0, 6.0)))
            if not stormy:
                net.alive = [True] * n
                net.sinr = [row[:] for row in base]
            if rng.random() < 0.3:
                src = rng.randrange(n)
                if net.alive[src]:
                    m = net.macs[src]
                    reliable = rng.random() < 0.7
                    size = rng.choice([0, 1, 20, 100, 500, 1500, 4000, 12000])
                    counter[0] += 1  # every payload is unique
                    data = bytes([src]) + counter[0].to_bytes(4, "big") + bytes(
                        rng.getrandbits(8) for _ in range(size))
                    if rng.random() < 0.3:
                        dests = "all"
                    else:
                        dests = rng.sample([d for d in range(n) if d != src], rng.randint(1, n - 1))
                    try:
                        sid = m.send(dests, data, port=rng.randrange(16), reliable=reliable)
                    except mc.QueueFull:
                        sid = None
                    if sid is not None:
                        ds = [p.id for p in m.peers if p.up and p.id != src] if dests == "all" else dests
                        if dests == "all" and not reliable:
                            ds = [d for d in range(n) if d != src]
                        # unreliable "all" goes to every station id, present or not
                        expect = sorted(ds) if (dests != "all" or reliable) else [
                            d for d in range(mc.MAX_STATIONS) if d != src]
                        if expect != m.last_send_dests:
                            self.fail("last_send_dests %s, expected %s" % (m.last_send_dests, expect))
                        sent[(src, session[src], sid)] = (data, set(ds), reliable, {d: session[d] for d in ds})
            net.step()
        # let the queues drain in calm conditions (or give up after 5 minutes)
        def settled():
            done = [set() for _ in range(n)]
            for i in range(n):
                ev = net.events[i]
                k = max([x for x, e in enumerate(ev) if e[0] == "restart"], default=-1)
                for e in ev[k + 1:]:
                    if e[0] in ("acked", "failed"):
                        done[i].add((e[1], e[2]))
            for (src, ses, sid), (data, ds, reliable, dses) in sent.items():
                if not reliable or ses != session[src]:
                    continue
                for d in ds:
                    if dses[d] == session[d] and (sid, d) not in done[src]:
                        return False
            return True
        for _ in range(60):
            net.run(5.0)
            if settled():
                break
        self.drain_time = net.t - t_end
        return net, sent, session

    def check(self, net, sent, session, n=5):
        # deliveries per receiver (in its current session), by content
        got = [collections.Counter() for _ in range(n)]
        for j in range(n):
            ses = 0
            for e in net.events[j]:
                if e[0] == "restart":
                    ses += 1
                elif e[0] == "rx" and e[4] and ses == session[j]:
                    got[j][(e[1], e[3])] += 1
        def current(i):
            """Events of station i since its last restart (SDU ids start again at 1)."""
            ev = net.events[i]
            k = max([x for x, e in enumerate(ev) if e[0] == "restart"], default=-1)
            return ev[k + 1:]
        cur = [current(i) for i in range(n)]
        problems = []
        for (src, ses, sid), (data, ds, reliable, dses) in sent.items():
            if ses != session[src]:
                continue
            terminal = [e for e in cur[src] if e[0] in ("done", "sent") and e[1] == sid]
            if not reliable:
                # exactly one of "sent" and "failed" (expired)
                gone = [e for e in cur[src] if e[0] == "failed" and e[1] == sid]
                if len(terminal) + len(gone) != 1 or any(e[0] == "done" for e in terminal):
                    problems.append("unreliable SDU %d of %d: events %s" % (sid, src, terminal + gone))
                continue
            acked = {e[2] for e in cur[src] if e[0] == "acked" and e[1] == sid}
            failed = {e[2] for e in cur[src] if e[0] == "failed" and e[1] == sid}
            if any(e[0] == "sent" for e in terminal):
                problems.append("reliable SDU %d of %d got a sent event" % (sid, src))
            n_done = len(terminal)
            if ds and acked == ds and n_done != 1:
                problems.append("SDU %d of %d acked by all, %d done events" % (sid, src, n_done))
            if n_done and (acked != ds or failed):
                problems.append("SDU %d of %d done but acked %s failed %s of %s" % (sid, src, acked, failed, ds))
            for d in ds:
                c = got[d][(src, data)]
                if c > 1:
                    problems.append("SDU %d %d->%d delivered %d times" % (sid, src, d, c))
                if d in acked and d in failed:
                    problems.append("SDU %d %d->%d both acked and failed" % (sid, src, d))
                if d in acked and c == 0 and dses[d] == session[d]:
                    problems.append("SDU %d %d->%d acked but never delivered" % (sid, src, d))
                if d not in acked and d not in failed and dses[d] == session[d]:
                    problems.append("SDU %d %d->%d neither acked nor failed (size %d)" % (sid, src, d, len(data)))
        return problems

    def test_random_storms(self):
        bad = []
        for seed in range(1, 13):
            net, sent, session = self.run_seed(seed)
            probs = self.check(net, sent, session)
            if probs:
                bad.append("seed %d: %d problems, e.g. %s" % (seed, len(probs), probs[:3]))
            # the backlog of a storm drains in calm air within a reasonable time
            if self.drain_time > 120.0:
                bad.append("seed %d: queues took %.0f s to drain" % (seed, self.drain_time))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
