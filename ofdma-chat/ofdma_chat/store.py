#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""History store of one station (SQLite).

events      the replicated log: every message, edit, delete, reaction, pin, vote and
            group change, keyed by (chat, origin, n). n counts 1, 2, 3... per origin
            (the install id of the app that made it) within each chat, so a station
            can tell exactly what it misses (see hwm).
messages    the chat messages as the UI shows them, kept up to date from the log
chats       chat list and local settings (draft, mute, pinned, archived, wallpaper...)
contacts    the other apps (install id, station, name, about, colour, avatar)
marks       read and delivered marks: (chat, member) -> latest read time, and the
            messages each member has (for the ticks)
blobs       files and images (content addressed), complete or in progress
"""

import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS contacts (
    iid INTEGER PRIMARY KEY, station INTEGER, name TEXT, about TEXT, color TEXT,
    avatar TEXT, last_seen REAL, first_seen REAL);
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY, kind TEXT, title TEXT, members TEXT, admins TEXT, icon TEXT,
    created REAL, last_ts REAL DEFAULT 0, settings TEXT DEFAULT '{}', draft TEXT DEFAULT '',
    group_ts REAL DEFAULT 0, group_o INTEGER DEFAULT 0, unread INTEGER DEFAULT 0,
    read_ts REAL DEFAULT 0, about TEXT DEFAULT '', gone TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS events (
    chat TEXT, origin INTEGER, n INTEGER, ts REAL, type TEXT, ref_o INTEGER, ref_n INTEGER,
    body BLOB, PRIMARY KEY (chat, origin, n));
CREATE INDEX IF NOT EXISTS events_ref ON events (chat, ref_o, ref_n);
CREATE TABLE IF NOT EXISTS hwm (chat TEXT, origin INTEGER, n INTEGER, PRIMARY KEY (chat, origin));
CREATE TABLE IF NOT EXISTS messages (
    chat TEXT, origin INTEGER, n INTEGER, ts REAL, rx_ts REAL, kind TEXT, text TEXT,
    reply_o INTEGER, reply_n INTEGER, fwd TEXT, mentions TEXT, att TEXT, poll TEXT,
    edited REAL DEFAULT 0, deleted INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0, pin_ts REAL DEFAULT 0,
    pin_o INTEGER DEFAULT 0,     reactions TEXT DEFAULT '{}', votes TEXT DEFAULT '{}', sent INTEGER DEFAULT 0, sys TEXT,
    PRIMARY KEY (chat, origin, n));
CREATE INDEX IF NOT EXISTS messages_ts ON messages (chat, ts);
CREATE TABLE IF NOT EXISTS marks (chat TEXT, member INTEGER, read_ts REAL DEFAULT 0,
    PRIMARY KEY (chat, member));
CREATE TABLE IF NOT EXISTS delivered (chat TEXT, origin INTEGER, n INTEGER, member INTEGER,
    ts REAL, PRIMARY KEY (chat, origin, n, member));
CREATE TABLE IF NOT EXISTS blobs (fid TEXT PRIMARY KEY, size INTEGER, chunks INTEGER,
    have TEXT, path TEXT, complete INTEGER DEFAULT 0, mime TEXT, name TEXT,
    chat TEXT, origin INTEGER, n INTEGER);
CREATE TABLE IF NOT EXISTS scheduled (id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT,
    at REAL, body TEXT);
"""


class Store:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL" if path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5("
                            "text, chat UNINDEXED, origin UNINDEXED, n UNINDEXED)")
            self.fts = True
        except sqlite3.OperationalError:  # pragma: no cover - SQLite without FTS5
            self.fts = False
        self._in_tx = 0

    # ------------------------------------------------------------------ helpers
    def tx(self):
        return _Tx(self)

    def q(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()

    def q1(self, sql, args=()):
        return self.db.execute(sql, args).fetchone()

    def x(self, sql, args=()):
        return self.db.execute(sql, args)

    def close(self):
        self.db.close()

    # ------------------------------------------------------------------ meta
    def get_meta(self, key, default=None):
        r = self.q1("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(r[0]) if r else default

    def set_meta(self, key, value):
        self.x("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    # ------------------------------------------------------------------ contacts
    def contact(self, iid):
        r = self.q1("SELECT iid, station, name, about, color, avatar, last_seen, first_seen "
                    "FROM contacts WHERE iid=?", (iid,))
        if not r:
            return None
        return dict(zip(("iid", "station", "name", "about", "color", "avatar", "last_seen",
                         "first_seen"), r))

    def contacts(self):
        return [dict(zip(("iid", "station", "name", "about", "color", "avatar", "last_seen",
                          "first_seen"), r))
                for r in self.q("SELECT iid, station, name, about, color, avatar, last_seen, "
                                "first_seen FROM contacts ORDER BY station, name")]

    def upsert_contact(self, iid, **f):
        cur = self.contact(iid)
        if cur is None:
            cur = {"iid": iid, "station": None, "name": "Station ?", "about": "", "color": "",
                   "avatar": "", "last_seen": 0.0, "first_seen": f.get("last_seen", time.time())}
        changed = any(cur.get(k) != v for k, v in f.items() if k != "last_seen")
        cur.update(f)
        self.x("INSERT OR REPLACE INTO contacts (iid, station, name, about, color, avatar, "
               "last_seen, first_seen) VALUES (?,?,?,?,?,?,?,?)",
               (iid, cur["station"], cur["name"], cur["about"], cur["color"], cur["avatar"],
                cur["last_seen"], cur["first_seen"]))
        return changed

    # ------------------------------------------------------------------ chats
    _CHAT = ("id", "kind", "title", "members", "admins", "icon", "created", "last_ts",
             "settings", "draft", "group_ts", "group_o", "unread", "read_ts", "about", "gone")

    def chat(self, cid):
        r = self.q1("SELECT %s FROM chats WHERE id=?" % ", ".join(self._CHAT), (cid,))
        return self._chat_row(r) if r else None

    def chats(self):
        return [self._chat_row(r) for r in
                self.q("SELECT %s FROM chats ORDER BY last_ts DESC" % ", ".join(self._CHAT))]

    def _chat_row(self, r):
        d = dict(zip(self._CHAT, r))
        d["members"] = json.loads(d["members"] or "[]")
        d["admins"] = json.loads(d["admins"] or "[]")
        d["settings"] = json.loads(d["settings"] or "{}")
        d["gone"] = {int(k): v for k, v in json.loads(d["gone"] or "{}").items()}
        return d

    def ensure_chat(self, cid, kind, title="", members=(), created=None):
        if self.chat(cid) is None:
            self.x("INSERT INTO chats (id, kind, title, members, admins, icon, created) "
                   "VALUES (?,?,?,?,?,?,?)",
                   (cid, kind, title, json.dumps(sorted(members)), "[]", "",
                    created if created is not None else time.time()))
            return True
        return False

    def update_chat(self, cid, **f):
        sets, args = [], []
        for k, v in f.items():
            if k in ("members", "admins"):
                v = json.dumps(sorted(v))
            elif k == "settings":
                v = json.dumps(v)
            elif k == "gone":
                v = json.dumps({str(i): t for i, t in v.items()})
            sets.append("%s=?" % k)
            args.append(v)
        if sets:
            self.x("UPDATE chats SET %s WHERE id=?" % ", ".join(sets), args + [cid])

    # ------------------------------------------------------------------ events
    def has_event(self, chat, origin, n):
        return self.q1("SELECT 1 FROM events WHERE chat=? AND origin=? AND n=?",
                       (chat, origin, n)) is not None

    def add_event(self, chat, origin, n, ts, typ, body, ref=None):
        """Store an event; False when it was there already."""
        try:
            self.x("INSERT INTO events (chat, origin, n, ts, type, ref_o, ref_n, body) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (chat, origin, n, ts, typ, ref[0] if ref else None,
                    ref[1] if ref else None, body))
        except sqlite3.IntegrityError:
            return False
        # advance the contiguous high-water mark
        r = self.q1("SELECT n FROM hwm WHERE chat=? AND origin=?", (chat, origin))
        h = r[0] if r else 0
        if n == h + 1:
            while self.q1("SELECT 1 FROM events WHERE chat=? AND origin=? AND n=?",
                          (chat, origin, h + 1)):
                h += 1
            self.x("INSERT OR REPLACE INTO hwm (chat, origin, n) VALUES (?,?,?)", (chat, origin, h))
        elif r is None:
            self.x("INSERT OR IGNORE INTO hwm (chat, origin, n) VALUES (?,?,0)", (chat, origin))
        return True

    def next_n(self, chat, origin):
        r = self.q1("SELECT MAX(n) FROM events WHERE chat=? AND origin=?", (chat, origin))
        return (r[0] or 0) + 1

    def hwm(self, chat):
        return {o: n for o, n in self.q("SELECT origin, n FROM hwm WHERE chat=?", (chat,))}

    def event(self, chat, origin, n):
        r = self.q1("SELECT ts, type, body FROM events WHERE chat=? AND origin=? AND n=?",
                    (chat, origin, n))
        return r

    def events_after(self, chat, vv, limit=100000):
        """Events of chat the holder of version vector vv ({origin: n}) misses."""
        out = []
        for origin, n, ts, typ, body in self.q(
                "SELECT origin, n, ts, type, body FROM events WHERE chat=? ORDER BY ts", (chat,)):
            if n > vv.get(origin, 0):
                out.append((origin, n, ts, typ, body))
                if len(out) >= limit:
                    break
        return out

    def events_referring(self, chat, origin, n):
        return self.q("SELECT origin, n, ts, type, body FROM events WHERE chat=? AND ref_o=? "
                      "AND ref_n=? ORDER BY ts", (chat, origin, n))

    # ------------------------------------------------------------------ messages
    _MSG = ("chat", "origin", "n", "ts", "rx_ts", "kind", "text", "reply_o", "reply_n", "fwd",
            "mentions", "att", "poll", "edited", "deleted", "pinned", "pin_ts", "pin_o", "reactions",
            "votes", "sent", "sys")

    def _msg_row(self, r):
        d = dict(zip(self._MSG, r))
        for k in ("fwd", "att", "poll", "sys"):
            d[k] = json.loads(d[k]) if d[k] else None
        d["mentions"] = json.loads(d["mentions"] or "[]")
        d["reactions"] = json.loads(d["reactions"] or "{}")
        d["votes"] = json.loads(d["votes"] or "{}")
        return d

    def message(self, chat, origin, n):
        r = self.q1("SELECT %s FROM messages WHERE chat=? AND origin=? AND n=?" % ", ".join(self._MSG),
                    (chat, origin, n))
        return self._msg_row(r) if r else None

    def messages(self, chat, before_ts=None, limit=200):
        if before_ts is None:
            rows = self.q("SELECT %s FROM messages WHERE chat=? ORDER BY ts DESC, origin, n LIMIT ?"
                          % ", ".join(self._MSG), (chat, limit))
        else:
            rows = self.q("SELECT %s FROM messages WHERE chat=? AND ts<? ORDER BY ts DESC, origin, n "
                          "LIMIT ?" % ", ".join(self._MSG), (chat, before_ts, limit))
        return [self._msg_row(r) for r in reversed(rows)]

    def insert_message(self, m):
        self.x("INSERT OR IGNORE INTO messages (chat, origin, n, ts, rx_ts, kind, text, reply_o, "
               "reply_n, fwd, mentions, att, poll, sys) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (m["chat"], m["origin"], m["n"], m["ts"], m.get("rx_ts", time.time()), m["kind"],
                m.get("text", ""), m.get("reply_o"), m.get("reply_n"),
                json.dumps(m["fwd"]) if m.get("fwd") else None, json.dumps(m.get("mentions") or []),
                json.dumps(m["att"]) if m.get("att") else None,
                json.dumps(m["poll"]) if m.get("poll") else None,
                json.dumps(m["sys"]) if m.get("sys") else None))
        if self.fts and m.get("text"):
            self.x("INSERT INTO search (text, chat, origin, n) VALUES (?,?,?,?)",
                   (m["text"], m["chat"], m["origin"], m["n"]))

    def delete_message(self, chat, origin, n):
        self.x("DELETE FROM messages WHERE chat=? AND origin=? AND n=?", (chat, origin, n))
        if self.fts:
            self.x("DELETE FROM search WHERE chat=? AND origin=? AND n=?", (chat, origin, n))

    def update_message(self, chat, origin, n, **f):
        sets, args = [], []
        for k, v in f.items():
            if k in ("reactions", "votes", "att", "poll", "fwd", "mentions", "sys"):
                v = json.dumps(v) if v is not None else None
            sets.append("%s=?" % k)
            args.append(v)
        self.x("UPDATE messages SET %s WHERE chat=? AND origin=? AND n=?" % ", ".join(sets),
               args + [chat, origin, n])
        if self.fts and "text" in f:
            self.x("DELETE FROM search WHERE chat=? AND origin=? AND n=?", (chat, origin, n))
            if f["text"]:
                self.x("INSERT INTO search (text, chat, origin, n) VALUES (?,?,?,?)",
                       (f["text"], chat, origin, n))

    def search(self, text, chat=None, limit=50):
        text = text.strip()
        if not text:
            return []
        if self.fts:
            words = " ".join('"%s"*' % w.replace('"', '') for w in text.split())
            try:
                rows = self.q("SELECT chat, origin, n FROM search WHERE search MATCH ? %s LIMIT ?"
                              % ("AND chat=?" if chat else ""),
                              (words, chat, limit) if chat else (words, limit))
            except sqlite3.OperationalError:
                rows = []
        else:  # pragma: no cover
            rows = self.q("SELECT chat, origin, n FROM messages WHERE text LIKE ? %s LIMIT ?"
                          % ("AND chat=?" if chat else ""),
                          ("%" + text + "%", chat, limit) if chat else ("%" + text + "%", limit))
        out = [self.message(*r) for r in rows]
        return sorted([m for m in out if m and not m["deleted"]], key=lambda m: -m["ts"])

    # ------------------------------------------------------------------ marks
    def set_read_mark(self, chat, member, ts):
        r = self.q1("SELECT read_ts FROM marks WHERE chat=? AND member=?", (chat, member))
        if r and r[0] >= ts:
            return False
        self.x("INSERT OR REPLACE INTO marks (chat, member, read_ts) VALUES (?,?,?)", (chat, member, ts))
        return True

    def read_marks(self, chat):
        return {m: t for m, t in self.q("SELECT member, read_ts FROM marks WHERE chat=?", (chat,))}

    def set_delivered(self, chat, origin, n, member, ts):
        try:
            self.x("INSERT INTO delivered (chat, origin, n, member, ts) VALUES (?,?,?,?,?)",
                   (chat, origin, n, member, ts))
            return True
        except sqlite3.IntegrityError:
            return False

    def delivered_to(self, chat, origin, n):
        return {m for (m,) in self.q("SELECT member FROM delivered WHERE chat=? AND origin=? AND n=?",
                                     (chat, origin, n))}

    # ------------------------------------------------------------------ blobs
    def blob(self, fid):
        r = self.q1("SELECT fid, size, chunks, have, path, complete, mime, name FROM blobs WHERE fid=?",
                    (fid,))
        if not r:
            return None
        d = dict(zip(("fid", "size", "chunks", "have", "path", "complete", "mime", "name"), r))
        d["have"] = set(json.loads(d["have"] or "[]"))
        return d

    def put_blob(self, fid, size, chunks, have, path, complete, mime="", name=""):
        self.x("INSERT INTO blobs (fid, size, chunks, have, path, complete, mime, name) "
               "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(fid) DO UPDATE SET size=excluded.size, "
               "chunks=excluded.chunks, have=excluded.have, path=excluded.path, "
               "complete=excluded.complete, mime=excluded.mime, name=excluded.name",
               (fid, size, chunks, json.dumps(sorted(have)), path, 1 if complete else 0, mime, name))

    def want_blob(self, fid, chat, origin, n):
        """Remember which message a download is for, so it resumes after a restart."""
        self.x("UPDATE blobs SET chat=?, origin=?, n=? WHERE fid=?", (chat, origin, n, fid))

    def wanted_blobs(self):
        return self.q("SELECT fid, chat, origin, n FROM blobs WHERE complete=0 AND chat IS NOT NULL")


class _Tx:
    def __init__(self, store):
        self.s = store

    def __enter__(self):
        if self.s._in_tx == 0:
            self.s.db.execute("BEGIN")
        self.s._in_tx += 1
        return self.s

    def __exit__(self, et, ev, tb):
        self.s._in_tx -= 1
        if self.s._in_tx == 0:
            self.s.db.execute("COMMIT" if et is None else "ROLLBACK")
        return False
