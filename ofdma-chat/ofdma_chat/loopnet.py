#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""An in-process stand-in for the MAC network, for tests and the demo mode.

Each station gets a LoopTransport with the MacClient interface (send, events). The
network behaves like the MAC as the app sees it: reliable SDUs reach every
destination exactly once (later when frames get lost), or fail with the MAC's
reasons; unreliable ones may get lost; stations can lose their radio (antenna)
or their whole MAC, and peers see peer_up/peer_down like on air.
"""

import collections
import heapq
import itertools
import random

GIVE_UP = 10.0  # the MAC gives reliable data up after a peer is down this long
PEER_TIMEOUT = 1.0


class LoopTransport:
    def __init__(self, net, station):
        self.net = net
        self.station = station
        self.q = collections.deque()
        self.connected = False
        self.status = None
        self._refs = itertools.count(1)

    def send(self, dest, data, port=0, reliable=True, lifetime=None, ref=None):
        if ref is None:
            ref = next(self._refs)
        self.net._send(self.station, dest, bytes(data), port, reliable, lifetime, ref)
        return ref

    def events(self, timeout=0.0, limit=100000):
        out = []
        while self.q and len(out) < limit:
            out.append(self.q.popleft())
        return out

    def request_status(self):
        self.net._status(self.station)

    def close(self):
        pass


class LoopNet:
    def __init__(self, clock, seed=1, latency=0.03, jitter=0.02, loss=0.0, n_max=5):
        self.clock = clock
        self.rng = random.Random(seed)
        self.latency = latency
        self.jitter = jitter
        self.loss = {}  # (src, dst) -> frame loss probability (default: self.default_loss)
        self.default_loss = loss
        self.n_max = n_max
        self.ports = {}  # station -> LoopTransport
        self.bytes = collections.Counter()  # (src, dst) -> bytes delivered (for the status report)
        self.radio = {}  # station -> bool (antenna on)
        self.mac_on = {}  # station -> bool (MAC running)
        self.epoch = {}
        self.heap = []  # (time, seq, kind, args)
        self.seq = itertools.count()
        self.held = []  # reliable SDUs waiting for a peer that is down: (deadline, item)
        self.peer_view = {}  # (a, b) -> a sees b up
        self.bytes = collections.Counter()

    # ------------------------------------------------------------------ control
    def attach(self, station):
        t = LoopTransport(self, station)
        self.ports[station] = t
        self.radio[station] = True
        self.mac_on[station] = True
        self.epoch[station] = self.rng.randrange(1, 4096)
        t.connected = True
        t.q.append({"op": "connected", "station": station, "epoch": self.epoch[station]})
        self._at(self.clock() + 0.05, "peers", ())
        return t

    def reconnect(self, station):
        """A new app process connects to the station's MAC (the old one quit): it gets
        a fresh transport, and "connected" once the MAC answers its hello."""
        t = LoopTransport(self, station)
        self.ports[station] = t
        if self.mac_on.get(station):
            t.connected = True
            t.q.append({"op": "connected", "station": station, "epoch": self.epoch[station]})
        return t

    def set_radio(self, station, on):
        self.radio[station] = bool(on)
        self._at(self.clock() + PEER_TIMEOUT if not on else self.clock() + 0.05, "peers", ())

    def set_mac(self, station, on):
        """The station's MAC (radio process) stops or starts again."""
        t = self.ports[station]
        self.mac_on[station] = bool(on)
        if not on:
            t.connected = False
            t.q.append({"op": "lost"})
        else:
            self.epoch[station] = self.rng.randrange(1, 4096)
            t.connected = True
            t.q.append({"op": "mac_restart", "station": station, "epoch": self.epoch[station]})
        self._at(self.clock() + (PEER_TIMEOUT if not on else 0.05), "peers", ())

    def up(self, s):
        return self.radio.get(s, False) and self.mac_on.get(s, False)

    def set_loss(self, src, dst, p):
        self.loss[(src, dst)] = p

    # ------------------------------------------------------------------ internals
    def _at(self, t, kind, args):
        heapq.heappush(self.heap, (t, next(self.seq), kind, args))

    def _lossp(self, a, b):
        return self.loss.get((a, b), self.default_loss)

    def _send(self, src, dest, data, port, reliable, lifetime, ref):
        t = self.ports[src]
        now = self.clock()
        if not self.mac_on.get(src):
            t.q.append({"op": "error", "ref": ref, "error": "MAC not running"})
            return
        if dest == "all":
            if reliable:
                ds = [s for s in self.ports if s != src and self.peer_view.get((src, s))]
            else:
                ds = [s for s in range(self.n_max) if s != src]
        elif isinstance(dest, int):
            ds = [dest]
        else:
            ds = sorted(set(int(d) for d in dest))
        ds = [d for d in ds if d != src]
        t.q.append({"op": "queued", "ref": ref, "id": ref, "dests": ds})
        if not ds:
            t.q.append({"op": "failed", "ref": ref, "id": ref, "dest": -1, "reason": "no destination"})
            return
        self.bytes[src] += len(data)
        state = {"left": set(ds), "failed": False}
        for d in ds:
            item = (src, d, data, port, reliable, lifetime, ref, state, now)
            self._deliver_later(item, now)

    def _deliver_later(self, item, now):
        src, d, data, port, reliable, lifetime, ref, state, t0 = item
        delay = self.latency + self.rng.random() * self.jitter + len(data) / 50000.0
        if reliable:
            p = self._lossp(src, d)
            while self.rng.random() < p and delay < 5.0:
                delay += 0.1  # a lost frame: resent after a STATUS
        self._at(now + delay, "deliver", item)

    def pump(self):
        now = self.clock()
        while self.heap and self.heap[0][0] <= now:
            _, _, kind, args = heapq.heappop(self.heap)
            if kind == "deliver":
                self._deliver(args, now)
            elif kind == "peers":
                self._update_peers()
        # reliable SDUs held for a peer that is down
        keep = []
        for deadline, item in self.held:
            src, d = item[0], item[1]
            if self.up(d) and self.up(src) and self.peer_view.get((src, d)):
                self._deliver_later(item, now)
            elif now >= deadline or not self.mac_on.get(src):
                self._fail(item, "station down")
            else:
                keep.append((deadline, item))
        self.held = keep

    def _deliver(self, item, now):
        src, d, data, port, reliable, lifetime, ref, state, t0 = item
        if not self.mac_on.get(src):
            return  # the sender's MAC died: its queue is gone
        if not (self.up(src) and self.up(d)):
            if reliable:
                self.held.append((now + GIVE_UP, item))
            return
        if not reliable:
            if lifetime is not None and now - t0 > lifetime + 0.1:
                return
            if self.rng.random() < self._lossp(src, d):
                return
        self.ports[d].q.append({"op": "rx", "src": src, "port": port, "reliable": reliable, "data": data})
        self.bytes[(src, d)] += len(data) + 8
        if reliable:
            st = self.ports[src]
            st.q.append({"op": "acked", "ref": ref, "id": ref, "dest": d})
            state["left"].discard(d)
            if not state["left"] and not state["failed"]:
                st.q.append({"op": "done", "ref": ref, "id": ref})
        else:
            state["left"].discard(d)
            if not state["left"]:
                self.ports[src].q.append({"op": "sent", "ref": ref, "id": ref})

    def _fail(self, item, reason):
        src, d, data, port, reliable, lifetime, ref, state, t0 = item
        state["failed"] = True
        state["left"].discard(d)
        if self.mac_on.get(src):
            self.ports[src].q.append({"op": "failed", "ref": ref, "id": ref, "dest": d, "reason": reason})

    def _update_peers(self):
        for a in self.ports:
            for b in self.ports:
                if a == b:
                    continue
                now_up = self.up(a) and self.up(b)
                was = self.peer_view.get((a, b), False)
                if now_up != was:
                    self.peer_view[(a, b)] = now_up
                    if self.mac_on.get(a):
                        self.ports[a].q.append({"op": "peer_up" if now_up else "peer_down", "station": b})

    def _status(self, station):
        """Shaped like the MAC bridge's status report (mac.Mac.report)."""
        links = []
        for s in self.ports:
            if s == station:
                continue
            p = self._lossp(s, station)
            sinr = round(26.0 - 40.0 * p + 1.5 * self.rng.random(), 2)
            mcs = max(0, min(27, int((sinr + 4) * 0.95)))
            links.append({"station": s, "up": bool(self.peer_view.get((station, s))), "sinr_db": sinr,
                          "mcs_in": mcs, "mcs_out": mcs, "their_sinr_db": sinr,
                          "rx_bytes": self.bytes[(s, station)], "tx_bytes": self.bytes[(station, s)],
                          "tb_ok": self.bytes[(s, station)] // 400, "tb_fail": 0})
        self.ports[station].q.append({
            "op": "status", "station": station, "epoch": self.epoch[station], "half_duplex": False,
            "half_duplex_mode": "auto", "asking_half_duplex": False,
            "phy": {"state": "locked", "coord": min(s for s in self.ports if self.up(s)) if any(
                self.up(s) for s in self.ports) else station, "half_duplex": False},
            "links": links, "queued_bytes": 0})
