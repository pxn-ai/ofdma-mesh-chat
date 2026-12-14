#!/usr/bin/env python3
"""End-to-end test of the chat over the real radio stack, in simulation.

It starts the Fake Air hub and N fake E200 stations (GNU Radio flowgraphs with
the OFDMA PHY and the MAC, each in its own process, as on N computers), and N
chat engines that reach their station's MAC over ZeroMQ exactly as the chat app
does. Then it plays a scripted day in the mesh:

  - hellos on "Everyone", direct chats, a group with replies, reactions, an
    edit, a delete, a pin, a poll with votes
  - a picture, a voice note and a 300 kB file (downloaded by two stations)
  - station 3's antenna off for 20 s while the others keep writing to it, and
    station 3 writes while it is cut off
  - station 2's radio process killed and started again 12 s later
  - station 4's chat app restarted (same database)
  - group changes: rename, admin, remove and add back a member, one leaves
  - a minute of random chat from everyone
  - a voice call between the first two stations (synthetic voices, 12 s)

and checks that every station ends with the same history in every chat it is
in, the same group state, and intact files, and reports message latencies.

Needs RadioConda with gr-ofdma_mesh installed (ofdma_fake_air.py and
ofdma_station.py next to the Python executable or on PATH).

    python3 tests/e2e_fake_air.py                 # 5 stations, about 4 minutes
    python3 tests/e2e_fake_air.py --stations 3 --chat-time 20
"""

import argparse
import collections
import hashlib
import json
import os
import random
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ofdma_chat.engine import ALL, ChatEngine  # noqa: E402
try:
    import numpy as np  # noqa: E402
    from ofdma_chat import calls, voice  # noqa: E402
except ImportError:  # no numpy: no voice call test
    calls = voice = None
from ofdma_chat.mac_client import MacClient  # noqa: E402
from ofdma_chat.store import Store  # noqa: E402

NAMES = ["Pasan", "Nova", "Kai", "Mira", "Orion"]


def _loadavg():
    try:
        return os.getloadavg()
    except OSError:
        return None


def find_script(name):
    for d in (os.path.dirname(sys.executable), *os.environ.get("PATH", "").split(os.pathsep)):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    raise SystemExit("%s not found: install gr-ofdma_mesh (gr-ofdma_mesh/build.sh) and activate RadioConda" % name)


class Proc:
    """A child process whose output goes to a log file."""

    def __init__(self, name, cmd, logpath, stdin=False, on_line=None):
        self.name = name
        self.logpath = logpath
        self.on_line = on_line
        self.log = open(logpath, "a", buffering=1)
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                                  text=True, bufsize=1)
        self.lines = []
        self.t = threading.Thread(target=self._pump, daemon=True)
        self.t.start()

    def _pump(self):
        for line in self.p.stdout:
            self.log.write(line)
            self.lines.append(line.rstrip("\n"))
            if self.on_line is not None:
                self.on_line(time.time(), line)

    def send(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()

    def alive(self):
        return self.p.poll() is None

    def stop(self, timeout=10.0):
        if self.alive():
            self.p.send_signal(signal.SIGTERM)
            try:
                self.p.wait(timeout)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.t.join(2.0)
        self.log.close()
        return self.p.returncode


class Station:
    """One computer: its radio process (PHY + MAC) and its chat engine."""

    def __init__(self, i, run):
        self.i = i
        self.run = run
        self.dir = os.path.join(run.dir, "station%d" % i)
        os.makedirs(self.dir, exist_ok=True)
        self.radio = None
        self.radio_runs = 0
        self.engine = None
        self.client = None
        self.seen = {}  # (cid, origin, n) -> first time this engine had it

    def start_radio(self):
        cmd = [sys.executable, self.run.station_py, "--id", str(self.i), "--radio", "fake",
               "--base-port", str(self.run.air_port), "--mac",
               "--app-port", str(self.run.app_port + self.i), "--print-interval", "5"]
        self.radio = Proc("radio %d" % self.i, cmd, os.path.join(self.dir, "radio.log"))
        self.radio_runs += 1

    def stop_radio(self):
        if self.radio is not None:
            self.radio.stop()
            self.radio = None

    def start_app(self):
        self.store = Store(os.path.join(self.dir, "chat.db"))
        self.client = MacClient(port=self.run.app_port + self.i, ports=[1, 2, 3, 4], name="chat")
        logf = open(os.path.join(self.dir, "chat.log"), "a", buffering=1)
        self.logf = logf
        self.engine = ChatEngine(self.store, self.client, blob_dir=os.path.join(self.dir, "files"),
                                 log=lambda s: logf.write("%.3f %s\n" % (time.time(), s)), seed=self.i + 1)
        self.engine.add_listener(self._on_event)
        self.cm = calls.CallManager(self.engine) if calls is not None else None
        if self.engine.profile.get("name") != NAMES[self.i]:
            self.engine.set_profile(name=NAMES[self.i], color=str(self.i))

    def stop_app(self):
        self.client.close()
        self.store.close()
        self.logf.close()
        self.engine = None

    def _on_event(self, what, *a):
        if what == "message":
            key = (a[0], int(a[1]), int(a[2]))
            self.seen.setdefault(key, time.time())


class Run:
    def __init__(self, args):
        self.args = args
        self.n = args.stations
        self.dir = args.logdir or tempfile.mkdtemp(prefix="chat_e2e_")
        os.makedirs(self.dir, exist_ok=True)
        self.air_port = args.air_port
        self.app_port = args.app_port
        self.station_py = find_script("ofdma_station.py")
        self.hub_py = find_script("ofdma_fake_air.py")
        self.st = [Station(i, self) for i in range(self.n)]
        self.rng = random.Random(args.seed)
        self.sent = {}  # (cid, origin, n) -> (time, sender index, members at send)
        self.files = {}  # fid -> bytes
        self.problems = []
        self.phase = "scenario"
        self.t0 = None
        self.log_lines = []
        self.air_marks = []  # (wall time, air seconds, speed) from the hub's status lines
        self.random_span = None  # (wall start, wall end) of the random chat
        self.load = {}

    # ------------------------------------------------------------------ helpers
    AIR_LINE = re.compile(r"air ([0-9.]+) s \(([0-9.]+)x real time\)")

    def _hub_line(self, wall, line):
        m = self.AIR_LINE.search(line)
        if m:
            self.air_marks.append((wall, float(m.group(1)), float(m.group(2))))

    def air_at(self, wall):
        """The Fake Air's clock (seconds of simulated air) at a wall-clock time, from the hub's
        status lines. When the machine is too busy the air runs slower than real time, and
        delays measured on the wall clock are stretched; on the air clock they are what real
        radios (which never wait) would see."""
        marks = self.air_marks
        if not marks:
            return wall
        if wall <= marks[0][0]:
            return marks[0][1] - (marks[0][0] - wall)
        if wall >= marks[-1][0]:
            return marks[-1][1] + (wall - marks[-1][0])
        lo, hi = 0, len(marks) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if marks[mid][0] <= wall:
                lo = mid
            else:
                hi = mid
        (w0, a0, _), (w1, a1, _) = marks[lo], marks[hi]
        return a0 + (a1 - a0) * (wall - w0) / max(w1 - w0, 1e-9)

    def say(self, text):
        line = "[%6.1fs] %s" % (time.time() - (self.t0 or time.time()), text)
        print(line, flush=True)
        self.log_lines.append(line)

    def e(self, i):
        return self.st[i].engine

    def iid(self, i):
        return self.st[i].engine.iid

    def pump(self, seconds):
        end = time.time() + seconds
        while True:
            for s in self.st:
                if s.engine is not None:
                    s.engine.tick()
            if time.time() >= end:
                return
            time.sleep(0.02)

    def pump_until(self, cond, limit):
        end = time.time() + limit
        while time.time() < end:
            self.pump(0.1)
            if cond():
                return True
        return False

    def send(self, i, cid, text, **kw):
        key = self.e(i).send_text(cid, text, **kw)
        self.sent[key] = (time.time(), i, set(self.e(i).members(cid)), self.phase)
        self.st[i].seen.setdefault(key, time.time())
        return key

    # ------------------------------------------------------------------ the run
    def start(self):
        hub_cmd = [sys.executable, self.hub_py, "--stations", str(self.n), "--base-port", str(self.air_port),
                   "--bind", "127.0.0.1", "--seed", str(self.args.seed), "--stdin-commands", "--verbose",
                   "--status-interval", "1"]
        if self.args.loss:
            hub_cmd += ["--loss", str(self.args.loss)]
        self.hub = Proc("hub", hub_cmd, os.path.join(self.dir, "hub.log"), stdin=True, on_line=self._hub_line)
        end = time.time() + 30
        while not any("Fake Air running" in ln for ln in self.hub.lines):
            if not self.hub.alive() or time.time() > end:
                raise SystemExit("the Fake Air hub did not start; see %s" % self.hub.logpath)
            time.sleep(0.05)
        for s in self.st:
            s.start_radio()
            time.sleep(0.3)
        for s in self.st:
            s.start_app()
        self.t0 = time.time()
        self.say("logs in %s" % self.dir)
        ok = self.pump_until(self.everyone_sees_everyone, 90)
        if not ok:
            raise SystemExit("the stations did not all find each other within 90 s; see %s" % self.dir)
        self.say("all %d stations connected and see each other" % self.n)

    def everyone_sees_everyone(self):
        for s in self.st:
            e = s.engine
            if e is None or not e.connected or e.station is None:
                return False
            for o in self.st:
                if o is not s and not e.is_present(o.engine.iid):
                    return False
        return True

    def scenario(self):
        n = self.n
        last = n - 1
        # hellos and direct chats
        for i in range(n):
            self.send(i, ALL, "Hello from %s 👋" % NAMES[i])
            self.pump(0.2)
        d12 = self.e(1).open_direct(self.iid(2 % n))
        self.send(1, d12, "Kai, ready for a game later?")
        d30 = self.e(last).open_direct(self.iid(0))
        self.send(last, d30, "Ping from the far side of the room")
        self.pump(1.0)
        # a group with everyone
        gid = self.e(0).create_group("Radio Club", [self.iid(i) for i in range(n)], icon="📻",
                                     about="Five E200s, one mesh")
        self.gid = gid
        ok = self.pump_until(lambda: all(self.e(i).store.chat(gid) is not None for i in range(n)), 15)
        self.say("group created, at every station: %s" % ok)
        k1 = self.send(1, gid, "Welcome to the club 📻")
        k2 = self.send(2, gid, "Full duplex works on my side", reply=list(k1[1:]))
        self.pump(0.5)
        self.e(0).react(gid, k1[1:], "🎉")
        self.e(3 % n).react(gid, k2[1:], "👍")
        k3 = self.send(1, gid, "Meetnig at 8")
        self.pump(0.3)
        self.e(1).edit(gid, k3[1:], "Meeting at 8")
        k4 = self.send(last, gid, "oops, wrong chat")
        self.pump(0.3)
        self.e(last).delete(gid, k4[1:])
        self.e(0).pin(gid, k3[1:])
        poll = self.e(2 % n).send_poll(gid, "Which game first?", ["Ludo", "Arena battle"])
        self.pump(0.5)
        for i in range(n):
            self.e(i).vote(gid, poll[1:], [i % 2])
        self.pump(2.0)
        # files: a picture and a voice note are pushed with their message, a big file is fetched
        rng = random.Random(7)
        pic = bytes(rng.getrandbits(8) for _ in range(40000))
        voice = bytes(rng.getrandbits(8) for _ in range(30000))
        big = bytes(rng.getrandbits(8) for _ in range(300000))
        kp = self.e(3 % n).send_file(gid, pic, kind="image", name="antenna.jpg", mime="image/jpeg",
                                     meta={"w": 400, "h": 300, "th": b"\xff\xd8thumb"})
        kv = self.e(last).send_file(gid, voice, kind="voice", name="voice.opus", mime="audio/ogg",
                                    meta={"du": 3.2})
        kb = self.e(1).send_file(ALL, big, kind="file", name="flowgraph.zip", mime="application/zip")
        for k, data in ((kp, pic), (kv, voice), (kb, big)):
            self.sent[k] = (time.time(), [i for i in range(n) if self.iid(i) == k[1]][0],
                            set(self.e(0).members(k[0])), "files")
            self.files[hashlib.sha256(data).hexdigest()[:32]] = data
        self.big_key = kb
        self.pump(3.0)
        for i in (0, 2 % n):
            self.e(i).download(ALL, *kb[1:])
        self.pump(5.0)

        # station 3 cut off for 20 s
        cut = 3 % n
        self.say("antenna of station %d off" % cut)
        self.hub.send("off %d" % cut)
        dcut = self.e(0).open_direct(self.iid(cut))
        for k in range(10):
            src = [i for i in range(n) if i != cut][k % (n - 1)]
            self.send(src, gid, "while %s was away %d" % (NAMES[cut], k))
            if k % 3 == 0:
                self.send(0, dcut, "for %s only %d" % (NAMES[cut], k))
            if k == 4:
                self.send(cut, gid, "I am cut off but writing anyway")
                self.e(cut).react(gid, k1[1:], "❤️")
            self.pump(2.0)
        self.hub.send("on %d" % cut)
        self.say("antenna of station %d on" % cut)
        self.pump(8.0)

        # station 2's radio process dies and comes back
        if n >= 3:
            dead = 2
            self.say("radio process of station %d killed" % dead)
            self.st[dead].stop_radio()
            for k in range(4):
                self.send(k % 2, gid, "while %s's radio was down %d" % (NAMES[dead], k))
                self.pump(1.5)
            self.send(dead, ALL, "my radio is down but I keep typing")
            self.pump(6.0)
            self.st[dead].start_radio()
            self.say("radio of station %d started again" % dead)
            self.pump(10.0)

        # station 4's chat app restarts
        app = last
        self.say("chat app of station %d restarted" % app)
        self.st[app].stop_app()
        self.pump(2.0)
        self.send(0, gid, "did %s's app just restart?" % NAMES[app])
        self.pump(1.0)
        self.st[app].start_app()
        self.pump(5.0)

        # group changes
        e0 = self.e(0)
        e0.update_group(gid, name="Radio Club 2.45 GHz")
        e0.set_admin(gid, self.iid(1), True)
        self.pump(2.0)
        if n >= 4:
            self.e(1).remove_members(gid, [self.iid(3)])
            self.pump(2.0)
            self.send(0, gid, "Mira is out for a moment")
            self.pump(2.0)
            self.e(1).add_members(gid, [self.iid(3)])
            self.pump(2.0)
        if n >= 5:
            self.e(4).leave_group(gid)
            self.pump(2.0)
        self.say("group changes done")

    def random_chat(self, seconds):
        n = self.n
        chats = {i: [ALL, self.gid] for i in range(n)}
        for i in range(n):
            for j in range(n):
                if i != j:
                    chats[i].append(self.e(i).open_direct(self.iid(j)))
        end = time.time() + seconds
        count = 0
        self.load["before random chat"] = _loadavg()
        t_start = time.time()
        self.phase = "random"
        while time.time() < end:
            for i in range(n):
                if self.rng.random() < 0.08:
                    cid = self.rng.choice(chats[i])
                    if cid == self.gid and self.iid(i) not in self.e(i).members(cid):
                        cid = ALL
                    self.send(i, cid, "random %d from %s" % (count, NAMES[i]))
                    count += 1
            self.pump(0.1)
        self.phase = "end"
        self.random_span = (t_start, time.time())
        self.load["after random chat"] = _loadavg()
        self.say("random chat: %d messages in %.0f s" % (count, seconds))
        self.random_sent = count

    # ------------------------------------------------------------------ voice call
    def call_test(self, a=0, b=1, seconds=12.0):
        """Station a calls station b, b answers, both talk (synthetic voices) for a while
        through the real PHY and MAC; measures what each one hears."""
        if calls is None:
            self.say("voice call skipped (no numpy)")
            return
        ca, cb = self.st[a].cm, self.st[b].cm
        why = ca.start(self.iid(b))
        if why:
            self.problems.append("call %d -> %d could not start: %s" % (a, b, why))
            return
        t0 = time.time()
        if not self.pump_until(lambda: cb.call is not None and cb.call.state == "incoming", 10):
            self.problems.append("station %d did not ring (caller state %s)" % (b, ca.call.state if ca.call else None))
            return
        ring_ms = (time.time() - t0) * 1000
        cb.accept()
        if not self.pump_until(lambda: ca.call is not None and ca.call.state == "active", 10):
            self.problems.append("the call %d -> %d did not connect" % (a, b))
            return
        self.say("voice call %s -> %s: rang after %.0f ms, answered" % (NAMES[a], NAMES[b], ring_ms))
        talkers = {a: ca, b: cb}
        voices = {i: voice.synth_speech(8.0, calls.RATE, seed=20 + i, pitch=120 + 80 * (i % 2)) for i in talkers}
        fed = {i: 0 for i in talkers}
        pulled = {i: 0 for i in talkers}
        sent = {i: [] for i in talkers}
        heard = {i: [] for i in talkers}
        air0 = self.air_at(time.time())
        start = time.time()
        end = start + seconds
        while time.time() < end:
            for s in self.st:
                if s.engine is not None:
                    s.engine.tick()
            due = int((time.time() - start) * calls.RATE)
            for i, cm in talkers.items():
                n = (due - fed[i]) // calls.FRAME * calls.FRAME
                if n > 0:
                    v = voices[i][(fed[i] + np.arange(n)) % voices[i].size]
                    cm.feed_mic(v)
                    sent[i].append(v)
                    fed[i] += n
                while pulled[i] + calls.FRAME <= due:
                    heard[i].append(cm.pull(calls.FRAME))
                    pulled[i] += calls.FRAME
            time.sleep(0.005)
        speed = (self.air_at(time.time()) - air0) / max(1e-9, time.time() - start)
        info = {i: cm.info() for i, cm in talkers.items()}
        ca.hangup()
        self.pump_until(lambda: cb.call is not None and cb.call.state == "ended", 5)
        rep = {"air_speed": round(speed, 2), "ring_ms": round(ring_ms)}
        audio = {}
        for me, other in ((b, a), (a, b)):
            x = np.concatenate(sent[other]) if sent[other] else np.zeros(0, np.int16)
            y = np.concatenate(heard[me]) if heard[me] else np.zeros(0, np.int16)
            audio["sent%d" % other], audio["heard%d" % me] = x, y
            corr, lag = voice.match(x, y, calls.RATE)
            # per second, following the lag when the jitter buffer stretches or drops a frame
            corr_s = voice.match_windows(x, y, lag)
            jb = talkers[me].jb
            st = dict(jb.stats) if jb else {}
            r = {"corr": round(corr, 3), "corr_per_second": round(corr_s, 3),
                 "mouth_to_ear_ms": round(lag * 1000.0 / calls.RATE), "loss_pct": info[me]["loss"],
                 "jitter_ms": info[me]["jitter"], "buffer_ms": info[me]["delay"], "rtt_ms": info[me]["rtt"],
                 "kbps": info[me]["kbps"], "frames": st}
            rep["%s hears %s" % (NAMES[me], NAMES[other])] = r
            self.say("  %s hears %s: correlation %.2f (per second %.2f), mouth to ear %d ms, %.1f%% concealed,"
                     " jitter %.0f ms, buffer %d ms, round trip %s ms, %d kb/s" % (
                         NAMES[me], NAMES[other], corr, corr_s, lag * 1000.0 / calls.RATE, info[me]["loss"],
                         info[me]["jitter"], info[me]["delay"], info[me]["rtt"], info[me]["kbps"]))
            if speed >= 0.9 and corr_s < 0.6:
                self.problems.append("%s hears %s badly in the voice call (correlation per second %.2f)" % (
                    NAMES[me], NAMES[other], corr_s))
        try:
            np.savez_compressed(os.path.join(self.dir, "call_audio.npz"), rate=calls.RATE, **audio)
        except OSError:
            pass
        self.say("  (the simulated air ran at %.2fx real time during the call)" % speed)
        self.call_report = rep

    # ------------------------------------------------------------------ checks
    def history(self, i, cid):
        out = []
        for m in self.e(i).store.messages(cid, limit=100000):
            reactions = {k: sorted(o for o, (on, t) in v.items() if on) for k, v in m["reactions"].items()}
            reactions = {k: v for k, v in reactions.items() if v}
            votes = {o: v[0] for o, v in m["votes"].items()}
            out.append((m["origin"], m["n"], round(m["ts"], 3), m["kind"], m["text"], m["deleted"],
                        m["pinned"], tuple(sorted((k, tuple(v)) for k, v in reactions.items())),
                        tuple(sorted((k, tuple(v)) for k, v in votes.items())),
                        (m["att"] or {}).get("f")))
        return out

    def chats_of(self, i):
        return [c["id"] for c in self.e(i).store.chats()]

    def disagreements(self):
        """Chats whose history differs between two stations that are both in them now.
        A message sent while a station was not in the chat (removed for a while)
        is left out of the comparison for that station."""
        out = []
        cids = set()
        for i in range(self.n):
            cids.update(self.chats_of(i))
        for cid in sorted(cids):
            members = set(self.e(0).members(cid))
            holders = [i for i in range(self.n)
                       if self.e(i).store.chat(cid) is not None and (cid == ALL or self.iid(i) in members)]
            if len(holders) < 2:
                continue
            a = holders[0]
            for b in holders[1:]:
                ha = self._visible(self.history(a, cid), cid, a, b)
                hb = self._visible(self.history(b, cid), cid, a, b)
                if ha != hb:
                    out.append((cid, a, b, len(ha), len(hb)))
        return out

    def _visible(self, rows, cid, a, b):
        out = []
        for r in rows:
            sent = self.sent.get((cid, r[0], r[1]))
            if sent is not None and not (self.iid(a) in sent[2] and self.iid(b) in sent[2]):
                continue
            out.append(r)
        return out

    def group_states(self):
        out = {}
        for i in range(self.n):
            ch = self.e(i).store.chat(self.gid)
            if ch is not None:
                out[i] = (ch.get("title"), tuple(sorted(ch.get("members") or [])), tuple(sorted(ch.get("admins") or [])))
        return out

    def check(self):
        self.say("waiting for every station to agree")
        t = time.time()
        ok = self.pump_until(lambda: not self.disagreements() and self.files_done(), self.args.settle)
        took = time.time() - t
        if ok:
            self.say("all stations agree after %.1f s" % took)
        else:
            for d in self.disagreements()[:10]:
                self.problems.append("chat %s differs between stations %d and %d (%d vs %d messages)" % d)
            self.problems.append("not converged after %.0f s" % self.args.settle)
        gs = self.group_states()
        member_states = {i: s for i, s in gs.items() if self.iid(i) in s[1]}
        if len(set(member_states.values())) > 1:
            self.problems.append("group state differs: %r" % member_states)
        # every message sent arrived at every member that was in its chat when it was sent
        missing = 0
        for key, (t_sent, src, members, phase) in self.sent.items():
            for i in range(self.n):
                if self.iid(i) in members and key not in self.st[i].seen and \
                        self.e(i).store.message(key[0], key[1], key[2]) is None:
                    missing += 1
        if missing:
            self.problems.append("%d message copies never arrived" % missing)
        return ok

    def files_done(self):
        n = self.n
        for fid, data in self.files.items():
            for i in range(n):
                e = self.e(i)
                st = e.store.blob(fid)
                if st is None:
                    continue  # this station never asked for it (big file) or is not in the chat
                if not st["complete"]:
                    return False
                if e.blob_bytes(fid) != data:
                    self.problems.append("file %s is damaged at station %d" % (fid, i))
                    return True
        return True

    def latencies(self, phase="random"):
        """Arrival delay of every message copy, per chat kind, for messages of one phase,
        on the wall clock and on the air clock: {kind: [(wall s, air s, sender, receiver)]}."""
        lat = collections.defaultdict(list)
        for key, (t_sent, src, members, ph) in self.sent.items():
            if ph != phase:
                continue
            for i in range(self.n):
                if i == src or self.iid(i) not in members:
                    continue
                t = self.st[i].seen.get(key)
                if t is not None:
                    lat["all" if key[0] == ALL else key[0][0]].append(
                        (t - t_sent, self.air_at(t) - self.air_at(t_sent), src, i))
        return lat

    def air_speed(self):
        """(average, slowest 1 s) speed of the Fake Air during the random chat, x real time."""
        if not self.random_span or not self.air_marks:
            return None, None
        w0, w1 = self.random_span
        avg = (self.air_at(w1) - self.air_at(w0)) / max(w1 - w0, 1e-9)
        inside = [sp for (w, a, sp) in self.air_marks if w0 <= w <= w1]
        return avg, (min(inside) if inside else avg)

    def report(self):
        lat = self.latencies("random")
        avg, slowest = self.air_speed()
        rep = {"stations": self.n, "messages": len(self.sent), "problems": self.problems, "latency": {},
               "air_latency": {}, "air_speed": {"average": avg, "slowest_1s": slowest}, "load": self.load}
        if avg is not None:
            self.say("the simulated air ran at %.2fx real time during the random chat (slowest second %.2fx)"
                     % (avg, slowest))
            if avg < 0.9:
                self.say("  the computer could not keep up, so wall-clock delays are stretched; the air-clock"
                         " delays are what real radios would see")
        self.say("load average before/after the random chat: %s" % (
            " / ".join("%.1f" % v[0] for v in self.load.values() if v) or "unknown"))

        def stats(v):
            v = sorted(v)
            return {"copies": len(v), "median_ms": round(1000 * statistics.median(v)),
                    "p95_ms": round(1000 * v[int(0.95 * (len(v) - 1))]), "max_ms": round(1000 * v[-1]),
                    "under_1s": round(sum(1 for x in v if x < 1.0) / len(v), 3)}

        for clock, field, idx in (("wall clock", "latency", 0), ("air clock", "air_latency", 1)):
            self.say("arrival delays during the random chat (no outages), %s:" % clock)
            for kind, v in sorted(lat.items()):
                name = {"all": "everyone", "d": "direct", "g": "group"}.get(kind, kind)
                st = rep[field][name] = stats([x[idx] for x in v])
                self.say("  %-8s %4d copies, median %4d ms, 95%% %5d ms, max %5d ms, %.1f%% under 1 s" % (
                    name, st["copies"], st["median_ms"], st["p95_ms"], st["max_ms"], 100.0 * st["under_1s"]))
        if getattr(self, "call_report", None):
            rep["call"] = self.call_report
        rep["copies"] = [[kind, src, dst, round(1000 * w), round(1000 * a)]
                         for kind, v in sorted(lat.items()) for (w, a, src, dst) in v]
        for s in self.st:
            e = s.engine
            rep.setdefault("engines", {})[s.i] = dict(e.stats)
        with open(os.path.join(self.dir, "report.json"), "w") as f:
            json.dump(rep, f, indent=1, default=str)
        return rep

    def stop(self):
        for s in self.st:
            if s.engine is not None:
                s.stop_app()
            s.stop_radio()
        self.hub.stop()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stations", type=int, default=5)
    ap.add_argument("--chat-time", type=float, default=60.0, help="seconds of random chat at the end")
    ap.add_argument("--settle", type=float, default=90.0, help="seconds allowed to converge at the end")
    ap.add_argument("--call-time", type=float, default=12.0, help="seconds of voice call (0: no call)")
    ap.add_argument("--loss", type=float, default=0.0, help="extra path loss on every link (dB)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--air-port", type=int, default=55600)
    ap.add_argument("--app-port", type=int, default=56200)
    ap.add_argument("--logdir", default=None)
    ap.add_argument("--keep", action="store_true", help="keep the log folder even when everything passed")
    args = ap.parse_args(argv)
    if not 2 <= args.stations <= 5:
        raise SystemExit("--stations must be 2..5")
    run = Run(args)
    try:
        run.start()
        run.scenario()
        run.random_chat(args.chat_time)
        if args.call_time > 0:
            run.call_test(seconds=args.call_time)
        run.check()
        rep = run.report()
    finally:
        run.stop()
    if run.problems:
        print("PROBLEMS:")
        for p in run.problems:
            print("  -", p)
        print("logs kept in", run.dir)
        return 1
    print("no problems; %d messages" % rep["messages"])
    if not args.keep and not args.logdir:
        shutil.rmtree(run.dir, ignore_errors=True)
    else:
        print("logs in", run.dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
