"""N chat engines over the stand-in network, on a simulated clock."""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from ofdma_chat.engine import ChatEngine, ALL  # noqa: E402
from ofdma_chat.loopnet import LoopNet  # noqa: E402
from ofdma_chat.store import Store  # noqa: E402


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Sim:
    def __init__(self, n=5, seed=1, loss=0.0, names=None, dt=0.02):
        self.clock = Clock()
        self.dt = dt
        self.dir = tempfile.mkdtemp(prefix="chatsim")
        self.net = LoopNet(self.clock, seed=seed, loss=loss)
        self.engines = []
        self.events = [[] for _ in range(n)]
        for i in range(n):
            self.engines.append(self._make(i, seed))
            self.engines[i].set_profile(name=(names or {}).get(i, "Station %d" % i))

    def _make(self, i, seed, t=None):
        st = Store(os.path.join(self.dir, "s%d" % i, "chat.db"))
        t = t or self.net.attach(i)
        e = ChatEngine(st, t, clock=self.clock, seed=seed * 100 + i,
                       blob_dir=os.path.join(self.dir, "s%d" % i, "blobs"))
        e.add_listener(lambda *a, i=i: self.events[i].append(a))
        return e

    def restart_app(self, i):
        """The chat app of station i quits and starts again (same database)."""
        self.engines[i].store.close()
        self.engines[i] = self._make(i, 999, t=self.net.reconnect(i))

    def step(self):
        self.clock.t = round(self.clock.t + self.dt, 6)
        self.net.pump()
        for i, e in enumerate(self.engines):
            if self.alive(i):
                e.tick()

    def alive(self, i):
        return True

    def run(self, seconds):
        for _ in range(int(round(seconds / self.dt))):
            self.step()

    def run_until(self, cond, limit):
        end = self.clock.t + limit
        while self.clock.t < end:
            self.step()
            if cond():
                return True
        return False

    def iid(self, i):
        return self.engines[i].iid

    def close(self):
        for e in self.engines:
            e.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # ------------------------------------------------------------------ comparisons
    def history(self, i, cid):
        """What station i shows in a chat, comparable between stations."""
        e = self.engines[i]
        out = []
        for m in e.store.messages(cid, limit=100000):
            reactions = {k: sorted(o for o, (on, t) in v.items() if on) for k, v in m["reactions"].items()}
            reactions = {k: v for k, v in reactions.items() if v}
            votes = {o: v[0] for o, v in m["votes"].items()}
            out.append((m["origin"], m["n"], round(m["ts"], 3), m["kind"], m["text"], m["deleted"],
                        m["pinned"], tuple(sorted((k, tuple(v)) for k, v in reactions.items())),
                        tuple(sorted((k, tuple(v)) for k, v in votes.items())),
                        (m["att"] or {}).get("f")))
        return out

    def events_of(self, i, cid):
        return set((o, n) for o, n, *_ in self.engines[i].store.events_after(cid, {}))
