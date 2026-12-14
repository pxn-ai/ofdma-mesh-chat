#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""List models the QML views show: chats, the messages of the open chat, contacts.

They read the engine's store and are told what changed by the Backend, so
updates are row by row (QML animates inserts, moves and changes)."""

import time

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, QByteArray, Signal, Property, QUrl, Slot

from ..engine import ALL, chat_kind
from . import util

GROUP_GAP = 300.0  # seconds: a new bubble group after this pause


def _roles(names):
    return {Qt.UserRole + 1 + i: QByteArray(n.encode()) for i, n in enumerate(names)}


class _ListModel(QAbstractListModel):
    ROLES = []
    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self._roles = _roles(self.ROLES)
        self._index = {Qt.UserRole + 1 + i: n for i, n in enumerate(self.ROLES)}

    def roleNames(self):
        return self._roles

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        name = self._index.get(role)
        if name is None:
            return None
        return self.value(index.row(), name)

    def value(self, row, name):
        return self.rows[row].get(name)

    @Slot(int, str, result="QVariant")
    def get(self, row, name):
        if 0 <= row < len(self.rows):
            return self.value(row, name)
        return None

    def _count(self):
        return len(self.rows)

    count = Property(int, _count, notify=countChanged)

    def sync(self, new, key="id"):
        """Bring rows to `new` with inserts, removes, moves and changes."""
        want = [r[key] for r in new]
        wanted = set(want)
        # removals
        i = len(self.rows) - 1
        while i >= 0:
            if self.rows[i][key] not in wanted:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.rows[i]
                self.endRemoveRows()
            i -= 1
        by_key = {r[key]: r for r in new}
        for target, k in enumerate(want):
            cur = next((j for j in range(target, len(self.rows)) if self.rows[j][key] == k), None)
            if cur is None:
                self.beginInsertRows(QModelIndex(), target, target)
                self.rows.insert(target, by_key[k])
                self.endInsertRows()
                continue
            if cur != target:
                self.beginMoveRows(QModelIndex(), cur, cur, QModelIndex(), target)
                self.rows.insert(target, self.rows.pop(cur))
                self.endMoveRows()
            if self.rows[target] != by_key[k]:
                self.rows[target] = by_key[k]
                ix = self.index(target)
                self.dataChanged.emit(ix, ix)
        self.countChanged.emit()


class ChatListModel(_ListModel):
    ROLES = ["cid", "kind", "title", "initials", "color", "avatar", "online", "onlineCount", "members",
             "lastText", "lastSender", "lastTime", "lastTs", "lastMine", "lastStatus", "unread",
             "typing", "muted", "pinned", "draft", "mention", "isAll"]

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.b = backend
        self.filter = ""
        self.kind_filter = "all"  # all, unread, groups, direct

    def rebuild(self):
        e = self.b.engine
        st = e.store
        out = []
        now = time.time()
        for ch in st.chats():
            cid = ch["id"]
            s = ch["settings"] or {}
            if s.get("hidden"):
                continue
            kind = chat_kind(cid)
            title, color, avatar, online, ini = self.b.chat_identity(ch)
            if self.filter and self.filter.lower() not in title.lower():
                continue
            kf = self.kind_filter
            if kf != "all" and cid != self.b._current:
                if kf == "unread" and not (ch["unread"] or s.get("mention")):
                    continue
                if kf == "groups" and kind != "group":
                    continue
                if kf == "direct" and kind != "direct":
                    continue
            last = st.messages(cid, limit=1)
            m = last[-1] if last else None
            mem = e.members(cid)
            typing = e.typing(cid)
            ttext = ""
            if typing:
                who = [e.name_of(i).split(" ")[0] for i, w in typing]
                what = typing[0][1]
                verb = "is recording" if what == "recording" else "is typing"
                if kind == "direct":
                    ttext = "recording audio…" if what == "recording" else "typing…"
                elif len(who) == 1:
                    ttext = "%s %s…" % (who[0], verb)
                else:
                    ttext = "%s and %s are typing…" % (", ".join(who[:-1]), who[-1])
            if kind == "direct" and not m and not ch["draft"] and not s.get("keep"):
                continue  # a direct chat shows once it has something
            row = {
                "id": cid, "cid": cid, "kind": kind, "title": title, "initials": ini, "color": color, "avatar": avatar,
                "online": online,
                "onlineCount": sum(1 for i in mem if i != e.iid and e.is_present(i)),
                "members": len(mem),
                "lastText": util.preview(m, self.b.short_name) if m else "",
                "lastSender": ("You" if m["origin"] == e.iid else e.name_of(m["origin"]).split(" ")[0])
                if m and kind != "direct" and m["kind"] != "sys" else "",
                "lastTime": util.time_label(m["ts"] if m else ch["last_ts"] or ch["created"], now),
                "lastTs": (m["ts"] if m else 0) or ch["last_ts"] or ch["created"] or 0,
                "lastMine": bool(m and m["origin"] == e.iid and m["kind"] != "sys"),
                "lastStatus": e.message_status(m) or "" if m and m["origin"] == e.iid else "",
                "unread": int(ch["unread"] or 0),
                "typing": ttext,
                "muted": bool(s.get("muted")),
                "pinned": bool(s.get("pinned")),
                "draft": ch["draft"] or "",
                "mention": bool(s.get("mention")),
                "isAll": cid == ALL,
            }
            out.append(row)
        out.sort(key=lambda r: (not r["pinned"], -r["lastTs"]))
        self.sync(out)


class MessageModel(_ListModel):
    """Messages of the open chat, newest first (the view lays out bottom to top)."""

    ROLES = ["key", "origin", "mine", "kind", "text", "ts", "timeText", "deleted", "edited", "pinned",
             "senderName", "senderColor", "senderInitials", "senderAvatar", "replyKey", "replyName",
             "replyText", "replyKind", "fwdName", "reactions", "status", "att", "poll", "sysText",
             "sticker", "mentionMe", "fresh", "showDate", "dateText", "firstOfGroup", "lastOfGroup",
             "emojiOnly", "highlight"]
    loadedAll = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.b = backend
        self.cid = None
        self.complete = False  # every older message is loaded
        self.highlight = ""

    # ------------------------------------------------------------------ loading
    def open(self, cid):
        self.beginResetModel()
        self.cid = cid
        self.rows = []
        self.complete = False
        if cid:
            ms = self.b.engine.store.messages(cid, limit=80)
            self.rows = [self._row(m, fresh=False) for m in reversed(ms)]
            self.complete = len(ms) < 80
        self.endResetModel()
        self.countChanged.emit()

    def load_older(self):
        if not self.cid or self.complete or not self.rows:
            return 0
        oldest = self.rows[-1]["ts"]
        ms = self.b.engine.store.messages(self.cid, before_ts=oldest, limit=60)
        have = {r["key"] for r in self.rows}
        ms = [m for m in ms if "%d:%d" % (m["origin"], m["n"]) not in have]
        if len(ms) < 60:
            self.complete = True
            self.loadedAll.emit()
        if not ms:
            return 0
        first = len(self.rows)
        self.beginInsertRows(QModelIndex(), first, first + len(ms) - 1)
        self.rows.extend(self._row(m, fresh=False) for m in reversed(ms))
        self.endInsertRows()
        self._touch(first - 1)
        self.countChanged.emit()
        return len(ms)

    # ------------------------------------------------------------------ updates
    def find(self, key):
        for i, r in enumerate(self.rows):
            if r["key"] == key:
                return i
        return -1

    def refresh(self, origin, n):
        key = "%d:%d" % (origin, n)
        i = self.find(key)
        m = self.b.engine.store.message(self.cid, origin, n)
        if m is None:
            if i >= 0:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.rows[i]
                self.endRemoveRows()
                self._touch(i - 1, i)
                self.countChanged.emit()
            return
        if i >= 0:
            new = self._row(m, fresh=self.rows[i]["fresh"])
            if new != self.rows[i]:
                self.rows[i] = new
                self._touch(i - 1, i, i + 1)
            return
        # a new one: by (ts, origin, n), newest first
        k = (m["ts"], m["origin"], m["n"])
        pos = 0
        while pos < len(self.rows) and (self.rows[pos]["ts"], self.rows[pos]["origin"],
                                         int(self.rows[pos]["key"].split(":")[1])) > k:
            pos += 1
        if pos == len(self.rows) and not self.complete and self.rows:
            return  # older than what is loaded: it shows when scrolled to
        self.beginInsertRows(QModelIndex(), pos, pos)
        self.rows.insert(pos, self._row(m, fresh=pos < 3))
        self.endInsertRows()
        self._touch(pos - 1, pos + 1)
        self.countChanged.emit()

    def refresh_mine(self):
        """Receipts changed: recompute the ticks of my messages."""
        e = self.b.engine
        for i, r in enumerate(self.rows):
            if r["mine"] and r["kind"] != "sys":
                o, n = (int(x) for x in r["key"].split(":"))
                m = e.store.message(self.cid, o, n)
                st = e.message_status(m) if m else ""
                if st != r["status"]:
                    r["status"] = st
                    ix = self.index(i)
                    self.dataChanged.emit(ix, ix)

    def refresh_file(self, fid):
        for i, r in enumerate(self.rows):
            a = r.get("att")
            if a and a.get("fid") == fid:
                o, n = (int(x) for x in r["key"].split(":"))
                m = self.b.engine.store.message(self.cid, o, n)
                if m:
                    self.rows[i] = self._row(m, fresh=r["fresh"])
                    ix = self.index(i)
                    self.dataChanged.emit(ix, ix)

    def refresh_names(self):
        e = self.b.engine
        for i, r in enumerate(self.rows):
            o, n = (int(x) for x in r["key"].split(":"))
            m = e.store.message(self.cid, o, n)
            if m:
                new = self._row(m, fresh=r["fresh"])
                if new != r:
                    self.rows[i] = new
                    ix = self.index(i)
                    self.dataChanged.emit(ix, ix)

    def set_highlight(self, key):
        old = self.find(self.highlight)
        self.highlight = key
        for i in (old, self.find(key)):
            if 0 <= i < len(self.rows):
                ix = self.index(i)
                self.dataChanged.emit(ix, ix)

    def _touch(self, *rows):
        for i in rows:
            if 0 <= i < len(self.rows):
                ix = self.index(i)
                self.dataChanged.emit(ix, ix)

    # ------------------------------------------------------------------ rows
    def _row(self, m, fresh):
        e = self.b.engine
        st = e.store
        mine = m["origin"] == e.iid
        key = "%d:%d" % (m["origin"], m["n"])
        c = st.contact(m["origin"]) if not mine else None
        name = "You" if mine else (c["name"] if c else "Unknown")
        color = util.color_index(m["origin"], (c or {}).get("color") if not mine else e.profile.get("color"))
        reply = None
        if m.get("reply_o") is not None:
            rm = st.message(self.cid, m["reply_o"], m["reply_n"])
            reply = {"key": "%d:%d" % (m["reply_o"], m["reply_n"]),
                     "name": ("You" if m["reply_o"] == e.iid else e.name_of(m["reply_o"])),
                     "text": util.preview(rm, self.b.short_name) if rm else "Message not loaded yet",
                     "kind": rm["kind"] if rm else ""}
        reacts = []
        for emoji, who in (m["reactions"] or {}).items():
            on = [o for o, v in who.items() if v[0]]
            if on:
                reacts.append({"e": emoji, "n": len(on), "mine": str(e.iid) in on,
                               "names": ", ".join(e.name_of(int(o)).split(" ")[0] for o in on[:8])})
        reacts.sort(key=lambda r: (-r["n"], r["e"]))
        att = self.b.att_info(m) if m["att"] and not m["deleted"] else None
        if m["kind"] == "call" and not m["deleted"]:
            ca = m["att"] or {}
            st = ca.get("call", "")
            att = {"call": st, "du": float(ca.get("du", 0) or 0), "text": util.call_text(ca, mine),
                   "bad": st not in ("answered",), "sub": util.duration_label(ca.get("du", 0))
                   if st == "answered" else ("Tap to call back" if not mine else "Tap to call again")}
        if m["kind"] == "game" and not m["deleted"]:
            att = {"game": dict((m["att"] or {}).get("game") or {})}
        poll = None
        if m["kind"] == "poll" and m["poll"] and not m["deleted"]:
            opts = m["poll"].get("o", [])
            counts = [0] * len(opts)
            voters = [[] for _ in opts]
            mine_v = []
            for o, v in (m["votes"] or {}).items():
                for k in v[0]:
                    if 0 <= k < len(opts):
                        counts[k] += 1
                        voters[k].append(e.name_of(int(o)).split(" ")[0])
                        if int(o) == e.iid:
                            mine_v.append(k)
            total = len([1 for v in (m["votes"] or {}).values() if v[0]])
            poll = {"q": m["poll"].get("q", ""), "multi": bool(m["poll"].get("multi")), "total": total,
                    "options": [{"text": t, "count": counts[k], "mine": k in mine_v,
                                 "voters": ", ".join(voters[k][:6])} for k, t in enumerate(opts)]}
        text = m["text"] or ""
        emoji_only = bool(text) and len(text) <= 8 and all(_is_emoji(ch) for ch in text.replace(" ", ""))
        mention_me = e.iid in (m.get("mentions") or [])
        fwd = m.get("fwd")
        return {
            "key": key, "origin": m["origin"], "mine": mine, "kind": m["kind"], "text": text, "ts": m["ts"],
            "timeText": util.clock_label(m["ts"]), "deleted": bool(m["deleted"]), "edited": bool(m["edited"]),
            "pinned": bool(m["pinned"]), "senderName": name, "senderColor": color,
            "senderInitials": util.initials(name if not mine else e.profile.get("name", "Me")),
            "senderAvatar": self.b.avatar_url(m["origin"]),
            "replyKey": reply["key"] if reply else "", "replyName": reply["name"] if reply else "",
            "replyText": reply["text"] if reply else "", "replyKind": reply["kind"] if reply else "",
            "fwdName": (fwd.get("n") if isinstance(fwd, dict) else str(fwd)) if fwd else "",
            "reactions": reacts, "status": (e.message_status(m) or "") if mine and m["kind"] != "sys" else "",
            "att": att, "poll": poll,
            "sysText": util.sys_text(m["sys"] or {}, m["origin"], self.b.short_name) if m["kind"] == "sys" else "",
            "sticker": (m["att"] or {}).get("sticker", []) if m["kind"] == "sticker" else [],
            "mentionMe": mention_me, "fresh": fresh, "emojiOnly": emoji_only,
        }

    def value(self, row, name):
        r = self.rows[row]
        if name in ("showDate", "dateText", "firstOfGroup", "lastOfGroup", "highlight"):
            older = self.rows[row + 1] if row + 1 < len(self.rows) else None
            newer = self.rows[row - 1] if row > 0 else None
            if name == "showDate":
                return older is None or util.day_key(older["ts"]) != util.day_key(r["ts"])
            if name == "dateText":
                return util.day_label(r["ts"])
            if name == "highlight":
                return r["key"] == self.highlight
            if name == "firstOfGroup":
                return older is None or _breaks(older, r)
            return newer is None or _breaks(r, newer)
        return r.get(name)


def _breaks(a, b):
    """True when b starts a new bubble group after a."""
    return (a["origin"] != b["origin"] or a["kind"] == "sys" or b["kind"] == "sys"
            or util.day_key(a["ts"]) != util.day_key(b["ts"]) or b["ts"] - a["ts"] > GROUP_GAP)


def _is_emoji(ch):
    o = ord(ch)
    return (0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF or 0xFE00 <= o <= 0xFE0F
            or o == 0x200D or 0x1F1E6 <= o <= 0x1F1FF or 0x2190 <= o <= 0x21FF or 0x2B00 <= o <= 0x2BFF
            or 0xE0020 <= o <= 0xE007F or o in (0x203C, 0x2049, 0x3030, 0x303D, 0x3297, 0x3299, 0xA9, 0xAE))


class ContactModel(_ListModel):
    ROLES = ["iid", "name", "about", "initials", "color", "avatar", "online", "station", "lastSeen",
             "sinr", "mcs", "quality", "isMe", "selected", "admin", "member"]

    def __init__(self, backend, online_only=False, parent=None):
        super().__init__(parent)
        self.b = backend
        self.selected = set()
        self.online_only = online_only
        self.chat = None  # when set: the members of this chat

    def rebuild(self):
        e = self.b.engine
        now = time.time()
        out = []
        ch = e.store.chat(self.chat) if self.chat else None
        members = set(e.members(self.chat)) if self.chat else None
        admins = set(ch["admins"]) if ch else set()
        for c in e.store.contacts():
            iid = c["iid"]
            if members is not None and iid not in members:
                continue
            if members is None and iid == e.iid:
                continue
            link = e.link_of(iid) if iid != e.iid else None
            online = iid == e.iid or e.is_present(iid)
            if self.online_only and (iid == e.iid or not online):
                continue
            sinr = link.get("sinr") if link else None
            out.append({
                "id": str(iid), "iid": str(iid), "name": c["name"] if iid != e.iid else e.profile.get("name", "Me"),
                "about": c.get("about") or "", "initials": util.initials(c["name"]),
                "color": util.color_index(iid, c.get("color")), "avatar": self.b.avatar_url(iid),
                "online": online, "station": c.get("station") if c.get("station") is not None else -1,
                "lastSeen": "online" if online else util.last_seen_label(c.get("last_seen"), now),
                "sinr": sinr if sinr is not None else -100.0,
                "mcs": link.get("mcs") if link and link.get("mcs") is not None else -1,
                "quality": _quality(sinr) if online and iid != e.iid else 0,
                "isMe": iid == e.iid, "selected": str(iid) in self.selected,
                "admin": iid in admins, "member": members is not None,
            })
        out.sort(key=lambda r: (not r["isMe"], not r["online"], r["name"].lower()))
        self.sync(out)


def _quality(sinr):
    """0..4 bars from the link SINR in dB."""
    if sinr is None:
        return 2
    return 4 if sinr >= 20 else 3 if sinr >= 12 else 2 if sinr >= 6 else 1


def file_url(path):
    return QUrl.fromLocalFile(path).toString() if path else ""
