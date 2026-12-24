# SPDX-License-Identifier: GPL-3.0-or-later
"""Matches over the mesh: lobbies, seats, AI seats, spectators, replays.

The station that opens a match hosts it. Everyone is one radio hop from the host
and every transmission reaches every station, so the host sends each update once
and players and spectators hear the same stream. The MAC sends at the speed the
weakest station addressed can take, so the arena's 30 snapshots a second go only to
the stations in the match: a far one that is not part of it must not slow them down.

Records go on port 5 in the chat wire format, each {"k": "g", "g": kind, "m": match}:

    ann    host, unreliable every 2 s until a minute after the end: game, state,
           seats, options, viewers
    join   anyone to host: take a seat (s >= 0) or watch (s = -1)
    leave  anyone to host
    rdy    player to host: ready or not
    seat   host to all: the seat table
    opt    host to all: options (lobby only)
    start  host to all: seed, options, seats
    do     Ludo player to host: roll, or move a token
    act    host to all: Ludo roll or move number n, with the board hash after it
    in     arena player to host: packed input, unreliable, 100 ms lifetime
    snap   host to players and spectators: arena snapshot (delta against what
           everyone acknowledged)
    ack    arena client to host: newest snapshot tick it decoded
    here   spectator to host every 4 s, for the viewer count
    sync   host to one station: everything a late joiner needs
    resync client to host: my board does not match, send sync
    say    anyone to all: spectator chat line
    emo    anyone to all: an emoji that floats over the game
    end    host to all: result

The C++ cores (cores.py) make every station compute the same board, so only rolls,
moves, inputs and snapshots travel. A match is saved as its action log (replay).
"""

import collections
import random
import time
import zlib

from .. import wire
from . import cores

PORT_GAME = 5
ANN_EVERY = 2.0
GONE_AFTER = 10.0  # no word from a host this long: the match is gone
ANN_ENDED = 60.0  # a finished match is announced this much longer, for whoever missed the end
LIST_ENDED = 600.0  # and leaves the lists this long after its last announcement
HERE_EVERY = 4.0
VIEWER_TIMEOUT = 10.0
AI_DELAY = 0.7  # Ludo AI thinks this long
FULL_EVERY = 30  # arena: a full snapshot every second
HISTORY = 90  # arena states kept for baselines and prediction
KO_BEFORE = 75  # knockout replays: ticks kept before the knockout (2.5 s)
KO_AFTER = 20  # and after it
KO_KEEP = 12  # knockout replays kept per match
ARENA_FEED = 8  # the core's knockout list is a ring of this many
ACK_EVERY = 3
INTERP_TICKS = 3  # clients draw others this far behind
RESYNC_AFTER = 2.0
GAMES = ("ludo", "arena")
SEATS = {"ludo": (2, 4), "arena": (2, 5)}
TITLES = {"ludo": "Ludo", "arena": "Arena battle"}
REPLAY_MIME = "application/x-ofdma-replay"
REPLAY_INPUTS_MAX = 1 << 25  # bytes of arena inputs a replay may unpack to (15 hours of play)


def _rec(kind, mid, **kw):
    r = {"k": "g", "g": kind, "m": mid}
    r.update(kw)
    return r


class MatchInfo:
    """What a station knows of a match from its announcements."""

    def __init__(self, mid):
        self.id = mid
        self.game = ""
        self.title = ""
        self.host = None  # iid
        self.host_station = None
        self.state = "lobby"
        self.seats = []  # [[iid or None, ai, ready]]
        self.opts = {}
        self.viewers = 0
        self.progress = 0
        self.ver = 0
        self.seen = 0.0
        self.result = None

    def as_dict(self):
        return {"id": self.id, "game": self.game, "title": self.title, "host": self.host,
                "host_station": self.host_station, "state": self.state,
                "seats": [list(s) for s in self.seats], "opts": dict(self.opts),
                "viewers": self.viewers, "progress": self.progress, "result": self.result}


class Host:
    """The authoritative side of one match, on the station that opened it."""

    def __init__(self, mgr, mid, game, title, opts, players):
        self.mgr = mgr
        self.id = mid
        self.game = game
        self.title = title
        self.opts = dict(opts)
        self.seats = [[None, False, False] for _ in range(players)]
        self.seats[0] = [mgr.engine.iid, False, True]
        self.spectators = {}  # iid -> last heard
        self.at = {}  # iid -> station this person last wrote from
        self.state = "lobby"
        self.next_ann = 0.0
        self.core = None
        self.seed = 0
        self.log = []  # Ludo: [roll, token or -1]; arena: packed inputs per tick
        self.ai_due = 0.0
        self.turn_started = 0.0
        self.t0 = 0.0
        self.inputs = {}  # seat -> (packed, client tick)
        self.acks = {}  # station -> (tick, time)
        self.history = collections.OrderedDict()  # tick -> Arena
        self.last_full = -FULL_EVERY
        self.result = None
        self.ended_at = None
        self.ver = 1  # lobby version: seat tables and options can arrive out of order
        self.left = set()  # seats whose player left mid-match (AI plays on)

    # -------------------------------------------------------------- lobby
    def seat_of(self, iid):
        for i, s in enumerate(self.seats):
            if s[0] == iid:
                return i
        return None

    def announce(self, reliable=False):
        ann = _rec("ann", self.id, gm=self.game, nm=self.title, h=self.mgr.engine.iid,
                   hs=self.mgr.engine.station, st=self.state, seats=self.seats, opt=self.opts, sv=self.ver,
                   v=self.viewers(), p=self.progress(), res=self.result)
        self.mgr.broadcast(ann, reliable=reliable, lifetime=None if reliable else 1.0)
        self.next_ann = self.mgr.clock() + ANN_EVERY

    def watching(self):
        now = self.mgr.clock()
        return [iid for iid, t in self.spectators.items() if now - t < VIEWER_TIMEOUT]

    def viewers(self):
        return len(self.watching())

    def audience(self):
        """The other stations that draw this match: people in a seat, and whoever watches."""
        people = [s[0] for s in self.seats if s[0] is not None and not s[1]] + self.watching()
        station_of = self.mgr.engine.station_of
        return sorted({self.at.get(i, station_of.get(i)) for i in people} - {None, self.mgr.engine.station})

    def progress(self):
        if self.core is None:
            return 0
        return self.core.s.move_no if self.game == "ludo" else self.core.tick

    def seat_table(self):
        self.ver += 1
        self.mgr.broadcast(_rec("seat", self.id, seats=self.seats, sv=self.ver), reliable=True)
        self.announce()

    def on_join(self, iid, station, seat):
        now = self.mgr.clock()
        mine = self.seat_of(iid)
        if self.state == "lobby" and 0 <= seat < len(self.seats):
            if self.seats[seat][0] in (None, iid) or self.seats[seat][1]:
                if mine is not None:
                    self.seats[mine] = [None, False, False]
                self.seats[seat] = [iid, False, False]
                self.spectators.pop(iid, None)
        elif mine is None:
            self.spectators[iid] = now
        if self.state != "lobby":
            if mine is not None and mine in self.left:  # back in its own seat
                self.left.discard(mine)
                self.seats[mine][1] = False
            self.send_sync(station)
        self.seat_table()

    def on_leave(self, iid):
        self.spectators.pop(iid, None)
        mine = self.seat_of(iid)
        if mine is None or mine == 0 and iid == self.mgr.engine.iid:
            return
        if self.state == "lobby":
            self.seats[mine] = [None, False, False]
        else:
            self.left.add(mine)
            self.seats[mine][1] = True  # the AI plays on for it
        self.seat_table()

    def set_ai(self, seat, on):
        if self.state != "lobby" or seat < 0 or seat >= len(self.seats):
            return  # seat 0 too: a host can let the computer play its seat and watch
        self.seats[seat] = [None, True, True] if on else [None, False, False]
        self.seat_table()

    def set_ready(self, iid, on):
        mine = self.seat_of(iid)
        if mine is not None and self.state == "lobby":
            self.seats[mine][2] = bool(on)
            self.seat_table()

    def set_options(self, **kw):
        if self.state != "lobby":
            return
        self.opts.update({k: int(v) for k, v in kw.items()})
        self.ver += 1
        self.mgr.broadcast(_rec("opt", self.id, opt=self.opts, seats=self.seats, sv=self.ver), reliable=True)
        self.announce()

    def can_start(self):
        filled = [s for s in self.seats if s[0] is not None or s[1]]
        return self.state == "lobby" and len(filled) >= 2 and all(s[2] or s[1] for s in filled)

    def start(self):
        if not self.can_start():
            return False
        self.seats = [s for s in self.seats if s[0] is not None or s[1]]
        self.seed = random.SystemRandom().getrandbits(63)
        self.state = "playing"
        self._make_core()
        now = self.mgr.clock()
        self.t0 = now
        self.turn_started = now
        self.ai_due = now + AI_DELAY
        self.ver += 1
        self.mgr.broadcast(_rec("start", self.id, seed=self.seed, opt=self.opts, seats=self.seats,
                                gm=self.game, sv=self.ver), reliable=True)
        self.announce(reliable=True)
        if self.game == "arena":
            self.history[self.core.tick] = self.core.copy()
            self.send_snapshot(full=True)
        return True

    def _make_core(self):
        n = len(self.seats)
        if self.game == "ludo":
            self.core = cores.Ludo(cores.ludo_options(**dict(self.opts, players=n)))
        else:
            ai = sum(1 << i for i, s in enumerate(self.seats) if s[1])
            self.core = cores.Arena(cores.arena_options(**dict(self.opts, players=n, ai_mask=ai)), self.seed)

    # -------------------------------------------------------------- Ludo
    def ludo_seat_iid(self, seat):
        return self.seats[seat][0] if seat < len(self.seats) else None

    def ludo_color_seat(self, color):
        n = len(self.seats)
        colors = {2: [0, 2], 3: [0, 1, 2], 4: [0, 1, 2, 3]}[n]
        return colors.index(color)

    def on_do(self, iid, rec):
        if self.state != "playing" or self.game != "ludo":
            return
        seat = self.ludo_color_seat(self.core.turn)
        if self.seats[seat][0] != iid or self.seats[seat][1]:
            return
        self.ludo_action(rec.get("a"), rec.get("t"))

    def ludo_action(self, what, token=None):
        g = self.core
        if what == "roll" and g.phase == cores.LUDO_ROLL:
            r = random.SystemRandom().randint(1, 6)
            g.roll(r)
            self.publish_act(r=r)
        elif what == "move" and g.phase == cores.LUDO_MOVE and token in g.legal():
            g.move(int(token))
            self.publish_act(t=int(token))
        else:
            return
        now = self.mgr.clock()
        self.turn_started = now
        self.ai_due = now + AI_DELAY
        if g.phase == cores.LUDO_OVER:
            self.finish({"winners": [self.ludo_color_seat(c) for c in range(4) if g.s.winner_mask >> c & 1],
                         "ranks": {str(self.ludo_color_seat(c)): g.s.rank[c] for c in range(4) if g.s.active[c]}})

    def publish_act(self, r=None, t=None):
        self.log.append([r if r is not None else 0, t if t is not None else -1])
        rec = _rec("act", self.id, n=self.core.s.move_no, h=self.core.hash() & 0xFFFFFFFF)
        if r is not None:
            rec["r"] = r
        if t is not None:
            rec["t"] = t
        self.mgr.broadcast(rec, reliable=True)

    def ludo_tick(self, now):
        g = self.core
        seat = self.ludo_color_seat(g.turn)
        ai = self.seats[seat][1]
        timer = int(self.opts.get("move_timer_s", 0) or 0)
        late = timer > 0 and now - self.turn_started > timer
        if (ai and now >= self.ai_due) or late:
            if g.phase == cores.LUDO_ROLL:
                self.ludo_action("roll")
            else:
                self.ludo_action("move", g.ai(2 if ai else 1, random.getrandbits(64)))

    # -------------------------------------------------------------- arena
    def on_input(self, station, rec):
        seat = self.seat_of(int(rec["i"]) if "i" in rec else self.mgr.iid_at(station))
        if seat is None or self.seats[seat][1]:
            return
        t = int(rec.get("t", 0))
        old = self.inputs.get(seat)
        if old is None or t >= old[1]:
            self.inputs[seat] = (int(rec.get("p", 0)), t)

    def on_ack(self, station, tick, iid=None):
        now = self.mgr.clock()
        old = self.acks.get(station)
        if old is None or tick >= old[0]:
            self.acks[station] = (tick, now)
        if iid in self.spectators:  # it draws them, even if its last few "here" got lost
            self.spectators[iid] = now

    def arena_tick(self, now):
        a = self.core
        target = int((now - self.t0) * cores.ARENA_TPS)
        stepped = False
        while a.tick < target and a.phase != cores.ARENA_OVER:
            packed = []
            for i in range(5):
                if i >= len(self.seats) or self.seats[i][1]:
                    packed.append(a.ai_input(i))
                    continue
                p, t = self.inputs.get(i, (0, a.tick))
                u = cores.unpack_input(p)
                lag = max(0, min(9, a.tick - t))  # how far behind the player saw the world
                packed.append(cores.pack_input(u["throttle"], u["steer"], u["fire"], lag))
            a.step(packed)
            self.log.append(packed)
            self.history[a.tick] = a.copy()
            while len(self.history) > HISTORY:
                self.history.popitem(last=False)
            stepped = True
        if stepped:
            self.send_snapshot()
        if a.phase == cores.ARENA_OVER and self.state == "playing":
            vs = a.vehicles()
            self.finish({"winner": a.s.winner, "teams": bool(a.s.opt.teams),
                         "places": {str(v["seat"]): v["place"] for v in vs},
                         "kills": {str(v["seat"]): v["kills"] for v in vs}})

    def send_snapshot(self, full=False):
        a = self.core
        now = self.mgr.clock()
        base = None
        if not full and a.tick - self.last_full < FULL_EVERY:
            # the newest tick every listening station has: they all decode one stream
            live = [t for t, at in self.acks.values() if now - at < 1.0]
            if live:
                bt = min(live)
                base = self.history.get(bt)
        if base is None:
            self.last_full = a.tick
        data = cores.snap_encode(a, base)
        self.mgr.broadcast(_rec("snap", self.id, d=data), reliable=False, lifetime=0.1, dests=self.audience())
        self.mgr.local_snapshot(self.id, data)

    # -------------------------------------------------------------- all games
    def send_sync(self, station):
        rec = _rec("sync", self.id, gm=self.game, opt=self.opts, seats=self.seats, seed=self.seed,
                   st=self.state, sv=self.ver)
        if self.game == "ludo" and self.core is not None:
            rec["b"] = self.core.to_bytes()
            rec["log"] = self.log
        if self.game == "arena" and self.core is not None:
            rec["d"] = cores.snap_encode(self.core)
        self.mgr.send(station, rec, reliable=True)

    def finish(self, result):
        self.state = "ended"
        self.result = result
        self.ended_at = self.mgr.clock()
        end = _rec("end", self.id, res=result)
        if self.game == "arena" and self.core is not None:
            end["d"] = cores.snap_encode(self.core)  # the final board, which every station must see
        self.mgr.broadcast(end, reliable=True)
        if self.core is not None:  # a lobby closed before the start has nothing to replay
            self.mgr.save_replay(self)
        self.announce(reliable=True)

    def tick(self, now):
        if self.state == "playing":
            if self.game == "ludo":
                self.ludo_tick(now)
            else:
                self.arena_tick(now)
        if now >= self.next_ann and (self.state != "ended" or now - self.ended_at < ANN_ENDED):
            self.announce()


class Knockout:
    """A knockout and the arena states around it, for an instant replay."""

    def __init__(self, tick, killer, victim, frames):
        self.tick = tick
        self.killer = killer  # seat, -1: the closing zone
        self.victim = victim
        self.frames = list(frames)  # Arena states, oldest first, ticks rising
        self.done = False

    def __repr__(self):
        return "Knockout(t=%d, %d->%d, %d frames)" % (self.tick, self.killer, self.victim, len(self.frames))


class KnockoutRecorder:
    """Keeps the last few seconds of arena states and cuts a clip around each new
    knockout in the core's knockout list. States are kept by reference, so they must not
    be changed after they are added (decoded snapshots and copies never are)."""

    def __init__(self, before=KO_BEFORE, after=KO_AFTER, keep=KO_KEEP):
        self.before, self.after, self.keep = before, after, keep
        self.recent = collections.deque()
        self.clips = []
        self.head = None  # knockouts seen in the core's list

    def add(self, a):
        """Add the newest state; returns the knockouts it brought, if any."""
        if self.recent and a.tick <= self.recent[-1].tick:
            return []
        self.recent.append(a)
        while self.recent and self.recent[0].tick < a.tick - self.before:
            self.recent.popleft()
        for c in self.clips:
            if not c.done:
                c.frames.append(a)
                if a.tick >= c.tick + self.after or a.phase == cores.ARENA_OVER:
                    c.done = True
        head = a.s.feed_head
        if self.head is None:  # joined late: knockouts from before we watched have no frames
            self.head = head
        new = []
        while self.head < head:
            k = self.head
            self.head += 1
            if head - k > ARENA_FEED:
                continue  # overwritten in the ring before we saw it
            f = a.s.feed[k % ARENA_FEED]
            c = Knockout(f.tick, f.killer, f.victim, [s for s in self.recent if s.tick >= f.tick - self.before])
            c.done = a.tick >= f.tick + self.after or a.phase == cores.ARENA_OVER
            new.append(c)
        if new:
            self.clips.extend(new)
            del self.clips[:-self.keep]
        return new


class Client:
    """One station's view of a match it plays in or watches (the host has one too)."""

    def __init__(self, mgr, info, seat):
        self.mgr = mgr
        self.info = info
        self.id = info.id
        self.seat = seat  # None: watching
        self.joined_at = mgr.clock()
        self.synced_at = None
        self.core = None
        self.pending = {}  # Ludo: n -> act
        self.gap_since = None
        self.moves = []  # Ludo move history for the UI
        self.chat = collections.deque(maxlen=200)
        self.emojis = collections.deque(maxlen=50)
        # arena
        self.states = collections.OrderedDict()  # tick -> Arena
        self.knockouts = KnockoutRecorder()  # instant replays for spectators
        self.latest = None
        self.latest_at = 0.0
        self.prev = None
        self.prev_at = 0.0
        self.my_inputs = {}  # host tick -> packed
        self.control = (0, 0, False)
        self.last_input_tick = None
        self.last_ack = -ACK_EVERY
        self.next_here = 0.0
        self.desyncs = 0

    @property
    def watching(self):
        return self.seat is None

    # -------------------------------------------------------------- set up
    def _find_seat(self):
        if self.seat is None and self.info.state != "lobby":
            return
        me = self.mgr.engine.iid
        self.seat = next((i for i, s in enumerate(self.info.seats) if s[0] == me), None)

    def on_start(self, rec):
        self.info.state = "playing"
        self.info.opts = dict(rec.get("opt") or {})
        self.info.seats = rec.get("seats") or self.info.seats
        self._find_seat()
        n = len(self.info.seats)
        if self.info.game == "ludo":
            self.core = cores.Ludo(cores.ludo_options(**dict(self.info.opts, players=n)))
            self.synced_at = self.synced_at or self.mgr.clock()
        self.mgr.notify("match", self.id)

    def on_sync(self, rec):
        self.info.opts = dict(rec.get("opt") or {})
        self.info.seats = rec.get("seats") or self.info.seats
        self.info.state = rec.get("st", self.info.state)
        me = self.mgr.engine.iid
        self.seat = next((i for i, s in enumerate(self.info.seats) if s[0] == me and not s[1]), None)
        if self.info.game == "ludo" and rec.get("b"):
            self.core = cores.Ludo(state=rec["b"])
            self.pending = {n: a for n, a in self.pending.items() if n > self.core.s.move_no}
            self.moves = [list(x) for x in rec.get("log") or []]
            self.gap_since = None
            self._apply_pending()
        if self.info.game == "arena" and rec.get("d"):
            self.on_snapshot(rec["d"])
        if self.synced_at is None:
            self.synced_at = self.mgr.clock()
        self.mgr.notify("match", self.id)

    # -------------------------------------------------------------- Ludo
    def on_act(self, rec):
        self.pending[int(rec["n"])] = rec
        self._apply_pending()

    def _apply_pending(self):
        if self.core is None:
            return
        changed = False
        while True:
            want = self.core.s.move_no + 1
            act = self.pending.pop(want, None)
            if act is None:
                break
            try:
                if "r" in act:
                    self.core.roll(int(act["r"]))
                else:
                    self.core.move(int(act["t"]))
            except ValueError:
                self.desyncs += 1
                self.mgr.ask_resync(self)
                return
            self.moves.append([int(act.get("r", 0)), int(act.get("t", -1))])
            if self.core.hash() & 0xFFFFFFFF != int(act.get("h", 0)):
                self.desyncs += 1
                self.mgr.ask_resync(self)
                return
            changed = True
        for n in list(self.pending):
            if n <= self.core.s.move_no:
                del self.pending[n]
        self.gap_since = (self.gap_since or self.mgr.clock()) if self.pending else None
        if changed:
            self.mgr.notify("ludo", self.id)

    def ludo_my_turn(self):
        if self.core is None or self.seat is None or self.info.state != "playing":
            return False
        colors = {2: [0, 2], 3: [0, 1, 2], 4: [0, 1, 2, 3]}[len(self.info.seats)]
        return colors[self.seat] == self.core.turn

    # -------------------------------------------------------------- arena
    def on_snapshot(self, data):
        peek = cores.snap_peek(data)
        if peek is None:
            return
        tick, base_tick = peek
        if self.latest is not None and tick <= self.latest.tick:
            return
        base = None
        if base_tick >= 0:
            base = self.states.get(base_tick)
            if base is None:
                return  # wait for the next full snapshot
        try:
            a = cores.snap_decode(data, base)
        except ValueError:
            self.desyncs += 1
            return
        now = self.mgr.clock()
        self.prev, self.prev_at = self.latest, self.latest_at
        self.latest, self.latest_at = a, now
        self.states[tick] = a
        while len(self.states) > HISTORY:
            self.states.popitem(last=False)
        if self.knockouts.add(a):
            self.mgr.notify("knockout", self.id)
        if self.synced_at is None:
            self.synced_at = now
        if tick - self.last_ack >= ACK_EVERY and self.info.host_station != self.mgr.engine.station:
            self.last_ack = tick
            self.mgr.send(self.info.host_station, _rec("ack", self.id, t=tick), reliable=False, lifetime=0.1)
        self.mgr.notify("arena", self.id)

    def host_tick(self):
        """Where the host's clock is now, from the newest snapshot."""
        if self.latest is None:
            return 0
        return self.latest.tick + int((self.mgr.clock() - self.latest_at) * cores.ARENA_TPS)

    def set_control(self, throttle, steer, fire):
        self.control = (int(throttle), int(steer), bool(fire))

    def send_input(self):
        if self.seat is None or self.latest is None or self.info.state != "playing":
            return
        v = self.latest.s.v[self.seat]
        if not v.alive:
            return
        t = self.host_tick()
        if t == self.last_input_tick:
            return
        self.last_input_tick = t
        p = cores.pack_input(*self.control)
        self.my_inputs[t] = p
        for k in [k for k in self.my_inputs if k < t - HISTORY]:
            del self.my_inputs[k]
        rec = _rec("in", self.id, p=p, t=self.latest.tick)
        if self.info.host_station == self.mgr.engine.station:
            self.mgr.hosting[self.id].on_input(self.mgr.engine.station, rec)
        else:
            self.mgr.send(self.info.host_station, rec, reliable=False, lifetime=0.1)

    def predicted(self):
        """The newest state stepped on to now with my own inputs, so my vehicle answers
        at once; the next snapshot corrects it (replayed from there each time)."""
        if self.latest is None:
            return None
        a = self.latest.copy()
        if self.seat is None:
            return a
        target = min(self.host_tick(), a.tick + 10)
        while a.tick < target and a.phase != cores.ARENA_OVER:
            packed = [a.s.v[i].last_input for i in range(5)]
            packed[self.seat] = self.my_inputs.get(a.tick + 1, cores.pack_input(*self.control))
            a.step(packed)
        return a

    def interpolated(self):
        """Others drawn a little behind, between the two newest snapshots: (state, fraction)."""
        if self.prev is None or self.latest is None:
            return self.latest, 1.0
        span = max(1e-3, self.latest_at - self.prev_at)
        f = (self.mgr.clock() - self.latest_at) / span
        return self.latest, max(0.0, min(1.0, f))

    # -------------------------------------------------------------- both
    def tick(self, now):
        if self.info.game == "arena" and self.info.state == "playing":
            self.send_input()
        if (self.watching and self.info.state != "ended" and now >= self.next_here
                and self.info.host_station is not None):
            self.next_here = now + HERE_EVERY
            if self.info.host_station != self.mgr.engine.station:
                self.mgr.send(self.info.host_station, _rec("here", self.id, i=self.mgr.engine.iid),
                              reliable=False, lifetime=1.0)
        if self.gap_since is not None and now - self.gap_since > RESYNC_AFTER:
            self.gap_since = now
            self.mgr.ask_resync(self)

    def in_sync_with(self, host):
        if host.core is None or self.core is None and self.latest is None:
            return False
        if self.info.game == "ludo":
            return self.core is not None and self.core.hash() == host.core.hash()
        return self.latest is not None and host.core.tick - self.latest.tick <= cores.ARENA_TPS


class GameManager:
    """All matches this station knows, hosts, plays in or watches. Attach to an engine:
    GameManager(engine); the engine passes port 5 records here and calls tick()."""

    def __init__(self, engine, replay_dir=None):
        self.engine = engine
        engine.games = self
        self.clock = engine.clock
        self.matches = {}  # id -> MatchInfo
        self.hosting = {}  # id -> Host
        self.joined = {}  # id -> Client
        self.over = collections.deque(maxlen=500)  # finished matches no longer in the list (chat cards ask)
        self.replays = {}  # id -> bytes
        self.replay_dir = replay_dir
        self.listeners = []
        self.counter = 0
        self.stats = collections.Counter()

    # -------------------------------------------------------------- plumbing
    def add_listener(self, fn):
        self.listeners.append(fn)

    def notify(self, *what):
        for fn in list(self.listeners):
            try:
                fn(*what)
            except Exception as e:
                self.engine.log("game listener failed: %r" % (e,))

    def iid_at(self, station):
        if station == self.engine.station:
            return self.engine.iid
        return self.engine.iid_at.get(station)

    def broadcast(self, rec, reliable=True, lifetime=None, dests="all"):
        """Send a record to every station, or to a list of them, and to our own client."""
        self.stats["sent_" + rec["g"]] += 1
        if self.engine.connected and dests:
            self.engine._send_records(dests, [rec], port=PORT_GAME, reliable=reliable, lifetime=lifetime,
                                      frame=8000)
        self.on_record(rec, self.engine.station, local=True)

    def send(self, station, rec, reliable=True, lifetime=None):
        rec.setdefault("i", self.engine.iid)  # who asks; the host may not have heard our presence yet
        self.stats["sent_" + rec["g"]] += 1
        if station == self.engine.station:
            self.on_record(rec, station, local=True)
        elif self.engine.connected and station is not None:
            self.engine._send_records([station], [rec], port=PORT_GAME, reliable=reliable,
                                      lifetime=lifetime, frame=8000)

    def local_snapshot(self, mid, data):
        pass  # the host's own client view gets it through broadcast()

    # -------------------------------------------------------------- incoming
    def on_record(self, r, src, local=False):
        if r.get("k") != "g":
            return
        g, mid = r.get("g"), str(r.get("m", ""))
        if not local and src == self.engine.station:
            return
        self.stats["got_" + str(g)] += 1
        host = self.hosting.get(mid)
        client = self.joined.get(mid)
        sender = self.iid_at(src) if "i" not in r or g in ("say", "emo") else int(r["i"])
        if sender is None and g in ("say", "emo"):
            sender = int(r.get("i", 0))
        if g == "ann":
            if host is not None and not local:
                return
            info = self.matches.get(mid) or MatchInfo(mid)
            new = mid not in self.matches
            self.matches[mid] = info
            info.game = str(r.get("gm", ""))
            info.title = str(r.get("nm", ""))
            info.host, info.host_station = int(r["h"]), int(r["hs"])
            if int(r.get("sv", 0)) >= info.ver:
                info.ver = int(r.get("sv", 0))
                if info.state != "ended":
                    info.state = str(r.get("st", "lobby"))
                info.seats = [list(s) for s in r.get("seats") or []]
                info.opts = dict(r.get("opt") or {})
            info.viewers = int(r.get("v", 0))
            info.progress = int(r.get("p", 0))
            info.result = r.get("res")
            info.seen = self.clock()
            self.notify("matches" if new else "match", mid)
            return
        if host is not None:  # requests to the host
            if sender is not None and not local:
                host.at[sender] = src
            if g == "join" and sender is not None:
                host.on_join(sender, src, int(r.get("s", -1)))
            elif g == "leave" and sender is not None:
                host.on_leave(sender)
            elif g == "rdy" and sender is not None:
                host.set_ready(sender, bool(r.get("on", True)))
            elif g == "do" and sender is not None:
                host.on_do(sender, r)
            elif g == "in":
                host.on_input(src, r)
            elif g == "ack":
                host.on_ack(src, int(r.get("t", 0)), sender)
            elif g == "here" and sender is not None and host.seat_of(sender) is None:
                host.spectators[sender] = self.clock()
            elif g == "resync":
                host.send_sync(src)
        info = self.matches.get(mid)
        newer = info is not None and int(r.get("sv", 0)) >= info.ver
        if newer and g in ("seat", "opt", "start", "sync"):
            info.ver = int(r.get("sv", 0))
        if g in ("seat", "opt") and info is not None and not newer:
            return
        if g == "seat" and info is not None:
            info.seats = [list(s) for s in r.get("seats") or []]
            if client is not None and client.seat is not None and self.engine.iid not in [s[0] for s in info.seats]:
                client.seat = None
            if client is not None and client.seat is None and info.state == "lobby":
                for i, s in enumerate(info.seats):
                    if s[0] == self.engine.iid:
                        client.seat = i
            self.notify("match", mid)
        elif g == "opt" and info is not None:
            info.opts = dict(r.get("opt") or {})
            info.seats = [list(s) for s in r.get("seats") or info.seats]
            self.notify("match", mid)
        elif g == "start" and info is not None and client is None:
            info.state = "playing"
            self.notify("match", mid)
        elif g == "end" and info is not None and client is None:
            info.state = "ended"
            info.result = r.get("res")
            self.notify("ended", mid)
        elif client is None:
            return
        elif g == "start":
            client.on_start(r)
        elif g == "sync":
            client.on_sync(r)
        elif g == "act":
            client.on_act(r)
        elif g == "snap":
            client.on_snapshot(r["d"])
        elif g == "say":
            client.chat.append({"i": int(r.get("i", 0)), "tx": str(r.get("tx", ""))[:300], "at": self.clock()})
            self.notify("say", mid)
        elif g == "emo":
            client.emojis.append({"i": int(r.get("i", 0)), "e": str(r.get("e", ""))[:8], "at": self.clock()})
            self.notify("emo", mid)
        elif g == "end":
            if r.get("d"):
                client.on_snapshot(r["d"])
            info.state = "ended"
            info.result = r.get("res")
            self.notify("ended", mid)

    # -------------------------------------------------------------- what the app does
    def host(self, game, title="", players=None, cid=None, **opts):
        """Open a lobby; returns the match id. cid: also post an invite card there."""
        if game not in GAMES:
            raise ValueError(game)
        lo, hi = SEATS[game]
        players = max(lo, min(hi, int(players or hi)))
        self.counter += 1
        mid = "%x-%d-%x" % (self.engine.iid & 0xFFFFFF, self.counter, random.getrandbits(16))
        defaults = cores.options_dict(cores.ludo_options() if game == "ludo" else cores.arena_options())
        defaults.pop("players", None)
        defaults.pop("ai_mask", None)
        defaults.update({k: int(v) for k, v in opts.items()})
        h = Host(self, mid, game, title or TITLES[game], defaults, players)
        self.hosting[mid] = h
        info = MatchInfo(mid)
        self.matches[mid] = info
        self.joined[mid] = Client(self, info, 0)
        h.announce(reliable=True)
        if cid is not None:
            self.invite(cid, mid)
        return mid

    def invite(self, cid, mid):
        h = self.hosting.get(mid)
        info = self.matches[mid]
        self.engine.send_game_invite(cid, mid, info.game or (h.game if h else ""),
                                     info.title or (h.title if h else ""), self.engine.station)

    def join(self, mid, seat=None):
        """Take a seat (lobby) or watch (seat None, any time)."""
        info = self.matches.get(mid)
        if info is None:
            raise KeyError(mid)
        c = self.joined.get(mid)
        if c is None:
            c = self.joined[mid] = Client(self, info, None)
        if seat is not None and info.state == "lobby":
            c.seat = int(seat)
        self.send(info.host_station, _rec("join", mid, s=-1 if seat is None else int(seat)))
        self.notify("match", mid)
        return c

    def watch(self, mid):
        return self.join(mid, None)

    def leave(self, mid):
        info = self.matches.get(mid)
        c = self.joined.pop(mid, None)
        if info is not None and c is not None and mid not in self.hosting:
            self.send(info.host_station, _rec("leave", mid))
        self.notify("match", mid)

    def ready(self, mid, on=True):
        info = self.matches[mid]
        self.send(info.host_station, _rec("rdy", mid, on=bool(on)))

    def set_ai_seat(self, mid, seat, on=True):
        self.hosting[mid].set_ai(seat, on)

    def set_options(self, mid, **kw):
        self.hosting[mid].set_options(**kw)

    def start(self, mid):
        return self.hosting[mid].start()

    def ludo_roll(self, mid):
        info = self.matches[mid]
        self.send(info.host_station, _rec("do", mid, a="roll"))

    def ludo_move(self, mid, token):
        info = self.matches[mid]
        self.send(info.host_station, _rec("do", mid, a="move", t=int(token)))

    def arena_control(self, mid, throttle=0, steer=0, fire=False):
        self.joined[mid].set_control(throttle, steer, fire)

    def say(self, mid, text):
        self.broadcast(_rec("say", mid, i=self.engine.iid, tx=str(text)[:300]), reliable=True)

    def react(self, mid, emoji):
        self.broadcast(_rec("emo", mid, i=self.engine.iid, e=str(emoji)[:8]), reliable=False, lifetime=1.0)

    def ask_resync(self, client):
        self.stats["resyncs"] += 1
        self.send(client.info.host_station, _rec("resync", client.id))

    def list(self):
        """Lobbies and live matches, newest first."""
        return sorted((m.as_dict() for m in self.matches.values()), key=lambda d: d["id"], reverse=True)

    # -------------------------------------------------------------- replays
    def save_replay(self, host):
        data = replay_bytes(host)
        self.replays[host.id] = data
        if self.replay_dir:
            import os
            os.makedirs(self.replay_dir, exist_ok=True)
            with open(os.path.join(self.replay_dir, "%s.ofr" % host.id), "wb") as f:
                f.write(data)

    def share_replay(self, cid, mid):
        """Send a finished match's replay into a chat as a file."""
        data = self.replays[mid]
        return self.engine.send_file(cid, data, kind="file", mime=REPLAY_MIME,
                                     name="%s replay.ofr" % (Replay(data).title or "match"))

    # -------------------------------------------------------------- clock
    def tick(self):
        now = self.clock()
        for h in list(self.hosting.values()):
            h.tick(now)
        for c in list(self.joined.values()):
            c.tick(now)
        for mid, info in list(self.matches.items()):
            if info.state != "ended" and now - info.seen > GONE_AFTER and mid not in self.hosting:
                info.state = "ended"
                info.result = info.result or {"why": "host left"}
                self.notify("ended", mid)
            if info.state == "ended" and now - info.seen > LIST_ENDED and mid not in self.joined:
                del self.matches[mid]
                self.hosting.pop(mid, None)
                self.over.append(mid)
                self.notify("matches", mid)


# ------------------------------------------------------------------ replays

def replay_bytes(host):
    rep = {"v": 1, "gm": host.game, "nm": host.title, "opt": host.opts, "seats": host.seats,
           "seed": host.seed, "res": host.result, "at": time.time()}
    if host.game == "ludo":
        rep["log"] = host.log
    else:
        flat = bytearray()
        for packed in host.log:
            for p in packed:
                flat += (p & 0xFFFFFFFF).to_bytes(4, "little")
        rep["in"] = zlib.compress(bytes(flat), 9)
    return b"OFR1" + wire.packb(rep)


class Replay:
    """A saved match, played again on the same core. The file may come from another
    station, so a damaged one raises ValueError: here, or from ludo() or arena() when an
    option or a move turns out not to fit the game."""

    def __init__(self, data):
        if data[:4] != b"OFR1":
            raise ValueError("not a match replay")
        self.r = r = wire.unpackb(data[4:])
        try:
            self.game = r["gm"]
            self.title = str(r.get("nm") or "")[:200]
            self.opts = {str(k): int(v) for k, v in r["opt"].items()}
            self.seats = [[None if iid is None else int(iid), bool(ai), bool(ready)] for iid, ai, ready in r["seats"]]
            lo, hi = SEATS[self.game]
            fits = lo <= len(self.seats) <= hi and all(0 <= (s[0] or 0) < 1 << 63 for s in self.seats)
            if self.game == "ludo":
                self.log = [(int(roll), int(token)) for roll, token in r["log"]]
            else:
                self.seed = int(r["seed"])
                self.packed = r["in"]
                fits = fits and isinstance(self.packed, bytes)
        except (KeyError, TypeError, AttributeError, OverflowError) as e:
            raise ValueError("damaged match replay") from e
        if not fits:
            raise ValueError("damaged match replay")

    def _options(self, make, **kw):
        try:
            return make(**dict(self.opts, players=len(self.seats), **kw))
        except (KeyError, TypeError) as e:
            raise ValueError("the replay uses options this version does not know") from e

    def ludo(self):
        """Every board, from the start to the end."""
        g = cores.Ludo(self._options(cores.ludo_options))
        yield g
        for roll, token in self.log:
            if roll:
                g.roll(roll)
            else:
                g.move(token)
            yield g

    def arena(self):
        """Every tick's state, from the start to the end."""
        ai = sum(1 << i for i, s in enumerate(self.seats) if s[1])
        a = cores.Arena(self._options(cores.arena_options, ai_mask=ai), self.seed)
        z = zlib.decompressobj()
        try:
            flat = z.decompress(self.packed, REPLAY_INPUTS_MAX)
        except zlib.error as e:
            raise ValueError("damaged match replay") from e
        if not z.eof or len(flat) % 20:  # cut short, or far too long
            raise ValueError("damaged match replay")
        yield a
        for k in range(0, len(flat), 20):
            packed = [int.from_bytes(flat[k + 4 * i:k + 4 * i + 4], "little", signed=True) for i in range(5)]
            a.step(packed)
            yield a
