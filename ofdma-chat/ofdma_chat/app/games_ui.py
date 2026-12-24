#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The Game Hub for the app: lobbies, the room you play or watch in, and the two
boards (drawn with QPainter, 30 frames a second for the arena).

QML sees it as `Games`; the boards are the QML types ArenaView and LudoBoard
(import OfdmaGames 1.0)."""

import math
import os
import time

from PySide6.QtCore import QObject, Signal, Slot, Property, QTimer, QRectF, QPointF, Qt
from PySide6.QtGui import (QColor, QPainter, QPen, QBrush, QImage, QFont, QPainterPath, QPolygonF,
                           QTransform, QLinearGradient, QRadialGradient)
from PySide6.QtQuick import QQuickPaintedItem

from ..engine import ALL
from ..games import cores
from ..games import protocol
from . import render3d

PLAYER_COLORS = ["#ef4444", "#22c55e", "#eab308", "#3b82f6", "#a855f7"]  # Ludo colours 0-3, arena seats 0-4
ARENA_PX_W, ARENA_PX_H = 40 * 32, 30 * 32  # the arena in pixels
KO_REPLAY_SPEED = 0.5  # knockout replays run at half speed
FOLLOW_ZOOM = 2.0  # how close the follow camera is by default
STAY_ON_KNOCKOUT_S = 1.6  # the follow camera stays on a knocked-out vehicle this long
LUDO_NAMES = ["Red", "Green", "Yellow", "Blue"]
LUDO_COLORS_FOR = {2: [0, 2], 3: [0, 1, 2], 4: [0, 1, 2, 3]}

LUDO_OPTIONS = [  # key, label, kind
    ("enter_on_one", "A 1 also brings a token out", "bool"),
    ("safe_squares", "Star squares are safe", "bool"),
    ("capture_bonus", "Capturing gives another roll", "bool"),
    ("bonus_six", "A six gives another roll", "bool"),
    ("three_sixes_forfeit", "Three sixes in a row end the turn", "bool"),
    ("exact_finish", "Home needs the exact count", "bool"),
    ("blockades", "Two tokens together block others", "bool"),
    ("home_bonus", "Reaching home gives another roll", "bool"),
    ("team_play", "Teams: red and yellow against green and blue", "bool"),
    ("move_timer_s", "Seconds per turn (0: no limit)", "int"),
]
ARENA_OPTIONS = [
    ("teams", "Two teams (odd and even seats)", "bool"),
    ("powerups", "Power-ups", "bool"),
    ("crate_percent", "Crates (% of open floor)", "int"),
    ("time_limit_s", "Time limit (seconds)", "int"),
    ("shrink_start_s", "Arena starts shrinking after (s)", "int"),
]


# ---------------------------------------------------------------------- board geometry
def _ludo_track():
    cells = [(c, 6) for c in range(1, 6)] + [(6, r) for r in range(5, -1, -1)] + [(7, 0)]
    cells += [(8, r) for r in range(0, 6)] + [(c, 6) for c in range(9, 15)] + [(14, 7)]
    cells += [(c, 8) for c in range(14, 8, -1)] + [(8, r) for r in range(9, 15)] + [(7, 14)]
    cells += [(6, r) for r in range(14, 8, -1)] + [(c, 8) for c in range(5, -1, -1)] + [(0, 7), (0, 6)]
    assert len(cells) == 52
    return cells


TRACK = _ludo_track()
HOME_COLUMN = {0: [(c, 7) for c in range(1, 6)], 1: [(7, r) for r in range(1, 6)],
               2: [(c, 7) for c in range(13, 8, -1)], 3: [(7, r) for r in range(13, 8, -1)]}
BASE_SPOTS = {0: (1.5, 1.5), 1: (10.5, 1.5), 2: (10.5, 10.5), 3: (1.5, 10.5)}  # top-left of each yard's 2x2 spots
HOME_SPOT = {0: (6.6, 7.0), 1: (7.0, 6.6), 2: (7.4, 7.0), 3: (7.0, 7.4)}


def token_cell(color, token, progress):
    """Centre of a token, in board cells (0..15)."""
    if progress < 0:
        bx, by = BASE_SPOTS[color]
        return bx + 1.0 * (token % 2) + 0.5, by + 1.0 * (token // 2) + 0.5
    if progress <= 50:
        c, r = TRACK[(13 * color + progress) % 52]
        return c + 0.5, r + 0.5
    if progress <= 55:
        c, r = HOME_COLUMN[color][progress - 51]
        return c + 0.5, r + 0.5
    hx, hy = HOME_SPOT[color]
    return hx + 0.5 + 0.18 * (token - 1.5), hy + 0.5


EMPTY_ROOM = {"id": "", "game": "", "title": "", "state": "", "seats": [], "host": False, "hostName": "",
              "mySeat": -1, "watching": True, "viewers": 0, "canStart": False, "replay": False, "hasReplay": False,
              "options": [], "result": "", "synced": False, "myTurn": False, "phase": "", "legal": [], "die": 0,
              "last": "", "turnName": "", "turnSeat": -1, "turnColor": "", "speed": 1.0}


class GameHub(QObject):
    matchesChanged = Signal()
    roomChanged = Signal()
    frame = Signal()  # 30 a second while an arena is on screen
    chatChanged = Signal()
    emoji = Signal(str, str)  # who, emoji: float it over the board
    revisionChanged = Signal()
    arenaChanged = Signal()  # camera, kill list, scoreboard, knockouts: about 10 a second

    def __init__(self, backend, engine, data_dir, parent=None):
        super().__init__(parent)
        self.b = backend
        self.e = engine
        self.gm = protocol.GameManager(engine, replay_dir=os.path.join(data_dir, "replays"))
        self.gm.add_listener(self._on_game)
        self._room = ""  # match id on screen
        self._replay = None  # ReplayPlayer on screen
        self._dirty = set()
        self._rev = 0
        self._keys = set()
        self._fire = False
        # arena spectator views: camera, kill list, scoreboard, knockout replays
        self._cam_key = None  # the match the camera was set up for
        self._cam_mode = None  # None: pick (follow when watching, whole arena when playing)
        self._cam_seat = -1  # followed seat, -1: pick one
        self._cam_zoom = FOLLOW_ZOOM
        self._free = [ARENA_PX_W / 2.0, ARENA_PX_H / 2.0, FOLLOW_ZOOM]
        self._dead_since = None
        self.view = [ARENA_PX_W / 2.0, ARENA_PX_H / 2.0, 1.0]  # camera centre (arena pixels) and zoom
        self.view_size = (float(ARENA_PX_W), float(ARENA_PX_H))  # the arena view's size on screen
        self._shown = (None, None, [])  # what the arena view draws: state, my seat, knockout clips
        self._live = (None, None, [])  # the arena as it is now (the scoreboard and kill list)
        self._ko = None  # KnockoutPlay on screen
        self._ko_handled = set()  # clips already replayed (or skipped) automatically
        self._auto_replay = True
        self._ticks = 0
        self._last_t = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        ArenaView.hub = self
        ArenaMinimap.hub = self
        LudoBoard.hub = self

    # ------------------------------------------------------------------ plumbing
    def _on_game(self, what, mid, *rest):
        self._dirty.add(what)
        if what == "emo" and mid == self._room:
            c = self.gm.joined.get(mid)
            if c and c.emojis:
                x = c.emojis[-1]
                self.emoji.emit(self.e.name_of(x["i"]).split(" ")[0], x["e"])
        if what == "ended" and mid == self._room:
            info = self.gm.matches.get(mid)
            if info and info.result and info.result.get("why") == "host left":
                self.b.toast.emit("The host left; the match is over")

    def _tick(self):
        now = time.monotonic()
        dt, self._last_t = min(0.2, now - self._last_t), now
        self._ticks += 1
        arena = False
        if self._replay is not None:
            self._replay.tick()
            arena = self._replay.game == "arena"
            if not arena:
                self.frame.emit()
            self.roomChanged.emit()
        elif self._room:
            c = self.gm.joined.get(self._room)
            if c is not None and c.info.game == "arena":
                self._send_control()
                arena = True
        if arena:
            self._arena_tick(dt)
            self.frame.emit()
            if self._ticks % 3 == 0:
                self.arenaChanged.emit()
        elif self._ko is not None or self._cam_key is not None:
            self._ko, self._cam_key = None, None
            self._shown = self._live = (None, None, [])
            self.arenaChanged.emit()
        if self._dirty:
            d, self._dirty = self._dirty, set()
            self._rev += 1
            self.revisionChanged.emit()
            self.matchesChanged.emit()
            if d & {"match", "ludo", "ended", "matches", "arena"}:
                self.roomChanged.emit()
            if d & {"say"}:
                self.chatChanged.emit()

    def _name(self, iid):
        if iid is None:
            return ""
        return "You" if iid == self.e.iid else self.e.name_of(int(iid))

    # ------------------------------------------------------------------ lists
    def _matches(self):
        out = []
        now = self.e.clock()
        for d in self.gm.list():
            if d["state"] == "ended" and d["id"] not in self.gm.joined and d["id"] not in self.gm.replays:
                continue
            seats = d["seats"]
            filled = sum(1 for s in seats if s[0] is not None or s[1])
            d.update({
                "hostName": self._name(d["host"]),
                "filled": filled, "total": len(seats),
                "open": d["state"] == "lobby" and filled < len(seats),
                "mine": d["id"] in self.gm.hosting, "inside": d["id"] in self.gm.joined,
                "label": protocol.TITLES.get(d["game"], d["game"]),
                "status": self._status_text(d),
            })
            out.append(d)
        return out

    def _status_text(self, d):
        if d["state"] == "lobby":
            seats = d["seats"]
            filled = sum(1 for s in seats if s[0] is not None or s[1])
            return "Lobby · %d of %d seats taken" % (filled, len(seats))
        if d["state"] == "playing":
            v = d.get("viewers", 0)
            return "Live" + (" · %d watching" % v if v else "")
        return "Finished"

    matches = Property("QVariantList", _matches, notify=matchesChanged)
    revision = Property(int, lambda self: self._rev, notify=revisionChanged)

    @Slot(str, result="QVariantMap")
    def matchInfo(self, mid):
        """For the chat card: what the match is doing now."""
        info = self.gm.matches.get(mid)
        if info is None:
            over = mid in self.gm.over
            return {"known": over, "state": "ended" if over else "",
                    "status": "Finished" if over else "Looking for the match…",
                    "open": False, "inside": False, "hasReplay": mid in self.gm.replays}
        d = info.as_dict()
        filled = sum(1 for s in d["seats"] if s[0] is not None or s[1])
        return {"known": True, "state": d["state"], "status": self._status_text(d),
                "open": d["state"] == "lobby" and filled < len(d["seats"]),
                "inside": mid in self.gm.joined, "hasReplay": mid in self.gm.replays}

    def _replays(self):
        out = []
        folder = self.gm.replay_dir
        if folder and os.path.isdir(folder):
            for name in sorted(os.listdir(folder), key=lambda n: -os.path.getmtime(os.path.join(folder, n)))[:30]:
                if not name.endswith(".ofr"):
                    continue
                try:
                    with open(os.path.join(folder, name), "rb") as f:
                        rep = protocol.Replay(f.read())
                except Exception:
                    continue
                out.append({"file": name, "title": rep.title, "game": rep.game,
                            "when": time.strftime("%d %b %H:%M", time.localtime(rep.r.get("at", 0)))})
        return out

    replays = Property("QVariantList", _replays, notify=matchesChanged)

    # ------------------------------------------------------------------ the room
    def _get_room(self):
        if self._replay is not None:
            return self._replay.room()
        mid = self._room
        info = self.gm.matches.get(mid)
        c = self.gm.joined.get(mid)
        if not mid or info is None:
            return dict(EMPTY_ROOM)
        host = self.gm.hosting.get(mid)
        seats = []
        n = len(info.seats)
        colors = LUDO_COLORS_FOR.get(n, [0, 1, 2, 3]) if info.game == "ludo" else list(range(5))
        for i, (iid, ai, ready) in enumerate(info.seats):
            col = colors[i] if i < len(colors) else i
            seats.append({"seat": i, "iid": iid if iid is not None else 0, "name": self._name(iid) if iid is not None
                          else (("Computer %d" % (i + 1) if info.game == "arena" else "Computer") if ai else "Open seat"), "ai": bool(ai), "ready": bool(ready),
                          "empty": iid is None and not ai, "me": iid == self.e.iid,
                          "color": PLAYER_COLORS[col], "colorName": LUDO_NAMES[col] if info.game == "ludo" else ""})
        room = dict(EMPTY_ROOM)
        room.update({"id": mid, "game": info.game, "title": info.title or protocol.TITLES.get(info.game, ""),
                "state": info.state, "seats": seats, "host": host is not None, "hostName": self._name(info.host),
                "mySeat": -1 if c is None or c.seat is None else c.seat,
                "watching": c is None or c.seat is None, "viewers": host.viewers() if host else info.viewers,
                "canStart": bool(host and host.can_start()), "replay": False,
                "hasReplay": mid in self.gm.replays,
                "options": self._options(info), "result": self._result_text(info),
                "synced": bool(c and (c.core is not None or c.latest is not None))})
        if info.game == "ludo" and c is not None and c.core is not None:
            room.update(self._ludo_room(c, info))
        if info.game == "arena" and c is not None and c.latest is not None:
            a = c.latest
            room["countdown"] = max(0, a.s.opt.countdown_s - a.tick // cores.ARENA_TPS) \
                if a.phase == cores.ARENA_COUNTDOWN else 0
            room["seconds"] = a.tick // cores.ARENA_TPS
        return room

    def _ludo_room(self, c, info):
        g = c.core
        n = len(info.seats)
        colors = LUDO_COLORS_FOR[n]
        turn_seat = colors.index(g.turn) if g.turn in colors else -1
        ev = g.s.last
        last = ""
        if g.s.move_no:
            who = self._seat_name(info, colors.index(ev.color) if ev.color in colors else -1)
            if ev.kind == 1:
                last = "%s rolled a %d" % (who, ev.die)
            elif ev.kind == 2:
                last = "%s rolled a %d and can't move" % (who, ev.die)
            elif ev.kind == 3:
                last = "%s rolled a third six: turn over" % who
            elif ev.kind == 4:
                last = "%s moved" % who
                hit = sorted({b // 4 for b in range(16) if ev.captured >> b & 1})
                if hit:
                    last += " and sent %s back to base" % " and ".join(LUDO_NAMES[c] for c in hit)
                if ev.extra:
                    last += ", rolls again"
        my_turn = c.ludo_my_turn()
        return {"turnSeat": turn_seat, "turnName": self._seat_name(info, turn_seat),
                "turnColor": PLAYER_COLORS[g.turn], "phase": ["roll", "move", "over"][g.phase],
                "die": g.s.die, "myTurn": my_turn, "legal": g.legal() if my_turn and g.phase == 1 else [],
                "last": last, "moves": g.s.move_no,
                "finished": [{"name": self._seat_name(info, colors.index(col)), "rank": g.s.rank[col],
                              "color": PLAYER_COLORS[col]} for col in colors if g.s.rank[col]]}

    def _seat_name(self, info, seat):
        if seat < 0 or seat >= len(info.seats):
            return ""
        iid, ai, _ = info.seats[seat]
        return self._name(iid) if iid is not None else "Computer"

    def _options(self, info):
        spec = LUDO_OPTIONS if info.game == "ludo" else ARENA_OPTIONS
        return [{"key": k, "label": label, "kind": kind, "value": int(info.opts.get(k, 0))}
                for k, label, kind in spec if k in info.opts]

    def _result_text(self, info):
        r = info.result
        if info.state != "ended" or not r:
            return ""
        if r.get("why") == "host left":
            return "The host left, so the match ended."
        if info.game == "ludo":
            w = r.get("winners") or []
            names = [self._seat_name(info, s) for s in w]
            return ("%s won!" % " and ".join(names)) if names else "Match over"
        w = r.get("winner", -1)
        if r.get("teams"):
            return "Team %s won!" % ("even seats" if w == 0 else "odd seats")
        return "%s won!" % self._seat_name(info, w) if w >= 0 else "Draw"

    room = Property("QVariantMap", _get_room, notify=roomChanged)

    def _say_lines(self):
        c = self.gm.joined.get(self._room)
        if c is None:
            return []
        return [{"name": self._name(x["i"]), "text": x["tx"], "me": x["i"] == self.e.iid} for x in list(c.chat)[-60:]]

    sayLines = Property("QVariantList", _say_lines, notify=chatChanged)

    # ------------------------------------------------------------------ actions
    @Slot(str, str, result=str)
    def newMatch(self, game, cid):
        """Open a lobby (and post an invite card into chat cid, if given)."""
        if not cores.available():
            self.b.toast.emit("Games need the game core library: run games/core/build.sh")
            return ""
        players = 4 if game == "ludo" else 5
        mid = self.gm.host(game, players=players, cid=cid or None)
        self.open(mid)
        return mid

    @Slot(str, str)
    def invite(self, cid, mid):
        self.gm.invite(cid, mid)

    @Slot(str)
    def open(self, mid):
        self._replay = None
        self._room = mid
        self.roomChanged.emit()
        self.chatChanged.emit()

    @Slot(str, int)
    def join(self, mid, seat):
        try:
            self.gm.join(mid, seat if seat >= 0 else None)
        except KeyError:
            self.b.toast.emit("That match isn't on the air any more")
            return
        self.open(mid)

    @Slot(str)
    def watch(self, mid):
        if mid in self.gm.joined:
            self.open(mid)
            return
        self.join(mid, -1)

    @Slot(str, bool)
    def fromCard(self, mid, play):
        """A chat card's Join or Watch live."""
        info = self.gm.matches.get(mid)
        if info is None:
            if mid in self.gm.replays:
                self.playReplay(mid)
            else:
                self.b.toast.emit("That match isn't on the air (yet)")
            return
        if play and info.state == "lobby":
            free = [i for i, s in enumerate(info.seats) if s[0] is None and not s[1]]
            if free:
                self.join(mid, free[0])
                return
        self.watch(mid)

    @Slot()
    def close(self):
        self._replay = None
        self._room = ""
        self._keys.clear()
        self.roomChanged.emit()

    @Slot()
    def leave(self):
        mid = self._room
        if mid in self.gm.hosting and self.gm.hosting[mid].state != "ended":
            h = self.gm.hosting[mid]
            if h.state == "playing":
                self.b.toast.emit("You host this match: it keeps running while the window is closed")
                self.close()
                return
            h.finish({"why": "host left"})
        self.gm.leave(mid)
        self.close()

    @Slot(int)
    def takeSeat(self, seat):
        self.join(self._room, seat)

    @Slot(bool)
    def ready(self, on):
        self.gm.ready(self._room, on)

    @Slot(int, bool)
    def setAi(self, seat, on):
        if self._room in self.gm.hosting:
            self.gm.set_ai_seat(self._room, seat, on)

    @Slot(str, int)
    def setOption(self, key, value):
        if self._room in self.gm.hosting:
            self.gm.set_options(self._room, **{key: value})

    @Slot()
    def start(self):
        if self._room in self.gm.hosting and not self.gm.start(self._room):
            self.b.toast.emit("Everyone in a seat must be ready (two players at least)")

    @Slot()
    def roll(self):
        self.gm.ludo_roll(self._room)

    @Slot(int)
    def move(self, token):
        self.gm.ludo_move(self._room, token)

    @Slot(str)
    def say(self, text):
        text = text.strip()
        if text and self._room:
            self.gm.say(self._room, text)

    @Slot(str)
    def react(self, e):
        if self._room:
            self.gm.react(self._room, e)

    @Slot(str)
    def shareReplay(self, cid):
        mid = self._room
        if mid in self.gm.replays:
            self.gm.share_replay(cid or ALL, mid)
            self.b.toast.emit("Replay sent to the chat")

    # ------------------------------------------------------------------ arena controls
    @Slot(str, bool)
    def key(self, name, down):
        if down:
            self._keys.add(name)
        else:
            self._keys.discard(name)

    def _send_control(self):
        k = self._keys
        throttle = (127 if "up" in k else 0) - (127 if "down" in k else 0)
        steer = (127 if "right" in k else 0) - (127 if "left" in k else 0)
        self.gm.arena_control(self._room, throttle, steer, "fire" in k)

    # ------------------------------------------------------------------ replays
    @Slot(str)
    def playReplay(self, name):
        """Play a match again. name: a match id, a file in the replay folder, or the key of a
        message in the open chat that carries a replay."""
        data = self.gm.replays.get(name)
        if data is None:
            path = os.path.join(self.gm.replay_dir or "", os.path.basename(name))
            if not os.path.isfile(path):
                path = self.b.file_path_of(name)
            if not path or not os.path.isfile(path):
                self.b.toast.emit("Replay not found")
                return
            with open(path, "rb") as f:
                data = f.read()
        if not cores.available():
            self.b.toast.emit("Games need the game core library: run games/core/build.sh")
            return
        try:
            self._replay = ReplayPlayer(self, protocol.Replay(data))
        except ValueError:
            self.b.toast.emit("That file is not a match replay")
            return
        self._room = ""
        self.roomChanged.emit()

    @Slot(float)
    def replaySpeed(self, x):
        if self._replay is not None:
            self._replay.speed = max(0.25, min(8.0, x))

    # ------------------------------------------------------------------ what the boards draw
    def ludo_view(self):
        if self._replay is not None and self._replay.game == "ludo":
            return self._replay.state, self._replay.players, []
        c = self.gm.joined.get(self._room)
        if c is None or c.core is None:
            return None, 0, []
        legal = c.core.legal() if c.ludo_my_turn() and c.core.phase == cores.LUDO_MOVE else []
        return c.core, len(c.info.seats), legal

    def _live_arena(self):
        """The arena as it stands for this station: (state, my seat, knockout clips)."""
        if self._replay is not None and self._replay.game == "arena":
            return self._replay.state, None, self._replay.ko.clips
        c = self.gm.joined.get(self._room)
        if c is None or c.latest is None:
            return None, None, []
        return c.predicted(), c.seat, c.knockouts.clips

    def arena_view(self):
        """What the arena view draws now: (state, my seat). A knockout replay replaces
        the live arena while it plays."""
        a, me, _ = self._shown
        return a, me

    # ------------------------------------------------------------------ spectator views
    def _spectating(self, a, me):
        """Watching (no seat, a replay, or knocked out) rather than driving."""
        if self._replay is not None or me is None or a is None:
            return True
        return not a.s.v[me].alive

    def _arena_tick(self, dt):
        live, me, clips = self._live_arena()
        key = "replay:%d" % id(self._replay) if self._replay is not None else self._room
        if key != self._cam_key:  # a new match on screen: start the camera afresh
            self._cam_key = key
            self._cam_mode, self._cam_seat, self._cam_zoom = None, -1, FOLLOW_ZOOM
            self._ko, self._dead_since = None, None
            self._ko_handled = {id(c) for c in clips}  # only knockouts from now on replay by themselves
            self.view = None
        spectating = self._spectating(live, me)
        # knockout replays: play the next new one by itself when watching
        if self._ko is not None:
            self._ko.tick(dt)
            if self._ko.done:
                self._ko = None
        if live is not None:
            # new knockouts queue up and play one after another; a long queue drops the oldest
            waiting = [c for c in clips if c.done and id(c) not in self._ko_handled]
            if not (self._auto_replay and spectating):
                self._ko_handled.update(id(c) for c in waiting)
            else:
                for c in waiting[:-2]:
                    self._ko_handled.add(id(c))
                waiting = waiting[-2:]
                if self._ko is None and waiting and waiting[0].frames:
                    self._ko_handled.add(id(waiting[0]))
                    self._ko = KnockoutPlay(waiting[0], auto=True)
        shown = self._ko.frame() if self._ko is not None else live
        self._shown = (shown, me, clips)
        self._live = (live, me, clips)
        if shown is None:
            return
        target = self._camera_target(shown, me, spectating)
        if self.view is None:
            self.view = list(target)
        else:
            k = min(1.0, dt * 7.0)
            self.view = [v + (t - v) * k for v, t in zip(self.view, target)]
        self.view = list(self._clamp(*self.view))

    def _mode(self, spectating):
        if self._cam_mode is not None:
            return self._cam_mode
        return "follow" if spectating else "arena"

    def _leader(self, a):
        alive = [v for v in a.vehicles() if v["alive"]]
        if not alive:
            return -1
        return max(alive, key=lambda v: (v["kills"], v["hp"], -v["seat"]))["seat"]

    def _follow_seat(self, a, me):
        n = a.s.opt.players
        seat = self._cam_seat
        if not 0 <= seat < n:
            seat = me if me is not None and a.s.v[me].alive else self._leader(a)
            self._cam_seat = seat
            self._dead_since = None
        if seat < 0:
            return -1
        if a.s.v[seat].alive or a.phase == cores.ARENA_OVER:
            self._dead_since = None
            return seat
        # knocked out: stay a moment, then go to whoever did it (or the leader)
        now = time.monotonic()
        if self._dead_since is None:
            self._dead_since = now
        if now - self._dead_since >= STAY_ON_KNOCKOUT_S:
            nxt = -1
            for f in a.feed():
                if f["victim"] == seat:
                    nxt = f["killer"]
                    break
            if not (0 <= nxt < n and a.s.v[nxt].alive):
                nxt = self._leader(a)
            if nxt >= 0:
                self._cam_seat, self._dead_since = nxt, None
                return nxt
        return seat

    def _camera_target(self, a, me, spectating):
        W, H = ARENA_PX_W, ARENA_PX_H
        if self._ko is not None:
            v = a.s.v[self._ko.clip.victim]
            x, y = v.x / 65536.0, v.y / 65536.0
            k = self._ko.clip.killer
            if 0 <= k < a.s.opt.players:
                kv = a.s.v[k]
                kx, ky = kv.x / 65536.0, kv.y / 65536.0
                if abs(kx - x) < 420 and abs(ky - y) < 300:  # both in the picture
                    x, y = (x + kx) / 2, (y + ky) / 2
            return x, y, 2.2
        mode = self._mode(spectating)
        if mode == "free":
            return tuple(self._free)
        if mode == "follow":
            seat = self._follow_seat(a, me)
            if seat >= 0:
                v = a.s.v[seat]
                lead = 6.0 / 65536.0  # look a little ahead of a moving vehicle
                return v.x / 65536.0 + v.vx * lead, v.y / 65536.0 + v.vy * lead, self._cam_zoom
        return W / 2.0, H / 2.0, 1.0

    def _scale(self, zoom):
        w, h = self.view_size
        return min(w / ARENA_PX_W, h / ARENA_PX_H) * zoom

    def _clamp(self, cx, cy, zoom):
        zoom = max(1.0, min(4.0, zoom))
        s = self._scale(zoom)
        w, h = self.view_size
        hw, hh = w / (2 * s), h / (2 * s)
        cx = ARENA_PX_W / 2.0 if 2 * hw >= ARENA_PX_W else max(hw, min(ARENA_PX_W - hw, cx))
        cy = ARENA_PX_H / 2.0 if 2 * hh >= ARENA_PX_H else max(hh, min(ARENA_PX_H - hh, cy))
        return cx, cy, zoom

    def visible_rect(self):
        """The part of the arena on screen, in arena pixels (for the minimap)."""
        if not self.view:
            return QRectF(0, 0, ARENA_PX_W, ARENA_PX_H)
        cx, cy, z = self.view
        s = self._scale(z)
        w, h = self.view_size
        return QRectF(cx - w / (2 * s), cy - h / (2 * s), w / s, h / s).intersected(
            QRectF(0, 0, ARENA_PX_W, ARENA_PX_H))

    def followed_seat(self):
        a, me, _ = self._shown
        if a is None or self._ko is not None:
            return -1
        if self._mode(self._spectating(a, me)) != "follow":
            return -1
        return self._cam_seat

    def _arena_names(self):
        """Seat names for the arena: people by name, computer seats numbered."""
        if self._replay is not None:
            seats = self._replay.rep.seats
        else:
            info = self.gm.matches.get(self._room)
            seats = info.seats if info is not None else []
        out = []
        for i, s in enumerate(seats):
            iid, ai = s[0], s[1]
            out.append(self._name(iid) if iid is not None else ("Computer %d" % (i + 1) if ai else "Seat %d" % (i + 1)))
        return out

    def _arena_name(self, names, seat):
        if seat < 0:
            return "The zone"
        return names[seat] if seat < len(names) else "Seat %d" % (seat + 1)

    def _ko_text(self, names, killer, victim):
        if killer < 0:
            return "The zone caught %s" % self._arena_name(names, victim)
        if killer == victim:  # their own shot or mine
            return "%s knocked themselves out" % self._arena_name(names, victim)
        return "%s knocked out %s" % (self._arena_name(names, killer), self._arena_name(names, victim))

    def _cam_props(self):
        a, me, _ = self._shown
        spectating = self._spectating(a, me)
        mode = "replay" if self._ko is not None else self._mode(spectating)
        names = self._arena_names()
        seat = self.followed_seat()
        return {"mode": mode, "seat": seat, "name": self._arena_name(names, seat) if seat >= 0 else "",
                "color": PLAYER_COLORS[seat % 5] if seat >= 0 else "", "zoom": round(self.view[2], 2) if self.view else 1.0,
                "spectating": spectating, "autoReplay": self._auto_replay}

    camera = Property("QVariantMap", _cam_props, notify=arenaChanged)

    def _kill_feed(self):
        a, _, _ = self._live
        if a is None:
            return []
        names = self._arena_names()
        out = []
        for f in a.feed():
            k, v = f["killer"], f["victim"]
            out.append({"killer": self._arena_name(names, k), "victim": self._arena_name(names, v),
                        "killerColor": PLAYER_COLORS[k % 5] if k >= 0 else "#ef4444",
                        "victimColor": PLAYER_COLORS[v % 5], "zone": k < 0, "self": k == v,
                        "ago": max(0.0, (a.tick - f["tick"]) / float(cores.ARENA_TPS))})
        return out

    killFeed = Property("QVariantList", _kill_feed, notify=arenaChanged)

    def _scoreboard(self):
        a, me, _ = self._live
        if a is None:
            return []
        names = self._arena_names()
        follow = self.followed_seat()
        rows = []
        for v in a.vehicles():
            rows.append({"seat": v["seat"], "name": self._arena_name(names, v["seat"]), "color": PLAYER_COLORS[v["seat"] % 5],
                         "kills": v["kills"], "hp": v["hp"] if v["alive"] else 0, "alive": v["alive"],
                         "place": v["place"], "me": v["seat"] == me, "followed": v["seat"] == follow})
        rows.sort(key=lambda r: (not r["alive"], -r["kills"], -r["hp"]) if r["alive"] else (True, r["place"] or 9, 0))
        return rows

    scoreboard = Property("QVariantList", _scoreboard, notify=arenaChanged)

    def _knockouts(self):
        _, _, clips = self._shown
        names = self._arena_names()
        out = []
        for i, c in enumerate(clips):
            if not c.done or not c.frames:
                continue
            sec = c.tick // cores.ARENA_TPS
            out.append({"i": i, "text": self._ko_text(names, c.killer, c.victim),
                        "time": "%d:%02d" % (sec // 60, sec % 60),
                        "killerColor": PLAYER_COLORS[c.killer % 5] if c.killer >= 0 else "#ef4444",
                        "victimColor": PLAYER_COLORS[c.victim % 5],
                        "playing": self._ko is not None and self._ko.clip is c})
        out.reverse()  # newest first
        return out

    knockouts = Property("QVariantList", _knockouts, notify=arenaChanged)

    def _ko_props(self):
        if self._ko is None:
            return {"active": False, "text": "", "progress": 0.0}
        c = self._ko.clip
        return {"active": True, "text": self._ko_text(self._arena_names(), c.killer, c.victim),
                "progress": self._ko.progress(), "auto": self._ko.auto}

    koReplay = Property("QVariantMap", _ko_props, notify=arenaChanged)

    @Slot(str)
    def setCamera(self, mode):
        if mode not in ("arena", "follow", "free"):
            return
        if mode == "free" and self.view:
            cx, cy, z = self.view
            self._free = [cx, cy, max(z, 1.5)]
        if mode == "follow" and self._cam_mode != "follow":
            self._dead_since = None
        self._cam_mode = mode
        self.arenaChanged.emit()

    @Slot(int)
    def followSeat(self, seat):
        a, _, _ = self._shown
        if a is None or not 0 <= seat < a.s.opt.players:
            return
        self._cam_mode, self._cam_seat, self._dead_since = "follow", seat, None
        if self._ko is not None and self._ko.auto:
            self._ko = None
        self.arenaChanged.emit()

    @Slot(int)
    def followStep(self, step):
        """Follow the next (or previous) vehicle still in the match."""
        a, me, _ = self._shown
        if a is None:
            return
        n = a.s.opt.players
        alive = [i for i in range(n) if a.s.v[i].alive] or list(range(n))
        cur = self._cam_seat if self._mode(self._spectating(a, me)) == "follow" else -1
        if cur in alive:
            nxt = alive[(alive.index(cur) + (1 if step >= 0 else -1)) % len(alive)]
        else:
            nxt = alive[0] if step >= 0 else alive[-1]
        self.followSeat(nxt)

    @Slot(float)
    def zoomBy(self, f):
        a, me, _ = self._shown
        mode = self._mode(self._spectating(a, me))
        if mode == "follow":
            self._cam_zoom = max(1.0, min(4.0, self._cam_zoom * f))
        else:
            if mode == "arena":
                self.setCamera("free")
                self._free[2] = 1.0
            self._free = list(self._clamp(self._free[0], self._free[1], self._free[2] * f))
        self.arenaChanged.emit()

    @Slot(float, float)
    def panBy(self, dx, dy):
        """Move the free camera by screen pixels (a drag on the arena)."""
        a, me, _ = self._shown
        if self._mode(self._spectating(a, me)) != "free":
            self.setCamera("free")
        s = self._scale(self._free[2])
        self._free = list(self._clamp(self._free[0] + dx / s, self._free[1] + dy / s, self._free[2]))

    @Slot(float, float)
    def minimapClicked(self, fx, fy):
        """Look at a spot picked on the minimap (fractions of the arena)."""
        z = max(self.view[2] if self.view else 1.0, 1.5)
        self._cam_mode = "free"
        self._free = list(self._clamp(fx * ARENA_PX_W, fy * ARENA_PX_H, z))
        self.arenaChanged.emit()

    @Slot(int)
    def playKnockout(self, i):
        _, _, clips = self._shown
        if 0 <= i < len(clips) and clips[i].frames:
            self._ko = KnockoutPlay(clips[i], auto=False)
            self._ko_handled.add(id(clips[i]))
            self.arenaChanged.emit()

    @Slot()
    def stopKnockout(self):
        self._ko = None
        self.arenaChanged.emit()

    @Slot(bool)
    def setAutoReplay(self, on):
        self._auto_replay = bool(on)
        if not on and self._ko is not None and self._ko.auto:
            self._ko = None
        self.arenaChanged.emit()


class KnockoutPlay:
    """A knockout replay on screen: the clip's frames at half speed."""

    def __init__(self, clip, auto=False, speed=KO_REPLAY_SPEED):
        self.clip = clip
        self.auto = auto
        self.speed = speed
        self.pos = 0.0
        self.done = False

    def tick(self, dt):
        self.pos += dt * cores.ARENA_TPS * self.speed
        if self.pos >= len(self.clip.frames) - 1:
            self.pos = float(len(self.clip.frames) - 1)
            self.done = True

    def frame(self):
        return self.clip.frames[int(self.pos)]

    def progress(self):
        return self.pos / max(1, len(self.clip.frames) - 1)


class ReplayPlayer:
    """Plays a saved match on screen at its own pace."""

    def __init__(self, hub, rep):
        self.hub = hub
        self.rep = rep
        self.game = rep.game
        self.players = len(rep.seats)
        self.it = rep.ludo() if self.game == "ludo" else rep.arena()
        self.state = next(self.it)
        self.ko = protocol.KnockoutRecorder()  # knockout replays inside a match replay
        self.speed = 1.0
        self.acc = 0.0
        self.last = time.monotonic()
        self.done = False

    def tick(self):
        now = time.monotonic()
        self.acc += (now - self.last) * self.speed
        self.last = now
        step = 0.5 if self.game == "ludo" else 1.0 / cores.ARENA_TPS
        while self.acc >= step and not self.done:
            self.acc -= step
            try:
                self.state = next(self.it)
            except StopIteration:
                self.done = True
                break
            except ValueError:  # a move that does not fit: stop at the last good board
                self.done = True
                self.hub.b.toast.emit("The rest of this replay is damaged")
                break
            if self.game == "arena":
                self.ko.add(self.state.copy())

    def room(self):
        n = self.players
        colors = LUDO_COLORS_FOR.get(n, [0, 1, 2, 3]) if self.game == "ludo" else list(range(5))
        seats = []
        for i, (iid, ai, _) in enumerate(self.rep.seats):
            col = colors[i]
            seats.append({"seat": i, "iid": iid or 0, "name": self.hub._name(iid) if iid else
                          ("Computer %d" % (i + 1) if self.game == "arena" else "Computer"),
                          "ai": bool(ai), "ready": True, "empty": False, "me": iid == self.hub.e.iid,
                          "color": PLAYER_COLORS[col], "colorName": LUDO_NAMES[col] if self.game == "ludo" else ""})
        return {"id": "replay", "game": self.game, "title": (self.rep.title or "Match") + " (replay)",
                "state": "ended" if self.done else "playing", "seats": seats, "host": False, "replay": True,
                "mySeat": -1, "watching": True, "viewers": 0, "canStart": False, "options": [],
                "result": "Replay finished" if self.done else "", "synced": True, "speed": self.speed,
                "last": "", "myTurn": False, "legal": [], "die": self.state.s.die if self.game == "ludo" else 0,
                "phase": "", "turnName": "", "seconds": self.state.tick // cores.ARENA_TPS
                if self.game == "arena" else 0}


# ---------------------------------------------------------------------- boards
_board_cache = {}


def ludo_board_image(cell=60):
    """The flat Ludo board as a picture, with raised-looking squares; the 3D view tilts it."""
    if cell in _board_cache:
        return _board_cache[cell]
    S = int(15 * cell)
    img = QImage(S, S, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#f1f5f9"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    light = {c: QColor(PLAYER_COLORS[c]).lighter(160) for c in range(4)}

    def square(x, y, fill, size=1.0, inset=0.06):
        r = QRectF((x + inset) * cell, (y + inset) * cell, (size - 2 * inset) * cell, (size - 2 * inset) * cell)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 38))  # the drop under a raised square
        p.drawRoundedRect(r.translated(cell * 0.03, cell * 0.06), cell * 0.16, cell * 0.16)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(fill).lighter(106))
        g.setColorAt(1, QColor(fill).darker(108))
        p.setBrush(g)
        p.drawRoundedRect(r, cell * 0.16, cell * 0.16)
        p.setPen(QPen(QColor(255, 255, 255, 150), max(1.0, cell * 0.035)))
        p.drawLine(QPointF(r.left() + cell * 0.14, r.top() + cell * 0.05), QPointF(r.right() - cell * 0.14, r.top() + cell * 0.05))

    # yards: coloured plateaus with a sunken white court and four token cups
    for c, (x, y) in {0: (0, 0), 1: (9, 0), 2: (9, 9), 3: (0, 9)}.items():
        base = QColor(PLAYER_COLORS[c])
        r = QRectF((x + 0.12) * cell, (y + 0.12) * cell, 5.76 * cell, 5.76 * cell)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawRoundedRect(r.translated(cell * 0.05, cell * 0.1), cell * 0.5, cell * 0.5)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, base.lighter(125))
        g.setColorAt(1, base.darker(118))
        p.setBrush(g)
        p.drawRoundedRect(r, cell * 0.5, cell * 0.5)
        court = QRectF((x + 0.9) * cell, (y + 0.9) * cell, 4.2 * cell, 4.2 * cell)
        g = QLinearGradient(court.topLeft(), court.bottomLeft())
        g.setColorAt(0, QColor("#dfe5ee"))
        g.setColorAt(0.18, QColor("#ffffff"))
        g.setColorAt(1, QColor("#f8fafc"))
        p.setBrush(g)
        p.drawRoundedRect(court, cell * 0.55, cell * 0.55)
        bx, by = BASE_SPOTS[c]
        for t in range(4):
            cc = QPointF((bx + t % 2 + 0.5) * cell, (by + t // 2 + 0.5) * cell)
            g = QRadialGradient(cc - QPointF(0, cell * 0.12), cell * 0.42)
            g.setColorAt(0, base.darker(125))
            g.setColorAt(1, light[c])
            p.setBrush(g)
            p.drawEllipse(cc, cell * 0.38, cell * 0.38)
    for i, (c, r) in enumerate(TRACK):
        fill = QColor("#ffffff")
        for col in range(4):
            if i == 13 * col:
                fill = light[col]
        square(c, r, fill)
        if i % 13 == 8:
            LudoBoard._star(p, (c + 0.5) * cell, (r + 0.5) * cell, cell * 0.3, QColor("#94a3b8"))
        for col in range(4):
            if i == 13 * col:  # an arrow into the start square
                LudoBoard._star(p, (c + 0.5) * cell, (r + 0.5) * cell, cell * 0.26, QColor(PLAYER_COLORS[col]))
    for col, cells in HOME_COLUMN.items():
        for c, r in cells:
            square(c, r, QColor(PLAYER_COLORS[col]).lighter(135))
    # centre: a four-sided pyramid lit from the top left
    cx = cy = 7.5 * cell
    tri = {0: [(6, 6), (6, 9)], 1: [(6, 6), (9, 6)], 2: [(9, 6), (9, 9)], 3: [(6, 9), (9, 9)]}
    shade = {0: 112, 1: 122, 2: 88, 3: 80}
    p.setPen(QPen(QColor(255, 255, 255, 120), max(1.0, cell * 0.03)))
    for col, ((x1, y1), (x2, y2)) in tri.items():
        path = QPainterPath(QPointF(x1 * cell, y1 * cell))
        path.lineTo(x2 * cell, y2 * cell)
        path.lineTo(cx, cy)
        path.closeSubpath()
        base = QColor(PLAYER_COLORS[col])
        p.setBrush(base.lighter(shade[col]) if shade[col] > 100 else base.darker(200 - shade[col]))
        p.drawPath(path)
    p.end()
    _board_cache[cell] = img
    return img


class LudoBoard(QQuickPaintedItem):
    """The Ludo board seen through a tilted camera: a wooden slab, raised squares and
    upright pawns that hop from square to square when they move."""
    hub = None
    STEP_S = 0.15  # one square of a move
    HOP = 0.55     # hop height, in cells

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self._cam = None
        self._cam_size = None
        self._shown = {}   # (colour, token) -> progress drawn
        self._anims = {}   # (colour, token) -> (path of cells, start time, step seconds, hop height)
        self._mid = None
        self.hub.roomChanged.connect(self.update)
        self.hub.frame.connect(self.update)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _animate(self):
        try:
            return float(self.hub.b.theme.get("animation") or 0) > 0
        except Exception:
            return True

    def _tick(self):
        if not self.isVisible() or self.hub is None:
            return
        g, n, legal = self.hub.ludo_view()
        if g is not None and (self._anims or legal):
            self.update()

    def _camera(self):
        size = (round(self.width()), round(self.height()))
        if self._cam is None or self._cam_size != size:
            self._cam = render3d.LudoCamera(max(1, size[0]), max(1, size[1]))
            self._cam_size = size
        return self._cam

    def _track_moves(self, g, colors):
        now = time.monotonic()
        if self.hub._room != self._mid:   # another match: no moves to replay
            self._mid = self.hub._room
            self._shown, self._anims = {}, {}
        for col in colors:
            for t in range(4):
                key = (col, t)
                new = g.s.tok[col][t]
                old = self._shown.get(key)
                self._shown[key] = new
                if old is None or old == new or not self._animate():
                    continue
                if new < 0:                      # captured: a long arc back to the yard
                    path, step, hop = [token_cell(col, t, old), token_cell(col, t, new)], 0.6, 3.0
                elif old < 0:                    # out of the yard
                    path = [token_cell(col, t, old)] + [token_cell(col, t, k) for k in range(0, new + 1)]
                    step, hop = self.STEP_S, self.HOP * 1.6
                elif new > old and new - old <= 12:
                    path, step, hop = [token_cell(col, t, k) for k in range(old, new + 1)], self.STEP_S, self.HOP
                else:
                    path, step, hop = [token_cell(col, t, old), token_cell(col, t, new)], 0.35, 1.2
                self._anims[key] = (path, now, step, hop)

    def _anim_pos(self, key, now):
        path, t0, step, hop = self._anims[key]
        seg = (now - t0) / step
        i = int(seg)
        if i >= len(path) - 1:
            del self._anims[key]
            return None
        f = seg - i
        e = f * f * (3 - 2 * f)
        (u0, v0), (u1, v1) = path[i], path[i + 1]
        return u0 + (u1 - u0) * e, v0 + (v1 - v0) * e, hop * 4 * f * (1 - f)

    def _pawns(self, g, n, legal, now):
        """(u, v, height in cells, colour, token) for every pawn, far ones first."""
        colors = LUDO_COLORS_FOR.get(n, [0, 1, 2, 3])
        self._track_moves(g, colors)
        spots, out = {}, []
        for col in colors:
            for t in range(4):
                if (col, t) in self._anims:
                    pos = self._anim_pos((col, t), now)
                    if pos is not None:
                        out.append((pos[0], pos[1], pos[2], col, t))
                        continue
                pos = token_cell(col, t, g.s.tok[col][t])
                spots.setdefault((round(pos[0], 2), round(pos[1], 2)), []).append((col, t))
        for (x, y), toks in spots.items():
            k = len(toks)
            for j, (col, t) in enumerate(toks):
                dx = (j - (k - 1) / 2) * 0.26 if k > 1 else 0
                bob = 0.0
                if col == g.turn and t in legal:
                    bob = 0.12 + 0.12 * math.sin(now * 5 + t)
                out.append((x + dx, y + (j * 0.04 if k > 1 else 0), bob, col, t))
        out.sort(key=lambda q: (q[1], q[0]))
        return out

    def paint(self, p):
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        cam = self._camera()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        F, T = cam.FRAME, cam.THICK
        lo, hi = -F, 15 + F
        # shadow on the table under the slab
        p.setPen(Qt.NoPen)
        for i in range(6):
            grow = 0.25 + i * 0.32
            p.setBrush(QColor(0, 0, 0, 22))
            p.drawPolygon(cam.quad(lo - grow, lo + 0.6 - grow * 0.4, hi + grow, hi + 0.9 + grow, -T - 0.05))
        # the slab: front face, then the frame on top
        front = QPolygonF([cam.pt(lo, hi, 0), cam.pt(hi, hi, 0), cam.pt(hi, hi, -T), cam.pt(lo, hi, -T)])
        g = QLinearGradient(cam.pt(7.5, hi, 0), cam.pt(7.5, hi, -T))
        g.setColorAt(0, QColor("#7c4a24"))
        g.setColorAt(0.15, QColor("#a8693a"))
        g.setColorAt(1, QColor("#4a2a12"))
        p.setBrush(g)
        p.drawPolygon(front)
        top = cam.quad(lo, lo, hi, hi)
        g = QLinearGradient(cam.pt(lo, lo), cam.pt(hi, hi))
        g.setColorAt(0, QColor("#c98a52"))
        g.setColorAt(0.5, QColor("#a96d3b"))
        g.setColorAt(1, QColor("#8a5428"))
        p.setBrush(g)
        p.drawPolygon(top)
        p.setPen(QPen(QColor(255, 230, 200, 120), 1.2))
        p.drawLine(cam.pt(lo, hi), cam.pt(hi, hi))
        # the board picture, tilted
        img = ludo_board_image()
        S = img.width()
        xf = QTransform()
        if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(S, 0), QPointF(S, S), QPointF(0, S)]),
                                 cam.quad(0, 0, 15, 15), xf):
            p.save()
            p.setTransform(xf, True)
            p.drawImage(0, 0, img)
            p.restore()
        # a soft light from the top left across the board
        g = QLinearGradient(cam.pt(0, 0), cam.pt(15, 15))
        g.setColorAt(0, QColor(255, 255, 255, 34))
        g.setColorAt(0.5, QColor(255, 255, 255, 0))
        g.setColorAt(1, QColor(0, 0, 0, 30))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPolygon(cam.quad(0, 0, 15, 15))
        g_, n, legal = self.hub.ludo_view() if self.hub else (None, 0, [])
        if g_ is None:
            return
        now = time.monotonic()
        pulse = 0.5 + 0.5 * math.sin(now * 6)
        # glowing rings where my legal tokens stand
        for t in legal:
            u, v = token_cell(g_.turn, t, g_.s.tok[g_.turn][t])
            col = QColor(PLAYER_COLORS[g_.turn])
            for i, a in enumerate((60, 110)):
                p.setBrush(QColor(255, 255, 255, int(a * (0.5 + 0.5 * pulse))) if i else QColor(col.red(), col.green(), col.blue(), a))
                p.drawPolygon(cam.circle(u, v, 0.48 - i * 0.1))
        for u, v, hh, col, t in self._pawns(g_, n, legal, now):
            k = cam.unit(u, v)
            base = cam.pt(u, v, 0)
            lift = cam.pt(u, v, 0).y() - cam.pt(u, v, hh).y()
            glow = (0.4 + 0.6 * pulse) if (col == g_.turn and t in legal) else 0.0
            render3d.draw_pawn(p, base, k * 1.05, PLAYER_COLORS[col], lift, 0.36, glow)

    @staticmethod
    def _star(p, x, y, r, color):
        path = QPainterPath()
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            rr = r if k % 2 == 0 else r * 0.45
            pt = QPointF(x + rr * math.cos(a), y + rr * math.sin(a))
            path.moveTo(pt) if k == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)

    @Slot(float, float, result=int)
    def tokenAt(self, x, y):
        """The legal token of mine under (x, y) (its pawn or its square), or -1."""
        g, n, legal = self.hub.ludo_view()
        if g is None or not legal:
            return -1
        cam = self._camera()
        best, bd = -1, None
        for t in legal:
            u, v = token_cell(g.turn, t, g.s.tok[g.turn][t])
            k = cam.unit(u, v)
            for q in (cam.pt(u, v, 0), cam.pt(u, v, 0) - QPointF(0, k * 0.5)):
                d = math.hypot(q.x() - x, q.y() - y)
                if d < k * 0.62 and (bd is None or d < bd):
                    best, bd = t, d
        return best


_tiles_cache = [None, None]  # tiles bytes, image


WALL_H, CRATE_H = 11, 8  # how far walls and crates stand up, in arena pixels


def arena_tiles_image(tiles):
    """The arena floor, walls and crates, drawn once per change of the walls. Walls and
    crates stand up from the floor: a lit top face, a darker front face and a shadow."""
    if tiles == _tiles_cache[0] and _tiles_cache[1] is not None:
        return _tiles_cache[1]
    W, H = ARENA_PX_W, ARENA_PX_H
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    # floor: a lit centre fading to darker corners, with tiles
    g = QRadialGradient(QPointF(W / 2, H / 2), W * 0.62)
    g.setColorAt(0, QColor("#2b3a55"))
    g.setColorAt(1, QColor("#121a2b"))
    p.fillRect(QRectF(0, 0, W, H), g)
    p.setPen(Qt.NoPen)
    for ty in range(30):
        for tx in range(40):
            if (tx + ty) % 2 == 0:
                p.setBrush(QColor(255, 255, 255, 7))
                p.drawRect(QRectF(tx * 32, ty * 32, 32, 32))
    p.setPen(QPen(QColor(255, 255, 255, 14), 1))
    for x in range(0, W, 32):
        p.drawLine(x, 0, x, H)
    for y in range(0, H, 32):
        p.drawLine(0, y, W, y)

    def at(tx, ty):
        return tiles[ty * 40 + tx] if 0 <= tx < 40 and 0 <= ty < 30 else 0

    # shadows first, cast to the bottom right
    p.setPen(Qt.NoPen)
    for i, t in enumerate(tiles):
        if not t:
            continue
        x, y = (i % 40) * 32, (i // 40) * 32
        hgt = WALL_H if t == cores.TILE_HARD else CRATE_H
        inset = 0 if t == cores.TILE_HARD else 3
        for k, a in enumerate((34, 30, 26)):
            d = hgt * (0.55 + 0.3 * k)
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(QRectF(x + inset + d * 0.7, y + inset + d * 0.45, 32 - 2 * inset, 32 - 2 * inset), 6, 6)
    # blocks, row by row so nearer rows overlap farther ones
    for ty in range(30):
        for tx in range(40):
            t = at(tx, ty)
            if not t:
                continue
            x, y = tx * 32, ty * 32
            if t == cores.TILE_HARD:
                hgt = WALL_H
                top = QRectF(x, y - hgt, 32, 32)
                if at(tx, ty + 1) != cores.TILE_HARD:   # front face shows
                    fg = QLinearGradient(QPointF(x, y + 32 - hgt), QPointF(x, y + 32))
                    fg.setColorAt(0, QColor("#475569"))
                    fg.setColorAt(1, QColor("#283244"))
                    p.setBrush(fg)
                    p.drawRect(QRectF(x, y + 32 - hgt, 32, hgt))
                tg = QLinearGradient(top.topLeft(), top.bottomRight())
                tg.setColorAt(0, QColor("#94a3b8"))
                tg.setColorAt(1, QColor("#64748b"))
                p.setBrush(tg)
                p.drawRect(top)
                p.setPen(QPen(QColor(255, 255, 255, 60), 1.5))
                if at(tx, ty - 1) != cores.TILE_HARD:
                    p.drawLine(QPointF(x + 1, top.top() + 1), QPointF(x + 31, top.top() + 1))
                if at(tx - 1, ty) != cores.TILE_HARD:
                    p.drawLine(QPointF(x + 1, top.top() + 1), QPointF(x + 1, top.bottom() - 1))
                p.setPen(QPen(QColor(0, 0, 0, 40), 1))
                p.drawLine(QPointF(x + 16, top.top() + 4), QPointF(x + 16, top.bottom() - 4))
                p.setPen(Qt.NoPen)
            else:
                hgt = CRATE_H
                wood = QColor(["#c2702a", "#b7791f", "#9a4f17"][min(2, t - 1)])
                body = QRectF(x + 3, y + 3 - hgt, 26, 26)
                p.setBrush(wood.darker(170))
                p.drawRoundedRect(QRectF(x + 3, y + 3, 26, 26), 3, 3)   # front face
                tg = QLinearGradient(body.topLeft(), body.bottomRight())
                tg.setColorAt(0, wood.lighter(125))
                tg.setColorAt(1, wood.darker(110))
                p.setBrush(tg)
                p.drawRoundedRect(body, 3, 3)
                p.setPen(QPen(wood.darker(160), 2))
                p.drawRect(body.adjusted(3, 3, -3, -3))
                p.drawLine(body.topLeft() + QPointF(4, 4), body.bottomRight() - QPointF(4, 4))
                p.drawLine(body.topRight() + QPointF(-4, 4), body.bottomLeft() + QPointF(4, -4))
                p.setPen(QPen(QColor(255, 255, 255, 70), 1.2))
                p.drawLine(body.topLeft() + QPointF(2, 1), body.topRight() + QPointF(-2, 1))
                p.setPen(Qt.NoPen)
    p.end()
    _tiles_cache[0], _tiles_cache[1] = tiles, img
    return img


def _draw_zone(p, a, W, H, width):
    r = a.s.zone_r  # pixels
    if 0 < r < 800:
        path = QPainterPath()
        path.addRect(QRectF(0, 0, W, H))
        inner = QPainterPath()
        inner.addEllipse(QPointF(W / 2, H / 2), r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(239, 68, 68, 55))
        p.drawPath(path.subtracted(inner))
        p.setPen(QPen(QColor(239, 68, 68, 200), width, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(W / 2, H / 2), r, r)


def _draw_tank(p, v, col, tick):
    """One vehicle at the origin: a shadow on the floor, tracks, a shaded hull and a round turret."""
    p.save()
    p.rotate(v["angle"])
    rad = math.radians(v["angle"])
    # the shadow falls to the bottom right whatever way the vehicle faces
    p.save()
    p.rotate(-v["angle"])
    p.translate(5, 7)
    p.rotate(v["angle"])
    p.setPen(Qt.NoPen)
    for k, a in enumerate((40, 34, 28)):
        p.setBrush(QColor(0, 0, 0, a))
        p.drawRoundedRect(QRectF(-18 - k, -14 - k, 36 + 2 * k, 28 + 2 * k), 8 + k, 8 + k)
    p.restore()
    # tracks, with treads that move as it drives
    tread = (v["x"] * math.cos(rad) + v["y"] * math.sin(rad)) % 6
    for side in (-1, 1):
        tr = QRectF(-18, -15 if side < 0 else 8, 36, 7)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1f2937"))
        p.drawRoundedRect(tr, 3.5, 3.5)
        p.setPen(QPen(QColor("#4b5563"), 1.4))
        x = -18 + (6 - tread)
        while x < 18:
            p.drawLine(QPointF(x, tr.top() + 1), QPointF(x, tr.bottom() - 1))
            x += 6
    # hull
    base = QColor("#ffffff") if v["hit"] else col
    hull = QRectF(-16, -10, 32, 20)
    g = QLinearGradient(QPointF(0, -10), QPointF(0, 10))
    g.setColorAt(0, base.lighter(145))
    g.setColorAt(0.45, base)
    g.setColorAt(1, base.darker(160))
    p.setPen(QPen(base.darker(230), 1.5))
    p.setBrush(g)
    p.drawRoundedRect(hull, 6, 6)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 55))
    p.drawRoundedRect(QRectF(-13, -8, 26, 5), 2.5, 2.5)
    # barrel
    bg = QLinearGradient(QPointF(0, -3), QPointF(0, 3))
    bg.setColorAt(0, QColor("#cbd5e1"))
    bg.setColorAt(0.5, QColor("#64748b"))
    bg.setColorAt(1, QColor("#1e293b"))
    p.setPen(QPen(QColor("#0f172a"), 1))
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(4, -3, 20, 6), 2, 2)
    p.setBrush(QColor("#0f172a"))
    p.drawRect(QRectF(22, -3.5, 3, 7))
    # turret: a lit dome
    tg = QRadialGradient(QPointF(-3, -4), 13)
    tg.setColorAt(0, base.lighter(175))
    tg.setColorAt(0.5, base.darker(110))
    tg.setColorAt(1, base.darker(190))
    p.setPen(QPen(base.darker(240), 1.3))
    p.setBrush(tg)
    p.drawEllipse(QPointF(0, 0), 9.5, 9.5)
    if v["boost"]:   # exhaust flame that flickers
        fl = 7 + 4 * ((tick * 7919) % 5) / 4.0
        fg = QRadialGradient(QPointF(-19, 0), fl)
        fg.setColorAt(0, QColor(255, 255, 200, 240))
        fg.setColorAt(0.4, QColor(251, 146, 60, 200))
        fg.setColorAt(1, QColor(239, 68, 68, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(fg)
        p.drawEllipse(QPointF(-19 - fl * 0.4, 0), fl, fl * 0.55)
    p.restore()


def _draw_blast(p, x, y, age, seed):
    """A knockout: a fireball that swells and fades, a shock ring and flying sparks."""
    p.save()
    p.translate(x, y)
    t = age / 1.4
    if age < 0.7:
        r = 14 + 46 * (age / 0.7) ** 0.5
        fb = QRadialGradient(QPointF(0, 0), r)
        a = int(255 * (1 - age / 0.7))
        fb.setColorAt(0, QColor(255, 255, 220, a))
        fb.setColorAt(0.35, QColor(253, 186, 116, a))
        fb.setColorAt(0.7, QColor(239, 68, 68, int(a * 0.7)))
        fb.setColorAt(1, QColor(120, 20, 20, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(fb)
        p.drawEllipse(QPointF(0, 0), r, r)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, int(220 * (1 - t))), 3 * (1 - t) + 1))
    p.drawEllipse(QPointF(0, 0), 20 + 80 * t, 20 + 80 * t)
    p.setPen(Qt.NoPen)
    for i in range(14):
        ang = ((seed * 37 + i * 97) % 360) * math.pi / 180
        sp = 60 + (seed * 13 + i * 29) % 70
        d = sp * age
        px, py = math.cos(ang) * d, math.sin(ang) * d + 30 * age * age
        p.setBrush(QColor(255, 200 - i * 6, 80, int(255 * (1 - t))))
        p.drawEllipse(QPointF(px, py), 2.6 * (1 - t) + 0.6, 2.6 * (1 - t) + 0.6)
    # smoke that lingers
    sm = QRadialGradient(QPointF(0, -10 * age), 30 + 20 * age)
    sm.setColorAt(0, QColor(30, 30, 40, int(120 * (1 - t))))
    sm.setColorAt(1, QColor(30, 30, 40, 0))
    p.setBrush(sm)
    p.drawEllipse(QPointF(0, -10 * age), 30 + 20 * age, 30 + 20 * age)
    p.restore()


class ArenaView(QQuickPaintedItem):
    """The arena through the hub's camera: the whole arena, a vehicle followed up close,
    or a free camera; knockout replays play here too."""
    hub = None
    W, H = ARENA_PX_W, ARENA_PX_H

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self.skids = []  # (x, y, age) for drifting vehicles
        self._xf = (0.0, 0.0, 1.0)  # screen = (arena - centre) * scale + offset
        self.hub.frame.connect(self.update)
        self.hub.roomChanged.connect(self.update)

    @Slot(float, float, result=int)
    def seatAt(self, x, y):
        """The vehicle under a click, -1 if none."""
        a, _ = self.hub.arena_view() if self.hub else (None, None)
        if a is None:
            return -1
        ox, oy, s = self._xf
        ax, ay = (x - ox) / s, (y - oy) / s
        best, best_d = -1, 40.0 ** 2
        for v in a.vehicles():
            d = (v["x"] - ax) ** 2 + (v["y"] - ay) ** 2
            if d < best_d:
                best, best_d = v["seat"], d
        return best

    def paint(self, p):
        hub = self.hub
        a, me = hub.arena_view() if hub else (None, None)
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        hub.view_size = (w, h)
        if a is None:
            return
        cx, cy, z = hub.view or (self.W / 2, self.H / 2, 1.0)
        s = min(w / self.W, h / self.H) * z
        ox, oy = w / 2 - cx * s, h / 2 - cy * s
        self._xf = (ox, oy, s)
        p.setRenderHint(QPainter.Antialiasing)
        p.save()
        # a short shake of the camera while my own vehicle is being hit
        if me is not None and 0 <= me < a.s.opt.players and a.s.v[me].alive and a.s.v[me].hit_flash < 6:
            k = (6 - a.s.v[me].hit_flash) * 1.2
            p.translate(k * math.sin(a.tick * 2.7), k * math.cos(a.tick * 3.1))
        p.translate(ox, oy)
        p.scale(s, s)
        p.drawImage(0, 0, arena_tiles_image(a.tiles()))
        _draw_zone(p, a, self.W, self.H, 3)
        # skid marks
        vs = a.vehicles()
        for v in vs:
            if v["alive"] and v["drifting"]:
                self.skids.append([v["x"], v["y"], 0])
        self.skids = [[x, y, age + 1] for x, y, age in self.skids[-400:] if age < 90]
        p.setPen(Qt.NoPen)
        for x, y, age in self.skids:
            p.setBrush(QColor(0, 0, 0, int(90 * (1 - age / 90.0))))
            p.drawEllipse(QPointF(x, y), 5, 5)
        now = time.monotonic()
        # pickups: gems that float and spin above their shadow
        icons = {"heal": "+", "rapid": "»", "ricochet": "↯", "boost": "⚡", "shield": "◈"}
        gem = {"heal": "#22c55e", "rapid": "#f59e0b", "ricochet": "#a855f7", "boost": "#f97316", "shield": "#38bdf8"}
        f = QFont()
        f.setPixelSize(15)
        f.setBold(True)
        for i, pu in enumerate(a.pickups()):
            bob = 5 + 4 * math.sin(now * 3 + i)
            x, y = pu["x"], pu["y"]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, int(70 - bob * 3)))
            p.drawEllipse(QPointF(x + 3, y + 6), 13 - bob * 0.4, 6 - bob * 0.2)
            c = QColor(gem.get(pu["kind"], "#facc15"))
            halo = QRadialGradient(QPointF(x, y - bob), 26)
            halo.setColorAt(0, QColor(c.red(), c.green(), c.blue(), 110))
            halo.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
            p.setBrush(halo)
            p.drawEllipse(QPointF(x, y - bob), 26, 26)
            wobble = 0.75 + 0.25 * abs(math.cos(now * 2.2 + i))  # turning: the gem narrows and widens
            d = QPolygonF([QPointF(x, y - bob - 15), QPointF(x + 13 * wobble, y - bob),
                           QPointF(x, y - bob + 15), QPointF(x - 13 * wobble, y - bob)])
            gg = QLinearGradient(QPointF(x - 12, y - bob - 14), QPointF(x + 12, y - bob + 14))
            gg.setColorAt(0, c.lighter(160))
            gg.setColorAt(0.5, c)
            gg.setColorAt(1, c.darker(170))
            p.setPen(QPen(c.darker(220), 1.5))
            p.setBrush(gg)
            p.drawPolygon(d)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawPolygon(QPolygonF([QPointF(x, y - bob - 15), QPointF(x - 13 * wobble, y - bob), QPointF(x, y - bob)]))
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(x - 14, y - bob - 14, 28, 28), Qt.AlignCenter, icons.get(pu["kind"], "?"))
        # shots: a hot core in a coloured glow
        p.setPen(Qt.NoPen)
        for b in a.bullets():
            c = QColor(PLAYER_COLORS[b["owner"] % 5])
            glow = QRadialGradient(QPointF(b["x"], b["y"]), 13)
            glow.setColorAt(0, QColor(c.red(), c.green(), c.blue(), 170))
            glow.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(b["x"], b["y"]), 13, 13)
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawEllipse(QPointF(b["x"] + 4, b["y"] + 6), 4, 3)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(b["x"], b["y"]), 3.4, 3.4)
        # knockouts in the last moment: a fireball, a shock ring and sparks
        for k in a.feed():
            age = (a.tick - k["tick"]) / float(cores.ARENA_TPS)
            if 0 <= age < 1.4 and 0 <= k["victim"] < len(vs):
                v = vs[k["victim"]]
                _draw_blast(p, v["x"], v["y"], age, k["tick"] * 7 + k["victim"])
        # vehicles
        follow = hub.followed_seat()
        names = hub._arena_names()
        label = z > 1.25 or me is None
        nf = QFont()
        nf.setPixelSize(13)
        nf.setBold(True)
        for v in sorted(vs, key=lambda q: (q["alive"], q["y"])):
            col = QColor(PLAYER_COLORS[v["seat"]])
            p.save()
            p.translate(v["x"], v["y"])
            if not v["alive"]:
                p.setOpacity(0.35)
            _draw_tank(p, v, col, a.tick)
            if v["shield"] > 0:
                sg = QRadialGradient(QPointF(0, -4), 25)
                sg.setColorAt(0.7, QColor(56, 189, 248, 0))
                sg.setColorAt(0.92, QColor(56, 189, 248, 120))
                sg.setColorAt(1.0, QColor(186, 230, 253, 200))
                p.setPen(Qt.NoPen)
                p.setBrush(sg)
                p.drawEllipse(QPointF(0, -4), 25, 25)
            if v["alive"]:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 150))
                p.drawRoundedRect(QRectF(-19, -38, 38, 6), 3, 3)
                hg = QLinearGradient(QPointF(0, -38), QPointF(0, -32))
                hc = QColor("#22c55e") if v["hp"] > 40 else QColor("#ef4444")
                hg.setColorAt(0, hc.lighter(140))
                hg.setColorAt(1, hc.darker(120))
                p.setBrush(hg)
                p.drawRoundedRect(QRectF(-18, -37, 36 * v["hp"] / 100.0, 4), 2, 2)
            if label and v["seat"] < len(names):
                p.setFont(nf)
                p.setPen(QColor(0, 0, 0, 160))
                p.drawText(QRectF(-79, -57, 160, 18), Qt.AlignCenter, names[v["seat"]])
                p.setPen(QColor(255, 255, 255, 235))
                p.drawText(QRectF(-80, -58, 160, 18), Qt.AlignCenter, names[v["seat"]])
            if v["seat"] == me:
                p.setPen(QPen(QColor(255, 255, 255, 220), 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(0, 2), 27, 18)
            elif v["seat"] == follow:
                p.setPen(QPen(QColor("#facc15"), 2.5, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(0, 2), 28, 19)
            p.restore()
        p.restore()
        # countdown, in screen space so it shows whatever the camera does
        if a.phase == cores.ARENA_COUNTDOWN:
            left = a.s.opt.countdown_s - a.tick // cores.ARENA_TPS
            f.setPixelSize(int(min(w, h) * 0.18))
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, str(max(1, left)))


class ArenaMinimap(QQuickPaintedItem):
    """The whole arena in small, with every vehicle and the part the camera shows."""
    hub = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self.hub.frame.connect(self.update)

    def paint(self, p):
        hub = self.hub
        a, me = hub.arena_view() if hub else (None, None)
        if a is None:
            return
        W, H = ARENA_PX_W, ARENA_PX_H
        s = min(self.width() / W, self.height() / H)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate((self.width() - W * s) / 2, (self.height() - H * s) / 2)
        p.scale(s, s)
        p.setOpacity(0.85)
        p.drawImage(QRectF(0, 0, W, H), arena_tiles_image(a.tiles()))
        p.setOpacity(1.0)
        _draw_zone(p, a, W, H, 2 / s)
        follow = hub.followed_seat()
        for v in a.vehicles():
            if not v["alive"]:
                p.setPen(QPen(QColor(255, 255, 255, 120), 3 / s))
                d = 5 / s
                p.drawLine(QPointF(v["x"] - d, v["y"] - d), QPointF(v["x"] + d, v["y"] + d))
                p.drawLine(QPointF(v["x"] + d, v["y"] - d), QPointF(v["x"] - d, v["y"] + d))
                continue
            p.setPen(QPen(QColor("#0f172a"), 1.5 / s))
            p.setBrush(QColor(PLAYER_COLORS[v["seat"]]))
            p.drawEllipse(QPointF(v["x"], v["y"]), 5 / s, 5 / s)
            if v["seat"] in (me, follow):
                p.setPen(QPen(QColor("#ffffff" if v["seat"] == me else "#facc15"), 1.5 / s))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(v["x"], v["y"]), 8 / s, 8 / s)
        p.setPen(QPen(QColor(255, 255, 255, 230), 2 / s))
        p.setBrush(QColor(255, 255, 255, 25))
        p.drawRect(hub.visible_rect())
