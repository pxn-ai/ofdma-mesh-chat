#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Chat engine: everything the chat app does, without the UI.

Every user action (message, edit, delete, reaction, pin, vote, group change) is an
event in a replicated log, numbered n = 1, 2, 3... per (chat, origin), where the
origin is the install id of the app that made it. Events go straight to the chat's
members over the MAC (reliable, port 1). A station that was away catches up by
pulling: it sends a peer its high-water marks and gets back what it misses. Pulls
start when a peer appears (or reappears), and a digest exchanged every 30 s
catches anything else. Edits, reactions and so on are applied whatever order they
arrive in (latest timestamp wins), so every station ends with the same history.

Live state goes unreliable on port 2: presence (every 3 s) and typing. Delivery
receipts and read marks go reliably on port 1. Files and images are blobs fetched
in 16 kB chunks on port 3, resumable, from the sender or any member that has them.

The engine is single-threaded: call tick() often (every 20-50 ms). Listeners get
(kind, *args) notifications: ("chat", chat), ("message", chat, origin, n),
("typing", chat), ("contact", iid), ("receipts", chat), ("file", fid),
("incoming", chat, origin, n) for a new message from someone else, ("link",).
"""

import collections
import hashlib
import os
import random
import time

from . import wire

PORT_CHAT = 1
PORT_LIVE = 2
PORT_FILE = 3
PORT_VOICE = 4
PORT_GAME = 5
APP_PORTS = (PORT_CHAT, PORT_LIVE, PORT_FILE, PORT_VOICE, PORT_GAME)

ALL = "all"
CHUNK = 16384
PRESENCE_EVERY = 3.0
PRESENCE_TIMEOUT = 10.0
TYPING_EVERY = 2.0
TYPING_SHOW = 5.0
DIGEST_EVERY = 30.0
STATUS_EVERY = 2.0  # ask the MAC for link quality this often
HINT_EVERY = 1.0  # at most this often, a digest to peers after catching up from another
RETRY_EVERY = 10.0
FRAME_LIVE = 1500  # bytes per SDU of live chat traffic (short: goes first in the MAC)
FRAME_SYNC = 6000  # bytes per SDU of catch-up traffic (long: after live chat)
FILE_WINDOW = 8  # chunks asked for at once
FILE_RETRY = 5.0
AUTO_DOWNLOAD = 2 << 20  # images and voice notes up to this size load by themselves
PUSH_LIMIT = 64 << 10  # attachments up to this size are pushed with the message
EARLY_CHUNKS = 16  # keep this many pushed chunks whose message has not come yet
GROUP_TEXT_MAX = 512
CLOCK_SKEW_MAX = 300.0  # stamps further ahead of our clock do not move our hybrid clock


def direct_id(a, b):
    a, b = sorted((int(a), int(b)))
    return "d:%d:%d" % (a, b)


def chat_kind(cid):
    if cid == ALL:
        return "all"
    return {"d": "direct", "g": "group"}.get(cid.split(":")[0], "?")


def _ints(x):
    out = []
    for v in x if isinstance(x, (list, tuple)) else ():
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            pass
    return out


def _ref(x):
    if isinstance(x, (list, tuple)) and len(x) == 2 and all(isinstance(v, int) for v in x):
        return int(x[0]), int(x[1])
    return None


class ChatEngine:
    def __init__(self, store, transport, clock=time.time, blob_dir=None, log=None, seed=None):
        self.store = store
        self.tr = transport
        self.clock = clock
        self.log = log or (lambda s: None)
        self.rng = random.Random(seed)
        self.blob_dir = blob_dir or os.path.join(os.path.dirname(os.path.abspath(store.path))
                                                 if store.path != ":memory:" else ".", "blobs")
        os.makedirs(self.blob_dir, exist_ok=True)
        iid = store.get_meta("iid")
        if iid is None:
            iid = self.rng.randrange(1, 1 << 31)
            store.set_meta("iid", iid)
        self.iid = iid
        self.profile = store.get_meta("profile") or {
            "name": "Station", "about": "", "color": "", "avatar": ""}
        self.listeners = []
        self.station = None
        self.station_of = {}  # iid -> station id
        self.iid_at = {}  # station id -> iid
        self.present = {}  # iid -> last presence time
        self.typing_in = {}  # (chat, iid) -> (what, until)
        self.my_typing = {}  # chat -> (what, last sent, until)
        self.refs = {}  # transport ref -> (purpose, detail)
        self.retry = collections.defaultdict(set)  # iid -> {(chat, origin, n)}
        self.dlv_out = collections.defaultdict(set)  # iid -> {(chat, origin, n)}
        self.read_out = collections.defaultdict(dict)  # iid -> {chat: ts}
        self.pull_due = {}  # iid -> time to pull
        self.fetch = {}  # fid -> {"chat", "origin", "n", "asked": {ix: t}, "from": [iids], ...}
        self.early = collections.deque(maxlen=EARLY_CHUNKS)  # pushed chunks that came before their message
        self.serve = collections.defaultdict(set)  # (fid, station) -> chunk indices asked
        self.next_presence = 0.0
        self.next_status = 0.0
        self.next_digest = {}
        self.next_retry = 0.0
        self.next_receipts = 0.0
        self.viewing = None  # chat the user looks at
        self.links = {}  # station -> {"sinr": dB, "mcs": n, "mcs_out": n, "up": bool} from the MAC
        self.mac_report = {}  # half_duplex, phy state, queued bytes
        self.mac_links = []  # the MAC's last link table (counters for the Radio page)
        self.radio = None  # the MAC's last radio stats message (Radio page)
        self.radio_seq = 0  # counts radio messages
        self.connected = False
        self.stats = collections.Counter()
        # hybrid clock: our events are stamped after everything we have seen, so an
        # action always sorts after what it answers even when station clocks differ
        self.hlc = store.get_meta("hlc") or 0.0
        self.hint = {}  # chat -> stations not to hint (we caught up on it from them)
        self.next_hint = 0.0
        self.auto_download = AUTO_DOWNLOAD
        self.send_typing = True
        self.calls = None  # a calls.CallManager attaches itself here
        self.games = None  # a games.protocol.GameManager attaches itself here
        for fid, cid, origin, n in store.wanted_blobs():  # downloads resume
            self.download(cid, origin, n)
        with store.tx():
            store.ensure_chat(ALL, "all", "Everyone", [])
            store.upsert_contact(self.iid, station=None, name=self.profile["name"],
                                 about=self.profile.get("about", ""), color=self.profile.get("color", ""),
                                 avatar=self.profile.get("avatar", ""), last_seen=self.clock())

    # ================================================================== API for the UI
    def add_listener(self, fn):
        self.listeners.append(fn)

    def _notify(self, *args):
        for fn in list(self.listeners):
            try:
                fn(*args)
            except Exception as e:  # pragma: no cover - UI bug
                self.log("listener failed: %r" % e)

    def set_profile(self, **f):
        self.profile.update({k: v for k, v in f.items() if k in ("name", "about", "color", "avatar")})
        self.store.set_meta("profile", self.profile)
        self.store.upsert_contact(self.iid, name=self.profile["name"], about=self.profile.get("about", ""),
                                  color=self.profile.get("color", ""), avatar=self.profile.get("avatar", ""))
        self.next_presence = 0.0
        self._notify("contact", self.iid)

    def name_of(self, iid):
        if iid == self.iid:
            return self.profile.get("name") or "Me"
        c = self.store.contact(iid)
        return c["name"] if c else "Station ?"

    def is_present(self, iid):
        t = self.present.get(iid)
        return t is not None and self.clock() - t < PRESENCE_TIMEOUT

    def members(self, cid):
        """Install ids of a chat's members (me included)."""
        if cid == ALL:
            return sorted({c["iid"] for c in self.store.contacts()} | {self.iid})
        if cid.startswith("d:"):
            return [int(x) for x in cid.split(":")[1:]]
        ch = self.store.chat(cid)
        return ch["members"] if ch else []

    def open_direct(self, iid):
        cid = direct_id(self.iid, iid)
        if self.store.ensure_chat(cid, "direct", "", [self.iid, iid], created=self.clock()):
            self._notify("chat", cid)
        return cid

    def create_group(self, name, members, icon="", about=""):
        n = (self.store.get_meta("group_seq") or 0) + 1
        self.store.set_meta("group_seq", n)
        cid = "g:%d:%d" % (self.iid, n)
        mem = sorted(set(int(m) for m in members) | {self.iid})
        self._event(cid, "group", {"name": str(name), "mem": mem, "icon": str(icon), "about": str(about)})
        return cid

    def update_group(self, cid, name=None, icon=None, about=None, members=None):
        """Change a group's name, picture or description (any member), or with
        members= its member list (admins: adds and removes the difference)."""
        if members is not None:
            ch = self._group(cid)
            want = set(int(m) for m in members) | {self.iid}
            add, rm = sorted(want - set(ch["members"])), sorted(set(ch["members"]) - want)
            if add:
                self.add_members(cid, add)
            if rm:
                self.remove_members(cid, rm)
        b = {"op": "info"}
        for k, v in (("name", name), ("icon", icon), ("about", about)):
            if v is not None:
                b[k] = str(v)
        if len(b) > 1:
            return self._group_op(cid, b)
        return None

    def add_members(self, cid, iids):
        return self._group_op(cid, {"op": "add", "m": sorted(int(i) for i in iids)})

    def remove_members(self, cid, iids):
        return self._group_op(cid, {"op": "rm", "m": sorted(int(i) for i in iids)})

    def set_admin(self, cid, iid, on=True):
        return self._group_op(cid, {"op": "adm", "m": [int(iid)], "on": bool(on)})

    def leave_group(self, cid):
        return self._group_op(cid, {"op": "leave"})

    def is_admin(self, cid, iid=None):
        ch = self.store.chat(cid)
        return bool(ch) and (self.iid if iid is None else iid) in ch["admins"]

    def _group(self, cid):
        ch = self.store.chat(cid)
        if not ch or ch["kind"] != "group":
            raise ValueError("not a group")
        return ch

    def _group_op(self, cid, body):
        ch = self._group(cid)
        # the members before and after hear it (a removed member learns it was removed)
        return self._event(cid, "group", body, extra_dests=list(ch["members"]) + list(body.get("m", [])))

    def send_text(self, cid, text, reply=None, mentions=(), fwd=None):
        body = {"kind": "text", "x": str(text)}
        if reply:
            body["r"] = list(reply)
        if mentions:
            body["m"] = sorted(int(m) for m in mentions)
        if fwd:
            body["f"] = fwd
        return self._event(cid, "msg", body)

    def send_game_invite(self, cid, match, game, title, host_station):
        """A card in the chat with Join and Watch live (apps without games show the text)."""
        names = {"ludo": "Ludo", "arena": "Arena battle"}
        text = "%s: join or watch live" % (title or names.get(game, game))
        return self._event(cid, "msg", {"kind": "game", "x": text,
                                        "g": {"m": str(match), "gm": str(game), "h": self.iid,
                                              "hs": int(host_station), "nm": str(title)}})

    def send_sticker(self, cid, pack, sticker):
        return self._event(cid, "msg", {"kind": "sticker", "x": "", "s": [str(pack), str(sticker)]})

    def send_poll(self, cid, question, options, multi=False):
        return self._event(cid, "msg", {"kind": "poll", "x": str(question),
                                        "p": {"q": str(question), "o": [str(o) for o in options],
                                              "multi": bool(multi)}})

    def send_file(self, cid, data, kind="file", name="file", mime="application/octet-stream",
                  meta=None, reply=None):
        """kind: file, image or voice. meta: extra attachment fields such as
        {"w":, "h":, "th": thumbnail bytes, "du": seconds, "wv": waveform}."""
        data = bytes(data)
        fid = hashlib.sha256(data).hexdigest()[:32]
        self._put_blob_bytes(fid, data, mime, name)
        att = {"f": fid, "nm": str(name), "sz": len(data), "mi": str(mime)}
        att.update(meta or {})
        body = {"kind": kind, "x": "", "a": att}
        if reply:
            body["r"] = list(reply)
        key = self._event(cid, "msg", body)
        if len(data) <= PUSH_LIMIT:
            dests = self._dest_stations(cid)
            if dests:
                self._send_chunks(fid, range(self._nchunks(len(data))), dests)
        return key

    def edit(self, cid, ref, text):
        return self._event(cid, "edit", {"r": list(ref), "x": str(text)})

    def delete(self, cid, ref):
        return self._event(cid, "del", {"r": list(ref)})

    def react(self, cid, ref, emoji, on=True):
        return self._event(cid, "react", {"r": list(ref), "e": str(emoji), "on": bool(on)})

    def pin(self, cid, ref, on=True):
        return self._event(cid, "pin", {"r": list(ref), "on": bool(on)})

    def vote(self, cid, ref, options):
        return self._event(cid, "vote", {"r": list(ref), "v": sorted(int(o) for o in options)})

    def set_viewing(self, cid):
        self.viewing = cid
        if cid:
            self.mark_read(cid)

    def mark_read(self, cid):
        ch = self.store.chat(cid)
        if not ch:
            return
        last = self.store.q1("SELECT MAX(ts) FROM messages WHERE chat=? AND origin<>?", (cid, self.iid))
        ts = last[0] or 0.0
        changed = ch["unread"] != 0
        if ts > ch["read_ts"]:
            self.store.update_chat(cid, read_ts=ts, unread=0)
            for m in self.members(cid):
                if m != self.iid:
                    self.read_out[m][cid] = ts
            changed = True
        elif ch["unread"]:
            self.store.update_chat(cid, unread=0)
        if changed:
            self._notify("chat", cid)

    def set_typing(self, cid, what="typing"):
        """what: typing, recording or "" (stopped). Call on every key press."""
        if not self.send_typing and what:
            return
        now = self.clock()
        cur = self.my_typing.get(cid)
        if not what:
            if cur and cur[0]:
                self.my_typing[cid] = ("", 0.0, 0.0)
                self._send_live(cid, {"k": "typ", "c": cid, "i": self.iid, "w": ""})
            return
        last = cur[1] if cur and cur[0] == what else 0.0
        self.my_typing[cid] = (what, last, now + 4.0)
        if now - last >= TYPING_EVERY:
            self._send_live(cid, {"k": "typ", "c": cid, "i": self.iid, "w": what})
            self.my_typing[cid] = (what, now, now + 4.0)

    def typing(self, cid):
        """[(iid, what)] of members typing in a chat now."""
        now = self.clock()
        return sorted((i, w) for (c, i), (w, until) in self.typing_in.items()
                      if c == cid and until > now and w)

    def set_draft(self, cid, text):
        self.store.update_chat(cid, draft=str(text))

    def set_chat_setting(self, cid, **f):
        ch = self.store.chat(cid)
        if ch:
            s = ch["settings"]
            s.update(f)
            self.store.update_chat(cid, settings=s)
            self._notify("chat", cid)

    def schedule(self, cid, text, at):
        self.store.x("INSERT INTO scheduled (chat, at, body) VALUES (?,?,?)", (cid, float(at), str(text)))

    def message_status(self, m):
        """pending, sent, delivered or read (for my own messages), else None."""
        if m["origin"] != self.iid:
            return None
        others = [x for x in self.members(m["chat"]) if x != self.iid]
        if not others:
            return "sent" if m["sent"] else "pending"
        marks = self.store.read_marks(m["chat"])
        if all(marks.get(x, 0) >= m["ts"] for x in others):
            return "read"
        dl = self.store.delivered_to(m["chat"], m["origin"], m["n"])
        if all(x in dl or marks.get(x, 0) >= m["ts"] for x in others):
            return "delivered"
        return "sent" if m["sent"] else "pending"

    def receipt_detail(self, m):
        """{iid: "read" | "delivered" | "-"} for a message of mine."""
        marks = self.store.read_marks(m["chat"])
        dl = self.store.delivered_to(m["chat"], m["origin"], m["n"])
        out = {}
        for x in self.members(m["chat"]):
            if x == self.iid:
                continue
            out[x] = "read" if marks.get(x, 0) >= m["ts"] else ("delivered" if x in dl else "-")
        return out

    def link_of(self, iid):
        st = self.station_of.get(iid)
        return self.links.get(st) if st is not None else None

    # ------------------------------------------------------------------ files
    def file_state(self, fid):
        """(fraction 0..1, complete, path or None)."""
        b = self.store.blob(fid)
        if not b:
            return 0.0, False, None
        if b["complete"]:
            return 1.0, True, b["path"]
        return len(b["have"]) / max(1, b["chunks"]), False, None

    def download(self, cid, origin, n, pushed=False):
        """Get a message's file. pushed: it was sent along with the message, so ask only
        for the parts that have not come after FILE_RETRY."""
        m = self.store.message(cid, origin, n)
        if not m or not m["att"]:
            return
        a = m["att"]
        st = self.store.blob(a["f"])
        if st and st["complete"]:
            return
        if a["f"] not in self.fetch:
            nc = self._nchunks(int(a["sz"]))
            asked = dict.fromkeys(range(nc), self.clock()) if pushed else {}
            self.fetch[a["f"]] = {"chat": cid, "origin": origin, "size": int(a["sz"]), "asked": asked,
                                  "src": 0, "since": self.clock(), "mime": a.get("mi", ""),
                                  "name": a.get("nm", "")}
            if not st:
                self.store.put_blob(a["f"], int(a["sz"]), nc, set(), self._blob_path(a["f"], True), False,
                                    a.get("mi", ""), a.get("nm", ""))
            self.store.want_blob(a["f"], cid, origin, n)
            for r in [r for r in self.early if r["f"] == a["f"]]:
                self.early.remove(r)
                self._on_file_chunk(r, None)
        self._notify("file", a["f"])

    # ================================================================== main loop
    def tick(self):
        now = self.clock()
        for ev in self.tr.events():
            try:
                self._on_transport(ev)
            except Exception as e:  # never let one bad event stop the app
                self.stats["errors"] += 1
                self.log("event %r failed: %r" % (ev.get("op"), e))
        if not self.connected or self.station is None:
            return
        if now >= self.next_presence:
            self.next_presence = now + PRESENCE_EVERY * (0.9 + 0.2 * self.rng.random())
            self._send_presence()
        if now >= self.next_status:
            self.next_status = now + STATUS_EVERY
            try:
                self.tr.request_status()
            except AttributeError:
                pass
        for cid, (what, last, until) in list(self.my_typing.items()):
            if what and now > until:
                self.set_typing(cid, "")
            elif what and now - last >= TYPING_EVERY:
                self._send_live(cid, {"k": "typ", "c": cid, "i": self.iid, "w": what})
                self.my_typing[cid] = (what, now, until)
        for key, (w, until) in list(self.typing_in.items()):
            if until <= now:
                del self.typing_in[key]
                self._notify("typing", key[0])
        for iid in list(self.present):
            if not self.is_present(iid) and self.present[iid] is not None:
                self.present[iid] = None
                self._notify("contact", iid)
        if now >= self.next_receipts:
            self.next_receipts = now + 0.25
            self._flush_receipts()
        for iid, t in list(self.pull_due.items()):
            if now >= t:
                del self.pull_due[iid]
                self._pull(iid)
        if self.hint and now >= self.next_hint:
            self.next_hint = now + HINT_EVERY
            hint, self.hint = self.hint, {}
            for iid in list(self.station_of):
                st = self.station_of[iid]
                if not self.is_present(iid) or st == self.station:
                    continue
                if any(st not in skip and iid in self.members(c) for c, skip in hint.items()):
                    self.stats["hints"] += 1
                    self._send_digest(iid)
        for iid in list(self.station_of):
            if self.is_present(iid) and now >= self.next_digest.get(iid, 0.0):
                self.next_digest[iid] = now + DIGEST_EVERY * (0.8 + 0.4 * self.rng.random())
                self._send_digest(iid)
        if now >= self.next_retry:
            self.next_retry = now + RETRY_EVERY
            self._retry_events()
        self._run_scheduled(now)
        self._fetch_files(now)
        if self.calls is not None:
            self.calls.tick()
        if self.games is not None:
            self.games.tick()

    # ================================================================== events (log)
    def _stamp(self):
        now = max(self.clock(), self.hlc + 0.001)
        self.hlc = now
        return now

    def _observe(self, ts):
        if self.hlc < ts <= self.clock() + CLOCK_SKEW_MAX:
            self.hlc = ts

    def _event(self, cid, typ, body, extra_dests=()):
        if self.store.chat(cid) is None and not (typ == "group" and "op" not in body):
            raise ValueError("unknown chat %r" % cid)
        now = self._stamp()
        with self.store.tx():
            self.store.set_meta("hlc", now)
            n = self.store.next_n(cid, self.iid)
            ref = _ref(body.get("r")) if typ != "msg" else None
            self.store.add_event(cid, self.iid, n, now, typ, wire.packb(body), ref)
            self._apply(cid, self.iid, n, now, typ, body, live=True)
        rec = {"k": "ev", "c": cid, "o": self.iid, "n": n, "ts": now, "t": typ, "b": body}
        dests = set(self._dest_stations(cid)) | {self.station_of[i] for i in extra_dests
                                                  if i in self.station_of and i != self.iid}
        dests.discard(self.station)
        if dests and self.connected:
            self._send_records(sorted(dests), [rec], purpose=("ev", (cid, self.iid, n)))
        elif not self.connected:
            for i in self.members(cid):
                if i != self.iid:
                    self.retry[i].add((cid, self.iid, n))
        return (cid, self.iid, n)

    def _dest_stations(self, cid):
        """Stations of the chat's members that are here now (the rest pull later)."""
        out = []
        for i in self.members(cid):
            if i != self.iid and self.is_present(i) and i in self.station_of:
                st = self.station_of[i]
                if st is not None and st != self.station:
                    out.append(st)
        return sorted(set(out))

    def _receive_event(self, rec, src_station, live):
        cid, origin, n, ts, typ = rec["c"], int(rec["o"]), int(rec["n"]), float(rec["ts"]), rec["t"]
        body = rec.get("b") or {}
        if not isinstance(cid, str) or not isinstance(body, dict) or n < 1:
            return False
        known = self.store.chat(cid) is not None  # before _accept_chat, which may add it
        if not self._accept_chat(cid, origin, typ, body):
            self.stats["rejected"] += 1
            return False
        ref = _ref(body.get("r")) if typ != "msg" else None
        with self.store.tx():
            if not self.store.add_event(cid, origin, n, ts, typ, wire.packb(body), ref):
                self.stats["dup_events"] += 1
                return False
            self._observe(ts)
            if chat_kind(cid) == "group" and typ != "group" and self.store.chat(cid) is None:
                self._pull_soon(src_station, live)
                return True  # applied once a group event with us in it arrives
            self._apply(cid, origin, n, ts, typ, body, live=live)
            if chat_kind(cid) == "group" and not known:
                if self.store.chat(cid) is not None:
                    self._replay(cid)  # its earlier events came before we knew the group
                else:
                    self._pull_soon(src_station, live)
        self.stats["events_in"] += 1
        if not live:
            # caught up from one peer: the others may lack these too, so tell them
            # (a digest; whoever differs pulls)
            self.hint.setdefault(cid, set()).add(src_station)
        if typ == "msg" and origin != self.iid:
            self.dlv_out[origin].add((cid, origin, n))
        return True

    def _pull_soon(self, station, live):
        """An event of a group we cannot place yet (we were just added, or its first
        events are missing): its sender has the rest."""
        iid = self.iid_at.get(station)
        if live and iid is not None:
            self.pull_due.setdefault(iid, self.clock() + 0.2)

    def _accept_chat(self, cid, origin, typ, body):
        kind = chat_kind(cid)
        if kind == "all":
            return True
        if kind == "direct":
            try:
                a, b = (int(x) for x in cid.split(":")[1:])
            except ValueError:
                return False
            if self.iid not in (a, b) or origin not in (a, b):
                return False
            other = b if a == self.iid else a
            if self.store.ensure_chat(cid, "direct", "", [a, b], created=self.clock()):
                self._notify("chat", cid)
            return other != self.iid
        if kind == "group":
            # kept even for a group we are not in (yet): its events apply once the
            # group's own events show us in it
            try:
                int(cid.split(":")[1])
            except (IndexError, ValueError):
                return False
            return True
        return False

    def _apply(self, cid, origin, n, ts, typ, body, live):
        """Bring the messages and chats tables up to date with one event."""
        st = self.store
        if typ == "msg":
            if st.message(cid, origin, n):
                return
            if chat_kind(cid) == "group" and not self._visible(st.chat(cid), origin, ts):
                return  # kept as an event only
            kind = str(body.get("kind", "text"))
            reply = _ref(body.get("r"))
            m = {"chat": cid, "origin": origin, "n": n, "ts": ts, "rx_ts": self.clock(), "kind": kind,
                 "text": str(body.get("x", ""))[:65536], "reply_o": reply[0] if reply else None,
                 "reply_n": reply[1] if reply else None, "fwd": body.get("f"),
                 "mentions": body.get("m") or [], "att": self._clean_att(body.get("a")),
                 "poll": body.get("p") if kind == "poll" else None}
            if kind == "sticker" and isinstance(body.get("s"), list):
                m["att"] = {"sticker": [str(x) for x in body["s"][:2]]}
            if kind == "game" and isinstance(body.get("g"), dict):
                g = body["g"]
                m["att"] = {"game": {"m": str(g.get("m", ""))[:64], "gm": str(g.get("gm", ""))[:16],
                                     "h": int(g.get("h", 0)), "hs": int(g.get("hs", -1)),
                                     "nm": str(g.get("nm", ""))[:80]}}
            if kind == "call" and isinstance(body.get("cl"), dict):
                cl = body["cl"]
                m["att"] = {"call": str(cl.get("st", "")), "du": float(cl.get("du", 0) or 0)}
            if st.chat(cid) is None:
                st.ensure_chat(cid, chat_kind(cid), "", [], created=self.clock())
            st.insert_message(m)
            ch = st.chat(cid)
            upd = {}
            if ts > ch["last_ts"]:
                upd["last_ts"] = ts
            if origin != self.iid and ts > ch["read_ts"]:
                if self.viewing == cid:
                    upd["read_ts"] = ts
                    for mm in self.members(cid):
                        if mm != self.iid:
                            self.read_out[mm][cid] = ts
                else:
                    upd["unread"] = ch["unread"] + 1
            if upd:
                st.update_chat(cid, **upd)
            # events that arrived before the message
            for o2, n2, ts2, typ2, b2 in st.events_referring(cid, origin, n):
                try:
                    self._apply(cid, o2, n2, ts2, typ2, wire.unpackb(b2), live=False)
                except wire.WireError:
                    pass
            self._notify("message", cid, origin, n)
            self._notify("chat", cid)
            if origin != self.iid:
                self._notify("incoming", cid, origin, n)
                a = m["att"]
                if a and a.get("f"):
                    size = int(a.get("sz", 0))
                    pushed = live and size <= PUSH_LIMIT
                    if size <= self.auto_download if kind in ("image", "voice") else pushed:
                        self.download(cid, origin, n, pushed=pushed)
            return
        if typ == "group":
            if chat_kind(cid) == "group":
                self._fold_group(cid)
            return
        ref = _ref(body.get("r"))
        if ref is None:
            return
        m = st.message(cid, ref[0], ref[1])
        if m is None:
            return  # applied when the message arrives
        if typ == "edit":
            if origin == m["origin"] and ts > m["edited"] and not m["deleted"]:
                st.update_message(cid, ref[0], ref[1], text=str(body.get("x", ""))[:65536], edited=ts)
        elif typ == "del":
            if origin == m["origin"] and not m["deleted"]:
                # nothing of it stays, whatever reached us before the delete
                st.update_message(cid, ref[0], ref[1], deleted=1, text="", att=None, poll=None,
                                  reactions={}, votes={}, edited=0)
        elif typ == "react":
            e = str(body.get("e", ""))[:16]
            if not e or m["deleted"]:
                return
            r = m["reactions"]
            who = r.setdefault(e, {})
            cur = who.get(str(origin))
            if cur is None or ts > cur[1]:
                who[str(origin)] = [bool(body.get("on", True)), ts]
                st.update_message(cid, ref[0], ref[1], reactions=r)
        elif typ == "pin":
            if (ts, origin) > (m["pin_ts"], m["pin_o"]):
                st.update_message(cid, ref[0], ref[1], pinned=1 if body.get("on", True) else 0,
                                  pin_ts=ts, pin_o=origin)
        elif typ == "vote":
            if m["kind"] != "poll" or not m["poll"]:
                return
            v = m["votes"]
            cur = v.get(str(origin))
            if cur is None or ts > cur[1]:
                nopt = len(m["poll"].get("o", []))
                opts = sorted({int(x) for x in body.get("v", []) if 0 <= int(x) < nopt})
                if not m["poll"].get("multi") and len(opts) > 1:
                    opts = opts[:1]
                v[str(origin)] = [opts, ts]
                st.update_message(cid, ref[0], ref[1], votes=v)
        else:
            return
        self._notify("message", cid, ref[0], ref[1])

    def _fold_group(self, cid):
        """A group's state from all its group events in stamp order, so the same events
        give the same state at every station whatever order they came in. Rules: the
        creator's first event makes the group (creator is admin for good); any member
        changes name, picture and description; admins add and remove members and
        name admins; anyone leaves. A group left without admins gets its lowest member
        as admin. Each change that applied shows as a system line in the chat."""
        st = self.store
        creator = int(cid.split(":")[1])
        state, first_ts, last = None, None, None
        applied = {}
        gone = {}  # member -> when it left or was removed
        for origin, n, ts, raw in st.q("SELECT origin, n, ts, body FROM events WHERE chat=? AND "
                                       "type='group' ORDER BY ts, origin, n", (cid,)):
            try:
                b = wire.unpackb(raw)
            except wire.WireError:
                continue
            if not isinstance(b, dict):
                continue
            op = b.get("op")
            ok = False
            if state is None:
                if origin == creator and op is None:
                    state = {"name": "", "icon": "", "about": "", "mem": {creator} | set(_ints(b.get("mem"))),
                             "adm": {creator}}
                    for k in ("name", "icon", "about"):
                        state[k] = str(b.get(k, ""))[:GROUP_TEXT_MAX]
                    first_ts = ts
                    ok = True
            else:
                mem, adm = state["mem"], state["adm"]
                if op == "info" and origin in mem:
                    for k in ("name", "icon", "about"):
                        if k in b and state[k] != str(b[k])[:GROUP_TEXT_MAX]:
                            state[k] = str(b[k])[:GROUP_TEXT_MAX]
                            ok = True
                elif op == "add" and origin in adm:
                    for x in _ints(b.get("m")):
                        if x not in mem:
                            mem.add(x)
                            gone.pop(x, None)
                            ok = True
                elif op == "rm" and origin in adm:
                    for x in _ints(b.get("m")):
                        if x in mem and (x != creator or origin == creator):
                            mem.discard(x)
                            adm.discard(x)
                            gone[x] = ts
                            ok = True
                elif op == "adm" and origin in adm:
                    for x in _ints(b.get("m")):
                        if b.get("on", True):
                            if x in mem and x not in adm:
                                adm.add(x)
                                ok = True
                        elif x != creator and x in adm:
                            adm.discard(x)
                            ok = True
                elif op == "leave" and origin in mem:
                    mem.discard(origin)
                    adm.discard(origin)
                    gone[origin] = ts
                    ok = True
                if mem and not adm:
                    adm.add(min(mem))
            if ok:
                applied[(origin, n)] = (ts, b)
                last = (ts, origin)
        if state is None:
            return False
        ch = st.chat(cid)
        if ch is None:
            if self.iid not in state["mem"]:
                return False
            st.ensure_chat(cid, "group", state["name"], sorted(state["mem"]), created=first_ts)
            ch = st.chat(cid)
        upd = {"title": state["name"], "members": sorted(state["mem"]), "admins": sorted(state["adm"]),
               "icon": state["icon"], "about": state["about"], "gone": gone}
        upd = {k: v for k, v in upd.items() if ch[k] != v}
        regone = "gone" in upd
        if last and (last[0], last[1]) != (ch["group_ts"], ch["group_o"]):
            upd.update(group_ts=last[0], group_o=last[1])
            if last[0] > ch["last_ts"]:
                upd["last_ts"] = last[0]
        if upd:
            st.update_chat(cid, **upd)
        # system lines: exactly one per applied change
        have = {(o, n) for o, n in st.q("SELECT origin, n FROM messages WHERE chat=? AND kind='sys'", (cid,))}
        for key in have - set(applied):
            st.delete_message(cid, *key)
            self._notify("message", cid, *key)
        for key in set(applied) - have:
            ts, b = applied[key]
            sysb = {"op": b.get("op") or "create"}
            for k in ("m", "name", "icon", "about", "on"):
                if k in b:
                    sysb[k] = b[k]
            if sysb["op"] == "create":
                sysb["m"] = sorted(_ints(b.get("mem")))
            st.insert_message({"chat": cid, "origin": key[0], "n": key[1], "ts": ts, "rx_ts": self.clock(),
                               "kind": "sys", "text": "", "sys": sysb})
            self._notify("message", cid, *key)
        if "members" in upd:
            self.hint.setdefault(cid, set())  # new members need the history
        if regone:
            self._rematerialize(cid, gone)
        if upd or have != set(applied):
            self._notify("chat", cid)
        return True

    def _visible(self, ch, origin, ts):
        """Messages after a member left are not shown, and a station that left (or
        was removed) shows nobody's messages after that."""
        gone = ch["gone"] if ch else None
        if not gone or origin == self.iid:
            return True
        mine = gone.get(self.iid)
        if mine is not None and ts > mine:
            return False
        t = gone.get(origin)
        return t is None or ts <= t

    def _rematerialize(self, cid, gone):
        """Who left when changed: drop messages that are not to be shown any more and
        bring back those that are again."""
        st = self.store
        for (o, n, ts) in st.q("SELECT origin, n, ts FROM messages WHERE chat=? AND kind<>'sys'", (cid,)):
            if not self._visible({"gone": gone}, o, ts):
                st.delete_message(cid, o, n)
                self._notify("message", cid, o, n)
        self._replay(cid)

    def _replay(self, cid):
        """Apply every stored event of a chat (its group event came late)."""
        for origin, n, ts, typ, body in self.store.events_after(cid, {}):
            if typ == "group":
                continue
            try:
                self._apply(cid, origin, n, ts, typ, wire.unpackb(body), live=False)
            except wire.WireError:
                pass

    @staticmethod
    def _clean_att(a):
        if not isinstance(a, dict) or "f" not in a:
            return None
        out = {}
        for k, v in a.items():
            if k == "th" and isinstance(v, (bytes, bytearray)):
                out["th"] = bytes(v[:8192]).hex()
            elif isinstance(v, (str, int, float, bool)) or (isinstance(v, list) and len(v) <= 256):
                out[k] = v
        return out

    # ================================================================== transport side
    def _on_transport(self, ev):
        op = ev.get("op")
        if op in ("connected", "mac_restart"):
            if op == "mac_restart":
                self._requeue_outstanding()
            self.connected = True
            self.station = ev.get("station")
            self.store.upsert_contact(self.iid, station=self.station)
            self.next_presence = 0.0
            # everyone here may have something for us
            for iid in self.station_of:
                if self.is_present(iid):
                    self.pull_due[iid] = self.clock() + 0.5 + self.rng.random()
            self._notify("contact", self.iid)
        elif op == "lost":
            self.connected = False
            self._requeue_outstanding()
            self._notify("contact", self.iid)
        elif op == "rx":
            self._on_rx(ev)
        elif op == "acked":
            p = self.refs.get(ev.get("ref"))
            if p and p[0] == "ev":
                cid, o, n = p[1]
                m = self.store.message(cid, o, n)
                if m and not m["sent"]:
                    self.store.update_message(cid, o, n, sent=1)
                    self._notify("message", cid, o, n)
        elif op == "failed":
            p = self.refs.get(ev.get("ref"))
            if p:
                self._requeue(p, ev.get("dest", -1))
        elif op in ("done", "sent"):
            self.refs.pop(ev.get("ref"), None)
        elif op == "status":
            links = {}
            for l in ev.get("links") or []:
                try:
                    sinr = l.get("sinr_db", l.get("sinr"))
                    links[int(l.get("station"))] = {
                        "sinr": None if sinr is None else float(sinr), "mcs": l.get("mcs_in"),
                        "mcs_out": l.get("mcs_out"), "up": bool(l.get("up", True))}
                except (TypeError, ValueError):
                    pass
            self.mac_links = list(ev.get("links") or [])
            self.mac_report = {"half_duplex": bool(ev.get("half_duplex")),
                               "mode": ev.get("half_duplex_mode") or "auto",
                               "asking": bool(ev.get("asking_half_duplex")),
                               "phy": ev.get("phy") or {}, "queued": ev.get("queued_bytes", 0)}
            if links != self.links:
                self.links = links
                self._notify("link")
        elif op == "radio":
            self.radio = ev
            self.radio_seq += 1
        elif op == "peer_up":
            iid = self.iid_at.get(ev.get("station"))
            if iid is not None:
                self.pull_due.setdefault(iid, self.clock() + 1.0)

    def _requeue(self, p, dest=None):
        """A send failed for one destination station (or all when dest is None or < 0):
        keep what it carried for later."""
        for st in ([dest] if dest is not None and dest >= 0 else p[2]):
            iid = self.iid_at.get(st)
            if iid is None:
                continue
            if p[0] == "ev":
                self.retry[iid].add(p[1])
            elif p[0] == "dlv":
                self.dlv_out[iid].update(p[1])
            elif p[0] == "rd":
                for c, t in p[1].items():
                    self.read_out[iid][c] = max(t, self.read_out[iid].get(c, 0.0))

    def _requeue_outstanding(self):
        """The MAC lost its queue (stopped or restarted): whatever it had not
        confirmed is sent again later."""
        for p in self.refs.values():
            self._requeue(p)
        self.refs.clear()

    def _on_rx(self, ev):
        port, src, data = ev.get("port"), ev.get("src"), ev.get("data") or b""
        self.stats["bytes_in"] += len(data)
        if port == PORT_VOICE:  # raw call audio, not records
            if self.calls is not None:
                try:
                    self.calls.on_media(src, data)
                except Exception as e:
                    self.stats["bad_voice"] += 1
                    self.log("bad voice packet from %s: %r" % (src, e))
            return
        try:
            recs = wire.decode(data)
        except wire.WireError:
            self.stats["bad_frames"] += 1
            return
        if port == PORT_GAME:  # matches, lobbies and game state (see games/protocol.py)
            if self.games is not None:
                for r in recs:
                    try:
                        self.games.on_record(r, src)
                    except (KeyError, TypeError, ValueError, IndexError) as e:
                        self.stats["bad_game_records"] += 1
                        self.log("bad game record from %s: %r" % (src, e))
            return
        for r in recs:
            k = r.get("k")
            try:
                if port == PORT_LIVE:
                    if k == "pres":
                        self._on_presence(r, src)
                    elif k == "typ":
                        self._on_typing(r, src)
                elif port == PORT_CHAT:
                    # anything it sends shows the station is here, even when its
                    # presence beacons get lost
                    who = r.get("o") if k == "ev" else r.get("i") if k in ("dlv", "rd", "sreq", "dig", "call") else None
                    if who is not None and self._seen(int(who), src):
                        self._notify("contact", int(who))
                    if k == "ev":
                        self._receive_event(r, src, live=True)
                    elif k == "dlv":
                        self._on_dlv(r, src)
                    elif k == "rd":
                        self._on_read(r, src)
                    elif k == "sreq":
                        self._on_sync_request(r, src)
                    elif k == "sev":
                        self._receive_event(r, src, live=False)
                    elif k == "dig":
                        self._on_digest(r, src)
                    elif k == "call":
                        if self.calls is not None:
                            self.calls.on_signal(r, src)
                        elif r.get("op") == "inv":  # this app cannot take calls
                            self._send_records([src], [{"k": "call", "op": "rej", "id": r.get("id"),
                                                        "i": self.iid, "why": "unsupported"}])
                elif port == PORT_FILE:
                    if k == "fget":
                        self._on_file_get(r, src)
                    elif k == "fch":
                        self._on_file_chunk(r, src)
            except (KeyError, TypeError, ValueError) as e:
                self.stats["bad_records"] += 1
                self.log("bad %s record from %s: %r" % (k, src, e))

    def _send_records(self, dests, recs, port=PORT_CHAT, purpose=None, frame=FRAME_LIVE,
                      reliable=True, lifetime=None):
        if not dests or not self.connected:
            return []
        refs = []
        for f in wire.pack_records(recs, frame):
            dest = dests if isinstance(dests, str) else (list(dests) if len(dests) > 1 else dests[0])
            ref = self.tr.send(dest, f, port=port, reliable=reliable, lifetime=lifetime)
            if purpose is not None:
                self.refs[ref] = (purpose[0], purpose[1], dests if not isinstance(dests, str) else [])
            refs.append(ref)
            self.stats["frames_out"] += 1
            self.stats["bytes_out"] += len(f)
        if len(self.refs) > 20000:  # the MAC answers every ref; this only guards a lost answer
            for k in list(self.refs)[:10000]:
                del self.refs[k]
        return refs

    def _send_live(self, cid, rec):
        dests = self._dest_stations(cid)
        if dests:
            self._send_records(dests, [rec], port=PORT_LIVE, reliable=False, lifetime=1.0)

    # ------------------------------------------------------------------ presence and typing
    def _send_presence(self):
        rec = {"k": "pres", "i": self.iid, "nm": self.profile.get("name", ""),
               "ab": self.profile.get("about", ""), "co": self.profile.get("color", ""),
               "av": self.profile.get("avatar", "")}
        self._send_records("all", [rec], port=PORT_LIVE, reliable=False, lifetime=1.0)

    def _on_presence(self, r, src):
        iid = int(r["i"])
        if iid == self.iid or not isinstance(src, int):
            return
        now = self.clock()
        appeared = self._seen(iid, src)
        changed = self.store.upsert_contact(iid, station=src, name=str(r.get("nm", ""))[:64] or
                                            "Station %d" % src, about=str(r.get("ab", ""))[:200],
                                            color=str(r.get("co", ""))[:16], avatar=str(r.get("av", ""))[:64],
                                            last_seen=now)
        if appeared:
            self._notify("chat", ALL)
        if changed or appeared:
            self._notify("contact", iid)
        av = str(r.get("av", ""))
        if av and av not in self.fetch and not (self.store.blob(av) or {}).get("complete"):
            self.fetch[av] = {"chat": None, "origin": iid, "size": 0, "asked": {}, "src": 0,
                              "since": now, "mime": "image/png", "name": "avatar", "probe": True}

    def _seen(self, iid, src):
        """A frame from app iid at station src: it is here. True when it (re)appeared."""
        if iid == self.iid or not isinstance(src, int) or src == self.station:
            return False
        now = self.clock()
        was = self.is_present(iid)
        old_station = self.station_of.get(iid)
        prev = self.iid_at.get(src)
        if prev is not None and prev != iid:
            self.station_of.pop(prev, None)  # another app now runs at that station
        self.station_of[iid] = src
        self.iid_at[src] = iid
        self.present[iid] = now
        if not was or old_station != src:
            # (re)appeared: it may miss what we have, and have what we miss
            self.pull_due[iid] = now + 0.3 + 0.7 * self.rng.random()
            self.next_digest[iid] = now + DIGEST_EVERY
            return True
        return False

    def _on_typing(self, r, src):
        iid, cid, what = int(r["i"]), str(r["c"]), str(r.get("w", ""))
        if iid == self.iid or self.iid not in self.members(cid):
            return
        key = (cid, iid)
        before = self.typing_in.get(key, ("", 0))[0]
        if what:
            self.typing_in[key] = (what, self.clock() + TYPING_SHOW)
        else:
            self.typing_in.pop(key, None)
        if before != what:
            self._notify("typing", cid)

    # ------------------------------------------------------------------ receipts
    def _flush_receipts(self):
        for iid in list(self.dlv_out):
            keys = self.dlv_out[iid]
            if not keys or not self.is_present(iid) or iid not in self.station_of:
                continue
            by_chat = collections.defaultdict(list)
            for cid, o, n in keys:
                by_chat[cid].append([o, n])
            recs = [{"k": "dlv", "c": c, "i": self.iid, "ids": ids} for c, ids in by_chat.items()]
            self._send_records([self.station_of[iid]], recs, purpose=("dlv", set(keys)))
            self.dlv_out[iid] = set()
        for iid in list(self.read_out):
            marks = self.read_out[iid]
            if not marks or not self.is_present(iid) or iid not in self.station_of:
                continue
            recs = [{"k": "rd", "c": c, "i": self.iid, "ts": t} for c, t in marks.items()]
            self._send_records([self.station_of[iid]], recs, purpose=("rd", dict(marks)))
            self.read_out[iid] = {}

    def _on_dlv(self, r, src):
        iid, cid = int(r["i"]), str(r["c"])
        changed = False
        with self.store.tx():
            for o, n in r.get("ids", []):
                if int(o) == self.iid and self.store.set_delivered(cid, int(o), int(n), iid, self.clock()):
                    changed = True
                    self._notify("message", cid, int(o), int(n))
        if changed:
            self._notify("receipts", cid)

    def _on_read(self, r, src):
        iid, cid, ts = int(r["i"]), str(r["c"]), float(r["ts"])
        if self.store.set_read_mark(cid, iid, ts):
            for (o, n) in self.store.q("SELECT origin, n FROM messages WHERE chat=? AND origin=? AND ts<=? "
                                       "ORDER BY ts DESC LIMIT 50", (cid, self.iid, ts)):
                self._notify("message", cid, o, n)
            self._notify("receipts", cid)

    # ------------------------------------------------------------------ catching up
    def _shared_chats(self, iid):
        out = []
        for ch in self.store.chats():
            mem = self.members(ch["id"])
            if ch["id"] == ALL or (iid in mem and self.iid in mem):
                out.append(ch["id"])
        return out

    def _pull(self, iid):
        if not self.is_present(iid) or iid not in self.station_of or not self.connected:
            return
        chats = self._shared_chats(iid)
        vv = {c: self.store.hwm(c) for c in chats}
        # my messages it has not confirmed yet: it confirms the ones it has
        und = {}
        for c in chats:
            rows = self.store.q(
                "SELECT n FROM messages m WHERE chat=? AND origin=? AND NOT EXISTS (SELECT 1 FROM "
                "delivered d WHERE d.chat=m.chat AND d.origin=m.origin AND d.n=m.n AND d.member=?) "
                "ORDER BY ts DESC LIMIT 200", (c, self.iid, iid))
            if rows:
                und[c] = [n for (n,) in rows]
        self.stats["pulls"] += 1
        self._send_records([self.station_of[iid]], [{"k": "sreq", "i": self.iid, "vv": vv, "und": und}])

    def _on_sync_request(self, r, src):
        iid = int(r["i"])
        vv = r.get("vv") or {}
        if self.station_of.get(iid) != src:
            return
        recs = []
        shared = self._shared_chats(iid)
        # a group it thinks it is in but is not (any more): only the group's own
        # events, so it learns it was removed
        gone = [c for c in vv if isinstance(c, str) and c not in shared and chat_kind(c) == "group"
                and self.store.chat(c) is not None]
        for cid in shared + gone:
            have = {int(k): int(v) for k, v in (vv.get(cid) or {}).items()}
            for origin, n, ts, typ, body in self.store.events_after(cid, have):
                if cid in gone and typ != "group":
                    continue
                try:
                    b = wire.unpackb(body)
                except wire.WireError:
                    continue
                recs.append({"k": "sev", "c": cid, "o": origin, "n": n, "ts": ts, "t": typ, "b": b})
            mark = self.store.chat(cid)["read_ts"]
            if mark and cid in shared:
                recs.append({"k": "rd", "c": cid, "i": self.iid, "ts": mark})
        # delivery receipts it may have missed for its own messages
        for cid, ids in (r.get("und") or {}).items():
            have = [[iid, int(n)] for n in ids if self.store.message(str(cid), iid, int(n))]
            if have:
                recs.append({"k": "dlv", "c": str(cid), "i": self.iid, "ids": have})
        self.stats["sync_served"] += 1
        if recs:
            self.stats["sync_records"] += len(recs)
            self._send_records([src], recs, frame=FRAME_SYNC)
        # it has events we do not (its marks are ahead of ours, or a group we do not
        # know): pull back, so one pull mends both sides
        for cid, theirs in vv.items():
            if not isinstance(cid, str) or not isinstance(theirs, dict):
                continue
            if cid in shared:
                hw = self.store.hwm(cid)
                ahead = any(int(n) > hw.get(int(o), 0) for o, n in theirs.items())
            else:
                ahead = chat_kind(cid) == "group" and self.store.chat(cid) is None
            if ahead:
                self.stats["pull_back"] += 1
                self.pull_due.setdefault(iid, self.clock() + 0.1)
                break

    def _send_digest(self, iid):
        h = {}
        for cid in self._shared_chats(iid):
            hw = self.store.hwm(cid)
            h[cid] = hashlib.sha1(repr(sorted(hw.items())).encode()).hexdigest()[:8]
        self._send_records([self.station_of[iid]], [{"k": "dig", "i": self.iid, "h": h}])

    def _on_digest(self, r, src):
        iid = int(r["i"])
        theirs = r.get("h") or {}
        mine = {}
        for cid in self._shared_chats(iid):
            hw = self.store.hwm(cid)
            mine[cid] = hashlib.sha1(repr(sorted(hw.items())).encode()).hexdigest()[:8]
        if any(theirs.get(c) != h for c, h in mine.items()) or any(c not in mine for c in theirs):
            self.stats["digest_mismatch"] += 1
            self.pull_due.setdefault(iid, self.clock() + 0.2)

    def _retry_events(self):
        for iid in list(self.retry):
            keys = self.retry[iid]
            if not keys or not self.is_present(iid) or iid not in self.station_of:
                continue
            recs = []
            for cid, o, n in sorted(keys):
                e = self.store.event(cid, o, n)
                if e:
                    try:
                        recs.append({"k": "ev", "c": cid, "o": o, "n": n, "ts": e[0], "t": e[1],
                                     "b": wire.unpackb(e[2])})
                    except wire.WireError:
                        pass
            self.retry[iid] = set()
            if recs:
                self.stats["retried"] += len(recs)
                st = self.station_of[iid]
                for rec in recs:
                    self._send_records([st], [rec], purpose=("ev", (rec["c"], rec["o"], rec["n"])))

    def _run_scheduled(self, now):
        for sid, cid, body in self.store.q("SELECT id, chat, body FROM scheduled WHERE at<=?", (now,)):
            self.store.x("DELETE FROM scheduled WHERE id=?", (sid,))
            self.send_text(cid, body)

    # ================================================================== files
    @staticmethod
    def _nchunks(size):
        return max(1, (size + CHUNK - 1) // CHUNK)

    def _blob_path(self, fid, partial=False):
        return os.path.join(self.blob_dir, fid + (".part" if partial else ""))

    def store_file(self, data, mime="application/octet-stream", name="file"):
        """Keep bytes as a blob (e.g. my avatar) and return its id."""
        data = bytes(data)
        fid = hashlib.sha256(data).hexdigest()[:32]
        self._put_blob_bytes(fid, data, mime, name)
        return fid

    def _put_blob_bytes(self, fid, data, mime, name):
        path = self._blob_path(fid)
        if not os.path.exists(path):
            with open(path, "wb") as f:
                f.write(data)
        nc = self._nchunks(len(data))
        self.store.put_blob(fid, len(data), nc, set(range(nc)), path, True, mime, name)

    def blob_bytes(self, fid):
        b = self.store.blob(fid)
        if not b or not b["complete"]:
            return None
        with open(b["path"], "rb") as f:
            return f.read()

    def _send_chunks(self, fid, indices, dests):
        b = self.store.blob(fid)
        if not b or not b["complete"]:
            return
        with open(b["path"], "rb") as f:
            for ix in indices:
                f.seek(ix * CHUNK)
                data = f.read(CHUNK)
                rec = {"k": "fch", "f": fid, "ix": int(ix), "nc": b["chunks"], "sz": b["size"], "d": data}
                self._send_records(dests, [rec], port=PORT_FILE, frame=CHUNK + 512)
                self.stats["chunks_out"] += 1

    def _fetch_files(self, now):
        for fid, st in list(self.fetch.items()):
            b = self.store.blob(fid)
            if b and b["complete"]:
                del self.fetch[fid]
                continue
            # who to ask: the sender first, then any member that is here
            cands = []
            if st["origin"] in self.station_of and self.is_present(st["origin"]):
                cands.append(st["origin"])
            if st["chat"]:
                cands += [i for i in self.members(st["chat"]) if i not in cands and i != self.iid
                          and self.is_present(i) and i in self.station_of]
            if not cands:
                continue
            src_iid = cands[st["src"] % len(cands)]
            have = b["have"] if b else set()
            nc = b["chunks"] if b and b["chunks"] else 1
            asked = st["asked"]
            missing = [i for i in range(nc) if i not in have]
            waiting = [i for i in missing if i in asked and now - asked[i] < FILE_RETRY]
            if len(waiting) >= FILE_WINDOW:
                continue
            stale = [i for i in missing if i in asked and now - asked[i] >= FILE_RETRY]
            if stale:
                st["src"] += 1  # that one did not answer: ask the next one
                src_iid = cands[st["src"] % len(cands)]
            want = [i for i in missing if i not in asked or now - asked[i] >= FILE_RETRY]
            want = want[:FILE_WINDOW - len(waiting)]
            if st.get("probe") and not b:
                want = [0]
            if not want:
                continue
            for i in want:
                asked[i] = now
            self._send_records([self.station_of[src_iid]], [{"k": "fget", "f": fid, "ix": want}],
                               port=PORT_FILE)

    def _on_file_get(self, r, src):
        fid = str(r["f"])
        b = self.store.blob(fid)
        if not b or not b["complete"]:
            return
        ix = [int(i) for i in r.get("ix", []) if 0 <= int(i) < b["chunks"]][:FILE_WINDOW * 2]
        self.stats["file_requests"] += 1
        self._send_chunks(fid, ix, [src])

    def _on_file_chunk(self, r, src):
        fid, ix, nc, size, data = str(r["f"]), int(r["ix"]), int(r["nc"]), int(r["sz"]), bytes(r["d"])
        if not (0 <= ix < nc) or nc != self._nchunks(size) or size > (256 << 20):
            return
        b = self.store.blob(fid)
        if b and b["complete"]:
            return
        st = self.fetch.get(fid)
        if b is None:
            if st is None:
                self.early.append(r)  # pushed, and its message is still on its way
                return
            path = self._blob_path(fid, True)
            b = {"fid": fid, "size": size, "chunks": nc, "have": set(), "path": path,
                 "mime": st.get("mime", ""), "name": st.get("name", "")}
        if b["size"] != size or b["chunks"] != nc or ix in b["have"]:
            if b.get("size") in (0, None):
                b["size"], b["chunks"] = size, nc
            else:
                return
        expect = CHUNK if ix < nc - 1 else size - CHUNK * (nc - 1)
        if len(data) != expect:
            return
        mode = "r+b" if os.path.exists(b["path"]) else "wb"
        with open(b["path"], mode) as f:
            f.seek(ix * CHUNK)
            f.write(data)
        b["have"].add(ix)
        if st is not None:
            st["asked"].pop(ix, None)
        complete = len(b["have"]) == nc
        if complete:
            with open(b["path"], "rb") as f:
                whole = f.read()
            if hashlib.sha256(whole).hexdigest()[:32] != fid:
                # corrupted: start over
                self.log("file %s failed its check, fetching it again" % fid)
                b["have"] = set()
                self.store.put_blob(fid, size, nc, set(), b["path"], False, b["mime"], b["name"])
                return
            final = self._blob_path(fid)
            os.replace(b["path"], final)
            b["path"] = final
            self.fetch.pop(fid, None)
        self.store.put_blob(fid, size, nc, b["have"], b["path"], complete, b.get("mime", ""), b.get("name", ""))
        self.stats["chunks_in"] += 1
        self._notify("file", fid)
