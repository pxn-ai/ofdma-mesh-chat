#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Test traffic for the MAC, sent and checked through the apps' ZeroMQ bridge.

It sends what the chat app and the games will send, from every station:

    chat   reliable, 20-400 bytes, to one station
    group  reliable, 20-400 bytes, to several stations or "all"
    file   reliable, 2-16 kB, to one station (a photo in pieces)
    game   unreliable, 30-120 bytes, to "all", 20 per second, 0.25 s lifetime

and checks every message: arrived intact, at most once, "acked" only when it
really arrived, and every reliable message either acked or reported failed
(with a reason that matches what happened to the stations).

Used by ofdma_sim.py --mac; works with real radios too (one TrafficTest per
computer can only check its own stations, so run it where all stations' app
ports are reachable).
"""

import collections
import random
import struct
import threading
import time
import zlib

from .mac_client import MacClient

MAGIC = b"OT"
HDR = struct.Struct(">2sBBIdI")  # magic, src, kind, seq, time sent, crc32 of the rest
KINDS = ("chat", "group", "file", "game")
RELIABLE = {"chat": True, "group": True, "file": True, "game": False}
# messages per second per station at load 1, and sizes
RATES = {"chat": 1.0, "group": 0.5, "file": 0.2, "game": 20.0}
SIZES = {"chat": (20, 400), "group": (20, 400), "file": (2000, 16000), "game": (30, 120)}
GAME_LIFETIME = 0.25


def make_payload(rng, src, kind, seq, size):
    body = bytes(rng.getrandbits(8) for _ in range(max(0, size - HDR.size)))
    return HDR.pack(MAGIC, src, KINDS.index(kind), seq, time.time(), zlib.crc32(body)) + body


def parse_payload(data):
    """(src, kind, seq, t_sent) or None when the payload is damaged."""
    if len(data) < HDR.size:
        return None
    magic, src, k, seq, t, crc = HDR.unpack_from(data, 0)
    if magic != MAGIC or k >= len(KINDS) or zlib.crc32(data[HDR.size:]) != crc:
        return None
    return src, KINDS[k], seq, t


def percentiles(xs, ps=(50, 95, 100)):
    if not xs:
        return [None] * len(ps)
    xs = sorted(xs)
    return [xs[min(len(xs) - 1, int(round(p / 100.0 * (len(xs) - 1))))] for p in ps]


class Sdu:
    __slots__ = ("src", "seq", "kind", "reliable", "t_send", "size", "dests", "epoch", "mac_id",
                 "acked", "failed", "failed_t", "done", "sent", "error", "rx", "queued_t", "reachable")

    def __init__(self, src, seq, kind, t_send, size):
        self.src, self.seq, self.kind, self.t_send, self.size = src, seq, kind, t_send, size
        self.reliable = RELIABLE[kind]
        self.dests = None  # from the MAC's "queued" answer
        self.epoch = None  # MAC session that queued it
        self.mac_id = None
        self.acked = {}  # dest -> time
        self.failed = {}  # dest -> reason (-1: all)
        self.failed_t = {}  # dest -> time
        self.done = None
        self.sent = None
        self.error = None
        self.rx = {}  # dest -> list of (time, receiver's MAC epoch)
        self.queued_t = None
        self.reachable = ()  # stations running with their antenna on when it was sent


class TrafficTest:
    def __init__(self, n, app_base_port=56100, host="127.0.0.1", seed=1, load=1.0,
                 kinds=KINDS, log=print):
        self.n = n
        self.base = app_base_port
        self.host = host
        self.rng = random.Random(seed)
        self.load = load
        self.kinds = [k for k in kinds if k in KINDS]
        self.log = log
        self.lock = threading.Lock()
        self.clients = {}
        self.running = {}  # station -> process running (as far as the test knows)
        self.antenna_on = [True] * n
        self.sessions = collections.defaultdict(list)  # station -> [(epoch, t_from, t_to)]
        self.epoch = {}  # station -> epoch of its current MAC (None = not connected)
        self.sdus = {}  # seq -> Sdu
        self.seq = 0
        self.next_send = {}  # (station, kind) -> time
        self.history = []  # (time, what, station)
        self.status = {}  # station -> last status report
        self.unexpected = []  # damaged payloads, wrong sources, unknown SDUs
        self.events = collections.Counter()
        self.generating = True

    # ------------------------------------------------------------------ stations
    def start_station(self, i):
        with self.lock:
            self.running[i] = True
            self.history.append((time.time(), "start", i))
        if i not in self.clients:
            self.clients[i] = MacClient(self.host, self.base + i, name="traffic-test",
                                        callback=lambda ev, i=i: self._on_event(i, ev))

    def stop_station(self, i):
        now = time.time()
        with self.lock:
            self.running[i] = False
            self.history.append((now, "stop", i))
            self._end_session(i, now)

    def antenna(self, i, on):
        with self.lock:
            self.antenna_on[i] = on
            self.history.append((time.time(), "on" if on else "off", i))

    def close(self):
        for c in self.clients.values():
            c.close()

    def _end_session(self, i, now):
        if self.epoch.get(i) is not None:
            ep, t0, _ = self.sessions[i][-1]
            self.sessions[i][-1] = (ep, t0, now)
            self.epoch[i] = None

    # ------------------------------------------------------------------ sending
    def tick(self):
        """Send whatever is due (call often, e.g. every 20 ms)."""
        if not self.generating:
            return
        now = time.time()
        for i in range(self.n):
            with self.lock:
                ok = self.running.get(i) and self.epoch.get(i) is not None
                st = self.status.get(i) or {}
            if not ok:
                continue
            up = [l["station"] for l in st.get("links", []) if l.get("up")]
            alive = [d for d in range(self.n) if d != i and self.running.get(d)]
            for kind in self.kinds:
                rate = RATES[kind] * self.load
                key = (i, kind)
                t = self.next_send.get(key)
                if t is None:
                    t = now + self.rng.expovariate(rate)
                    self.next_send[key] = t
                while t <= now:
                    t += self.rng.expovariate(rate)
                    self._send_one(i, kind, up, alive)
                self.next_send[key] = t

    def _send_one(self, i, kind, up, alive):
        rng = self.rng
        if kind in ("chat", "file"):
            if not alive:
                return
            dest = rng.choice(alive)
        elif kind == "group":
            if len(alive) >= 2 and rng.random() < 0.6:
                dest = sorted(rng.sample(alive, rng.randint(2, len(alive))))
            else:
                dest = "all"
            if dest == "all" and not up:
                return  # nobody up: the MAC would only answer "no destination"
        else:
            dest = "all"
        size = rng.randint(*SIZES[kind])
        with self.lock:
            self.seq += 1
            seq = self.seq
        data = make_payload(rng, i, kind, seq, size)
        s = Sdu(i, seq, kind, time.time(), len(data))
        with self.lock:
            s.reachable = tuple(d for d in alive if self.antenna_on[d] and self.epoch.get(d) is not None) \
                if self.antenna_on[i] else ()
            self.sdus[seq] = s
        self.clients[i].send(dest, data, port=KINDS.index(kind) + 1, reliable=s.reliable,
                             lifetime=None if s.reliable else GAME_LIFETIME, ref=seq)

    # ------------------------------------------------------------------ events
    def _on_event(self, i, ev):
        now = time.time()
        op = ev.get("op")
        with self.lock:
            self.events[op] += 1
            if op in ("connected", "mac_restart"):
                if self.epoch.get(i) is not None:
                    self._end_session(i, now)
                self.epoch[i] = ev.get("epoch")
                self.sessions[i].append((ev.get("epoch"), now, None))
                self.history.append((now, "mac %s epoch %s" % (op, ev.get("epoch")), i))
                return
            if op == "lost":
                self._end_session(i, now)
                return
            if op == "status":
                self.status[i] = ev
                return
            if op == "rx":
                p = parse_payload(ev.get("data", b""))
                if p is None:
                    self.unexpected.append((now, i, "damaged payload from %s" % ev.get("src")))
                    return
                src, kind, seq, _t = p
                s = self.sdus.get(seq)
                if s is None or s.src != src or src != ev.get("src"):
                    self.unexpected.append((now, i, "SDU %d from %s: unknown or wrong source %s" % (
                        seq, src, ev.get("src"))))
                    return
                s.rx.setdefault(i, []).append((now, self.epoch.get(i)))
                return
            ref = ev.get("ref")
            s = self.sdus.get(ref) if isinstance(ref, int) else None
            if s is None:
                return
            if op == "queued":
                s.mac_id, s.dests, s.epoch, s.queued_t = ev.get("id"), ev.get("dests"), ev.get("epoch"), now
            elif op == "error":
                s.error = ev.get("error")
            elif op == "acked":
                s.acked[ev["dest"]] = now
            elif op == "failed":
                s.failed[ev.get("dest", -1)] = ev.get("reason")
                s.failed_t[ev.get("dest", -1)] = now
            elif op == "done":
                s.done = now
            elif op == "sent":
                s.sent = now

    # ------------------------------------------------------------------ results
    def unresolved(self):
        """Reliable SDUs of a still running MAC session that wait for an answer."""
        with self.lock:
            return [s for s in self.sdus.values() if s.reliable and self._waiting(s)]

    def _waiting(self, s):
        if s.error is not None:
            return False
        if s.dests is None:
            # no answer yet: waiting, unless the sender has gone meanwhile
            return self.epoch.get(s.src) is not None
        if s.epoch != self.epoch.get(s.src):
            return False  # its MAC session ended: lost with the sender
        if -1 in s.failed:
            return False
        return any(d not in s.acked and d not in s.failed for d in s.dests)

    def _disturbed(self, d, t_from, t_to):
        """Was station d down at t_from, or did it stop, restart or lose its
        antenna between t_from and t_to (from the recorded history)?"""
        running, antenna = False, True
        for t, what, i in self.history:
            if i != d:
                continue
            if t < t_from - 1.0:
                if what == "start":
                    running = True
                elif what == "stop":
                    running = False
                elif what in ("on", "off"):
                    antenna = what == "on"
            elif t <= t_to + 1.0 and (what in ("stop", "off", "start", "on") or what.startswith("mac mac_restart")):
                return True
        return not running or not antenna

    def dump(self, path):
        """Write every message and the event history as JSON (for analysis)."""
        import json

        with self.lock:
            rows = [{
                "src": s.src, "seq": s.seq, "kind": s.kind, "t_send": s.t_send, "size": s.size,
                "dests": s.dests, "epoch": s.epoch, "error": s.error, "reachable": list(s.reachable),
                "acked": {str(k): v for k, v in s.acked.items()},
                "failed": {str(k): [v, s.failed_t.get(k)] for k, v in s.failed.items()},
                "done": s.done, "sent": s.sent,
                "rx": {str(k): v for k, v in s.rx.items()},
            } for s in self.sdus.values()]
            hist = list(self.history)
        with open(path, "w") as f:
            json.dump({"sdus": rows, "history": hist}, f)

    def report(self):
        """(lines of text, list of problems, summary dict)."""
        with self.lock:
            sdus = list(self.sdus.values())
            unexpected = list(self.unexpected)
        problems = []
        lines = []
        lat = collections.defaultdict(list)  # kind -> first-arrival latency
        ack_lat = collections.defaultdict(list)
        count = collections.Counter()
        reasons = collections.Counter()
        pair_ok = collections.Counter()
        pair_all = collections.Counter()
        delivered_bytes = 0
        acked_n = 0
        for t, i, what in unexpected:
            problems.append("station %d: %s" % (i, what))
        for s in sdus:
            count[s.kind] += 1
            if s.error is not None:
                count["rejected " + s.error[:40]] += 1
                continue
            if s.dests is None:
                count["no answer (sender stopped)"] += 1
                continue
            for d, rx in s.rx.items():
                delivered_bytes += s.size
                lat[s.kind].append(rx[0][0] - s.t_send)
                if s.reliable and len(rx) > 1:
                    problems.append("%s SDU %d %d->%d delivered %d times" % (s.kind, s.seq, s.src, d, len(rx)))
                if d not in s.dests:
                    problems.append("%s SDU %d %d->%d: station was not a destination %s" % (
                        s.kind, s.seq, s.src, d, s.dests))
            if not s.reliable:
                # counted only towards stations that were there and could hear
                end = s.t_send + GAME_LIFETIME + 0.5
                for d in s.dests:
                    if d not in s.reachable or self._disturbed(d, s.t_send, end) or self._disturbed(
                            s.src, s.t_send, end):
                        continue
                    pair_all[(s.src, d)] += 1
                    if d in s.rx:
                        pair_ok[(s.src, d)] += 1
                if s.sent is None and not s.failed:
                    count["game still queued"] += 1
                continue
            lost_with_sender = s.epoch != self.epoch.get(s.src)
            for d in s.dests:
                got = d in s.rx
                if d in s.acked:
                    ack_lat[s.kind].append(s.acked[d] - s.t_send)
                    if not got:
                        problems.append("%s SDU %d %d->%d acked but never arrived" % (s.kind, s.seq, s.src, d))
                    if d in s.failed:
                        problems.append("%s SDU %d %d->%d acked and failed" % (s.kind, s.seq, s.src, d))
                    acked_n += 1
                elif d in s.failed or -1 in s.failed:
                    why = s.failed.get(d, s.failed.get(-1))
                    reasons[why] += 1
                    end = s.failed_t.get(d, s.failed_t.get(-1))
                    if not self._disturbed(d, s.t_send, end) and not self._disturbed(s.src, s.t_send, end):
                        problems.append("%s SDU %d %d->%d failed (%s) although both stations ran" % (
                            s.kind, s.seq, s.src, d, why))
                elif lost_with_sender:
                    count["lost with the sender's MAC"] += 1
                else:
                    problems.append("%s SDU %d %d->%d (%d bytes) neither acked nor failed" % (
                        s.kind, s.seq, s.src, d, s.size))
            all_acked = all(d in s.acked for d in s.dests) and s.dests
            if s.done is not None and not all_acked:
                problems.append("%s SDU %d of %d: done without every station acking" % (s.kind, s.seq, s.src))
            if all_acked and s.done is None and not lost_with_sender:
                problems.append("%s SDU %d of %d: acked by all but no done" % (s.kind, s.seq, s.src))
        lines.append("messages sent: " + ", ".join("%s %d" % (k, count[k]) for k in KINDS if count[k]))
        extra = [k for k in count if k not in KINDS]
        if extra:
            lines.append("  " + ", ".join("%s: %d" % (k, count[k]) for k in sorted(extra)))
        lines.append("  reliable deliveries acked: %d" % acked_n)
        if reasons:
            lines.append("  failed deliveries by reason: " + ", ".join(
                "%s %d" % (k, v) for k, v in reasons.most_common()))
        for k in KINDS:
            if lat[k]:
                p50, p95, mx = percentiles(lat[k])
                line = "  %-5s arrival latency median %.0f ms, 95%% %.0f ms, max %.0f ms" % (
                    k, 1e3 * p50, 1e3 * p95, 1e3 * mx)
                if ack_lat[k]:
                    a50, a95, _ = percentiles(ack_lat[k])
                    line += "; acked after median %.0f ms, 95%% %.0f ms" % (1e3 * a50, 1e3 * a95)
                lines.append(line)
        if pair_all:
            worst = min(pair_ok[k] / pair_all[k] for k in pair_all)
            tot = sum(pair_ok.values()) / max(1, sum(pair_all.values()))
            lines.append("  game messages (unreliable) arrived: %.2f%% overall, worst pair %.2f%%" % (
                100 * tot, 100 * worst))
        else:
            worst = tot = None
        lines.append("  delivered %.2f MB in total" % (delivered_bytes / 1e6))
        summary = {
            "count": dict(count),
            "failed_reasons": dict(reasons),
            "latency_ms": {k: [None if x is None else round(1e3 * x, 1) for x in percentiles(v)]
                           for k, v in lat.items()},
            "ack_latency_ms": {k: [None if x is None else round(1e3 * x, 1) for x in percentiles(v)]
                               for k, v in ack_lat.items()},
            "game_delivery": tot,
            "game_worst_pair": worst,
            "problems": len(problems),
        }
        return lines, problems, summary
