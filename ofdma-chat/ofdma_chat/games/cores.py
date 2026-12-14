# SPDX-License-Identifier: GPL-3.0-or-later
"""Python side of the C++ game cores (games/core), through their C ABI and ctypes.

The structures here mirror ludo.h and arena.h field for field (all int32, plus the
wall tiles as bytes), so a state's bytes are the same on both sides and can go on
the air as they are. load() checks the sizes against the library.

The library is looked for in $OFDMA_GAMES_LIB, then games/core/build next to this
package's checkout, then next to this file. Build it with games/core/build.sh.
"""

import ctypes
import os
import sys

I32 = ctypes.c_int32
U64 = ctypes.c_uint64

LUDO_BASE, LUDO_LAST_TRACK, LUDO_HOME = -1, 50, 56
LUDO_ROLL, LUDO_MOVE, LUDO_OVER = 0, 1, 2
LUDO_EV_NONE, LUDO_EV_ROLLED, LUDO_EV_PASS, LUDO_EV_FORFEIT, LUDO_EV_MOVED = 0, 1, 2, 3, 4

ARENA_TPS = 30
ARENA_MAX_PLAYERS = 5
ARENA_W, ARENA_H, ARENA_TILE = 40, 30, 32
ARENA_COUNTDOWN, ARENA_PLAYING, ARENA_OVER = 0, 1, 2
TILE_HARD = 255
BTN_FIRE = 1
POWERUPS = {1: "heal", 2: "rapid", 3: "ricochet", 4: "boost", 5: "shield"}


def _fields(*names):
    return [(n, I32) for n in names]


class LudoOptions(ctypes.Structure):
    _fields_ = _fields("players", "enter_on_one", "safe_squares", "team_play", "move_timer_s",
                       "capture_bonus", "three_sixes_forfeit", "exact_finish", "blockades",
                       "bonus_six", "home_bonus")


class LudoEvent(ctypes.Structure):
    _fields_ = _fields("kind", "color", "token", "from_", "to", "die", "captured", "extra")


class LudoState(ctypes.Structure):
    _fields_ = [("version", I32), ("opt", LudoOptions), ("active", I32 * 4), ("tok", (I32 * 4) * 4),
                ("turn", I32), ("phase", I32), ("die", I32), ("sixes", I32), ("move_no", I32),
                ("rank", I32 * 4), ("nfinished", I32), ("winner_mask", I32), ("last", LudoEvent)]


class ArenaOptions(ctypes.Structure):
    _fields_ = _fields("players", "teams", "countdown_s", "shrink_start_s", "shrink_len_s",
                       "time_limit_s", "powerups", "crate_percent", "ai_mask")


class ArenaVehicle(ctypes.Structure):
    _fields_ = _fields("x", "y", "vx", "vy", "angle", "hp", "alive", "team", "cooldown", "shield",
                       "rapid", "ricochet", "boost", "kills", "place", "drifting", "last_input",
                       "hit_flash")


class ArenaBullet(ctypes.Structure):
    _fields_ = _fields("x", "y", "vx", "vy", "owner", "life", "bounces", "max_bounces", "age")


class ArenaPickup(ctypes.Structure):
    _fields_ = _fields("x", "y", "kind", "active")


class ArenaFeed(ctypes.Structure):
    _fields_ = _fields("tick", "killer", "victim")


class ArenaState(ctypes.Structure):
    _fields_ = [("version", I32), ("tick", I32), ("phase", I32), ("winner", I32), ("rng_lo", I32),
                ("rng_hi", I32), ("zone_r", I32), ("next_pickup", I32), ("alive", I32),
                ("feed_head", I32), ("opt", ArenaOptions), ("v", ArenaVehicle * 5),
                ("b", ArenaBullet * 64), ("pu", ArenaPickup * 4), ("feed", ArenaFeed * 8),
                ("tiles", ctypes.c_uint8 * (ARENA_W * ARENA_H))]


_lib = None


def _candidates():
    env = os.environ.get("OFDMA_GAMES_LIB")
    if env:
        yield env
    names = {"darwin": ["libofdma_games.dylib"], "win32": ["ofdma_games.dll", "libofdma_games.dll"]}.get(
        sys.platform, ["libofdma_games.so"])
    here = os.path.dirname(os.path.abspath(__file__))
    checkout = os.path.abspath(os.path.join(here, "..", "..", "..", "games", "core", "build"))
    for d in (checkout, here):
        for n in names:
            yield os.path.join(d, n)


def available():
    try:
        load()
        return True
    except OSError:
        return False


def load():
    """The library, loaded once. Raises OSError if it can't be found or doesn't match."""
    global _lib
    if _lib is not None:
        return _lib
    tried = []
    for path in _candidates():
        if os.path.exists(path):
            lib = ctypes.CDLL(path)
            break
        tried.append(path)
    else:
        raise OSError("game cores library not found (build games/core/build.sh); tried: " + ", ".join(tried))
    p, cp = ctypes.c_void_p, ctypes.c_char_p
    sig = {
        "ofg_abi_version": (ctypes.c_int, []),
        "ofg_ludo_state_size": (ctypes.c_int, []),
        "ofg_ludo_options_size": (ctypes.c_int, []),
        "ofg_ludo_default_options": (None, [p]),
        "ofg_ludo_init": (ctypes.c_int, [p, p]),
        "ofg_ludo_roll": (ctypes.c_int, [p, ctypes.c_int]),
        "ofg_ludo_legal": (ctypes.c_int, [p, p]),
        "ofg_ludo_move": (ctypes.c_int, [p, ctypes.c_int]),
        "ofg_ludo_ai": (ctypes.c_int, [p, ctypes.c_int, U64]),
        "ofg_ludo_square": (ctypes.c_int, [ctypes.c_int, ctypes.c_int]),
        "ofg_ludo_hash": (U64, [p]),
        "ofg_arena_state_size": (ctypes.c_int, []),
        "ofg_arena_options_size": (ctypes.c_int, []),
        "ofg_arena_default_options": (None, [p]),
        "ofg_arena_init": (ctypes.c_int, [p, p, U64]),
        "ofg_arena_step": (None, [p, p]),
        "ofg_arena_ai_input": (I32, [p, ctypes.c_int]),
        "ofg_arena_hash": (U64, [p]),
        "ofg_snap_max": (ctypes.c_int, []),
        "ofg_snap_encode": (ctypes.c_int, [p, p, cp, ctypes.c_int]),
        "ofg_snap_peek": (ctypes.c_int, [cp, ctypes.c_int, p, p]),
        "ofg_snap_decode": (ctypes.c_int, [p, cp, ctypes.c_int, p]),
    }
    for name, (res, args) in sig.items():
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args
    if lib.ofg_abi_version() != 1:
        raise OSError("game cores library has another ABI version")
    for struct, fn in ((LudoState, lib.ofg_ludo_state_size), (LudoOptions, lib.ofg_ludo_options_size),
                       (ArenaState, lib.ofg_arena_state_size), (ArenaOptions, lib.ofg_arena_options_size)):
        if ctypes.sizeof(struct) != fn():
            raise OSError("game cores library does not match %s (%d != %d bytes)" %
                          (struct.__name__, fn(), ctypes.sizeof(struct)))
    _lib = lib
    return lib


def _ref(x):
    return ctypes.byref(x) if x is not None else None


# ---------------------------------------------------------------- Ludo

def ludo_options(**kw):
    o = LudoOptions()
    load().ofg_ludo_default_options(ctypes.byref(o))
    for k, v in kw.items():
        if not hasattr(o, k):
            raise KeyError(k)
        setattr(o, k, int(v))
    return o


def options_dict(o):
    return {name: getattr(o, name) for name, _ in o._fields_}


class Ludo:
    """One Ludo board. Every station applies the same rolls and moves."""

    def __init__(self, options=None, state=None):
        self.lib = load()
        self.s = LudoState()
        if state is not None:
            self.load_bytes(state)
        elif self.lib.ofg_ludo_init(ctypes.byref(self.s), ctypes.byref(options or ludo_options())) != 0:
            raise ValueError("bad Ludo options")

    def roll(self, value):
        n = self.lib.ofg_ludo_roll(ctypes.byref(self.s), int(value))
        if n < 0:
            raise ValueError("no roll due")
        return n

    def legal(self):
        out = (I32 * 4)()
        n = self.lib.ofg_ludo_legal(ctypes.byref(self.s), out)
        return list(out[:n])

    def move(self, token):
        if self.lib.ofg_ludo_move(ctypes.byref(self.s), int(token)) != 0:
            raise ValueError("illegal move")

    def ai(self, level=2, seed=0):
        return self.lib.ofg_ludo_ai(ctypes.byref(self.s), int(level), seed & 0xFFFFFFFFFFFFFFFF)

    def hash(self):
        return self.lib.ofg_ludo_hash(ctypes.byref(self.s))

    def square(self, color, progress):
        return self.lib.ofg_ludo_square(color, progress)

    def to_bytes(self):
        return bytes(self.s)

    def load_bytes(self, data):
        if len(data) != ctypes.sizeof(LudoState):
            raise ValueError("wrong Ludo state size")
        ctypes.memmove(ctypes.byref(self.s), data, len(data))

    @property
    def turn(self):
        return self.s.turn

    @property
    def phase(self):
        return self.s.phase

    def tokens(self, color):
        return list(self.s.tok[color])


# ---------------------------------------------------------------- arena

def arena_options(**kw):
    o = ArenaOptions()
    load().ofg_arena_default_options(ctypes.byref(o))
    for k, v in kw.items():
        if not hasattr(o, k):
            raise KeyError(k)
        setattr(o, k, int(v))
    return o


def pack_input(throttle=0, steer=0, fire=False, lag=0):
    t = max(-127, min(127, int(throttle))) & 0xFF
    s = max(-127, min(127, int(steer))) & 0xFF
    v = t | (s << 8) | ((BTN_FIRE if fire else 0) << 16) | (max(0, min(15, int(lag))) << 20)
    return v - (1 << 32) if v >= 1 << 31 else v


def unpack_input(v):
    u = v & 0xFFFFFFFF
    t, s = u & 0xFF, (u >> 8) & 0xFF
    return {"throttle": t - 256 if t > 127 else t, "steer": s - 256 if s > 127 else s,
            "fire": bool((u >> 16) & BTN_FIRE), "lag": (u >> 20) & 0xF}


class Arena:
    """One arena match state, stepped 30 times a second."""

    def __init__(self, options=None, seed=1, state=None):
        self.lib = load()
        self.s = ArenaState()
        if state is not None:
            self.load_bytes(state)
        elif self.lib.ofg_arena_init(ctypes.byref(self.s), ctypes.byref(options or arena_options()),
                                     seed & 0xFFFFFFFFFFFFFFFF) != 0:
            raise ValueError("bad arena options")

    def step(self, packed_inputs):
        arr = (I32 * 5)(*([int(x) for x in packed_inputs] + [0] * 5)[:5])
        self.lib.ofg_arena_step(ctypes.byref(self.s), arr)

    def ai_input(self, seat):
        return self.lib.ofg_arena_ai_input(ctypes.byref(self.s), seat)

    def hash(self):
        return self.lib.ofg_arena_hash(ctypes.byref(self.s))

    def copy(self):
        a = Arena.__new__(Arena)
        a.lib = self.lib
        a.s = ArenaState()
        ctypes.pointer(a.s)[0] = self.s
        return a

    def to_bytes(self):
        return bytes(self.s)

    def load_bytes(self, data):
        if len(data) != ctypes.sizeof(ArenaState):
            raise ValueError("wrong arena state size")
        ctypes.memmove(ctypes.byref(self.s), data, len(data))

    @property
    def tick(self):
        return self.s.tick

    @property
    def phase(self):
        return self.s.phase

    def vehicles(self):
        """Seat, position and state of each vehicle, in pixels and degrees, for drawing."""
        out = []
        for i in range(self.s.opt.players):
            v = self.s.v[i]
            out.append({"seat": i, "x": v.x / 65536.0, "y": v.y / 65536.0, "angle": v.angle * 360.0 / 65536.0,
                        "hp": v.hp, "alive": bool(v.alive), "team": v.team, "shield": v.shield,
                        "kills": v.kills, "place": v.place, "drifting": bool(v.drifting),
                        "boost": v.boost > 0, "rapid": v.rapid > 0, "ricochet": v.ricochet > 0,
                        "hit": v.hit_flash < 6})
        return out

    def bullets(self):
        return [{"x": b.x / 65536.0, "y": b.y / 65536.0, "owner": b.owner} for b in self.s.b if b.life > 0]

    def pickups(self):
        return [{"x": p.x / 65536.0, "y": p.y / 65536.0, "kind": POWERUPS.get(p.kind, "?")}
                for p in self.s.pu if p.active]

    def tiles(self):
        return bytes(self.s.tiles)

    def feed(self):
        n = min(self.s.feed_head, 8)
        return [{"tick": f.tick, "killer": f.killer, "victim": f.victim}
                for f in (self.s.feed[(self.s.feed_head - 1 - k) % 8] for k in range(n))]


def snap_encode(cur, base=None):
    lib = load()
    buf = ctypes.create_string_buffer(lib.ofg_snap_max())
    n = lib.ofg_snap_encode(ctypes.byref(cur.s), _ref(base.s if base else None), buf, len(buf))
    if n <= 0:
        raise ValueError("snapshot did not fit")
    return buf.raw[:n]


def snap_peek(data):
    """(tick, base tick or -1 for a full snapshot), or None for bad data."""
    t, b = I32(), I32()
    if load().ofg_snap_peek(data, len(data), ctypes.byref(t), ctypes.byref(b)) != 0:
        return None
    return t.value, b.value


def snap_decode(data, base=None):
    """The Arena the snapshot holds. Raises ValueError on bad data or the wrong baseline."""
    out = Arena.__new__(Arena)
    out.lib = load()
    out.s = ArenaState()
    rc = out.lib.ofg_snap_decode(_ref(base.s if base else None), data, len(data), ctypes.byref(out.s))
    if rc != 0:
        raise ValueError("bad snapshot" if rc == -1 else "snapshot needs another baseline")
    return out
