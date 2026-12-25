#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The bridge between the chat engine and the QML user interface.

One Backend object is registered as "Backend" in QML. It ticks the engine, turns
the engine's notifications into model updates, plays sounds and offers every
action of the app as a slot."""

import collections
import mimetypes
import os
import re
import sys
import time
import zlib

from PySide6.QtCore import (QObject, Signal, Slot, Property, QTimer, QUrl, QBuffer, QByteArray,
                            QIODevice, Qt, QSize)
from PySide6.QtGui import QImage, QImageReader, QPainter, QGuiApplication, QColor, QDesktopServices
from PySide6.QtQuick import QQuickImageProvider

from ..engine import ALL, chat_kind, direct_id
from ..games.protocol import REPLAY_MIME
from ..radio import RadioView
from . import util
from .models import ChatListModel, MessageModel, ContactModel, file_url

TBS = [30, 46, 76, 111, 149, 185, 217, 241, 269, 301, 325, 341, 388, 421, 453, 480, 528, 560, 592,
       640, 656, 688, 736, 768, 816, 864, 896, 912]
EFFECTS = {"🎉": "confetti", "🎊": "confetti", "🥳": "confetti", "❤️": "hearts", "❤": "hearts",
           "😍": "hearts", "🥰": "hearts", "💕": "hearts", "🔥": "fire", "⭐": "stars", "🌟": "stars",
           "✨": "stars", "🎆": "fireworks", "🎇": "fireworks", "🚀": "rocket"}
MAX_FILE = 64 << 20
IMAGE_MAX_SIDE = 1600
PNG_MAX = 1 << 20  # a see-through picture bigger than this goes out as a JPEG on white


def mcs_name(mcs):
    if mcs is None or mcs < 0:
        return ""
    mod = "QPSK" if mcs <= 4 else "16-QAM" if mcs <= 10 else "64-QAM" if mcs <= 19 else "256-QAM"
    return "%s, %d kb/s" % (mod, TBS[min(27, mcs)] * 8 // 10)


class ThumbProvider(QQuickImageProvider):
    """image://thumb/<fid>: the tiny preview sent with an image, shown while it loads."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.thumbs = {}

    def requestImage(self, ident, size, requested):
        data = self.thumbs.get(ident.split("?")[0])
        img = QImage()
        if data:
            img.loadFromData(data)
        if img.isNull():
            img = QImage(8, 8, QImage.Format_ARGB32)
            img.fill(QColor("#808080"))
        return img


class Backend(QObject):
    meChanged = Signal()
    currentChanged = Signal()
    headerChanged = Signal()
    networkChanged = Signal()
    pinnedChanged = Signal()
    typingChanged = Signal()
    incoming = Signal(str, str, str, int, str, str)  # chat, title, text, colour, initials, avatar
    effect = Signal(str)
    toast = Signal(str)
    reactionBurst = Signal(str, str)  # message key, emoji
    selectionChanged = Signal()
    unreadChanged = Signal()
    recordingChanged = Signal()
    recTick = Signal()
    callChanged = Signal()
    radioChanged = Signal()

    def __init__(self, engine, theme, sounds, data_dir, demo=None, prefs=None, parent=None):
        super().__init__(parent)
        self.engine = engine
        util.ME[0] = engine.iid
        self.theme = theme
        self.sound_files = sounds
        self.data_dir = data_dir
        self.demo = demo
        self.thumbs = ThumbProvider()
        self.chats = ChatListModel(self)
        self.messages = MessageModel(self)
        self.contacts = ContactModel(self)
        self.members = ContactModel(self)
        self.nearby = ContactModel(self, online_only=True)
        self.prefs = prefs
        self.history = collections.defaultdict(lambda: collections.deque(maxlen=120))
        self.radio_view = RadioView(time.time)
        self._radio = {}
        self._radio_seq = 0
        self._radio_links = None
        self._radio_watch = 0  # Radio pages open
        self._radio_built = 0.0
        self._unread = 0
        self._current = ""
        self._header = {}
        self._pinned = {}
        self._network = {}
        self._pending = []
        self._dirty = set()
        self._effects = {}
        self._window_active = True
        self._last_typing_sent = 0.0
        self._sounds = {}
        self._last_sound = {}
        self.mic = None
        self._rec = None  # NoteRecorder while a voice note is recorded
        self._rec_cid = ""
        self._rec_levels = collections.deque(maxlen=64)
        self._rec_chunk = []
        self._rec_level = 0.0
        self._loops = {}  # looping sounds (ringtones) by name
        self.calls = None
        self._call = {"state": "idle"}
        self._call_state = "idle"
        self.call_mic = None
        self.call_spk = None
        self._call_rs = None
        try:
            from ..calls import CallManager
            self.calls = CallManager(engine)
        except Exception as ex:  # numpy or Qt Multimedia missing: no calls
            print("voice calls are off:", repr(ex))
        self.call_timer = QTimer(self)
        self.call_timer.setInterval(250)
        self.call_timer.timeout.connect(self._update_call)
        engine.add_listener(self._on_engine)
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._tick)
        self.slow = QTimer(self)
        self.slow.setInterval(1000)
        self.slow.timeout.connect(self._each_second)
        theme.changed.connect(self._theme_changed)
        self.chats.rebuild()
        self.contacts.rebuild()
        self.nearby.rebuild()
        self._update_network()
        if prefs is not None:
            prefs.listeners.append(self._pref_changed)
            for k in ("autoDownloadMB", "clock24", "sendTyping"):
                self._pref_changed(k, prefs.get(k))

    def _pref_changed(self, key, value):
        if key == "autoDownloadMB":
            try:
                self.engine.auto_download = int(float(value) * (1 << 20))
            except (TypeError, ValueError):
                pass
        elif key == "clock24":
            util.CLOCK24[0] = bool(value)
            self.chats.rebuild()
            if self._current:
                self.messages.open(self._current)
        elif key == "sendTyping":
            self.engine.send_typing = bool(value)

    def start(self):
        self.timer.start()
        self.slow.start()

    # ================================================================== engine side
    def _on_engine(self, kind, *args):
        self._pending.append((kind,) + args)

    def _tick(self):
        if self.demo is not None:
            self.demo.tick()
        try:
            self.engine.tick()
        except Exception as e:  # keep the UI alive whatever happens
            print("engine tick failed:", repr(e))
        if self._pending:
            self._flush()
        self._radio_tick()

    def _flush(self):
        pend, self._pending = self._pending, []
        chats = contacts = header = False
        for ev in pend:
            kind = ev[0]
            if kind == "chat":
                chats = True
                if ev[1] == self._current:
                    header = True
            elif kind == "message":
                chats = True
                if ev[1] == self._current:
                    self.messages.refresh(ev[2], ev[3])
                    self._update_pinned()
            elif kind == "receipts":
                chats = True
                if ev[1] == self._current:
                    self.messages.refresh_mine()
            elif kind == "typing":
                chats = True
                if ev[1] == self._current:
                    header = True
                    self.typingChanged.emit()
            elif kind == "contact":
                chats = contacts = header = True
                if ev[1] == self.engine.iid:
                    self.meChanged.emit()
                if self._current:
                    self.messages.refresh_names()
            elif kind == "file":
                if self._current:
                    self.messages.refresh_file(ev[1])
                contacts = True
            elif kind == "incoming":
                self._on_incoming(ev[1], ev[2], ev[3])
            elif kind == "link":
                contacts = header = True
                self._update_network()
            elif kind == "call":
                self._on_call_change()
        if chats:
            self._rebuild_chats()
        if contacts:
            self.contacts.rebuild()
            self.nearby.rebuild()
            if self.members.chat:
                self.members.rebuild()
        if header:
            self._update_header()

    def _rebuild_chats(self):
        self.chats.rebuild()
        n = sum(r["unread"] for r in self.chats.rows if not r["muted"])
        if n != self._unread:
            self._unread = n
            self.unreadChanged.emit()
            if sys.platform in ("darwin", "win32"):
                try:
                    QGuiApplication.instance().setBadgeNumber(n)
                except (AttributeError, TypeError):
                    pass

    def _each_second(self):
        # presence comes and goes with time alone
        self._rebuild_chats()
        self.contacts.rebuild()
        self.nearby.rebuild()
        for st, l in self.engine.links.items():
            self.history[st].append(l.get("sinr") if l.get("up") else None)
        self._update_header()
        self._update_network()
        if self._rec is not None:
            self.engine.set_typing(self._rec_cid, "recording")

    def _on_incoming(self, cid, origin, n):
        e = self.engine
        ch = e.store.chat(cid)
        m = e.store.message(cid, origin, n)
        if not ch or not m:
            return
        if (ch["settings"] or {}).get("hidden"):
            e.set_chat_setting(cid, hidden=False)
        muted = (ch["settings"] or {}).get("muted")
        here = cid == self._current and self._window_active
        text = m["text"] or ""
        eff = EFFECTS.get(text.strip()) if text.strip() else None
        if here:
            if eff:
                self.effect.emit(eff)
            self.play("receive")
            return
        if muted and e.iid not in (m.get("mentions") or []):
            return
        title, color, avatar, online, ini = self.chat_identity(ch)
        who = e.name_of(origin)
        body = util.preview(m, self.short_name)
        if chat_kind(cid) != "direct":
            body = "%s: %s" % (who.split(" ")[0], body)
        self.play("notify")
        self.incoming.emit(cid, title, body, color, ini, avatar)

    # ================================================================== identity helpers
    def short_name(self, iid):
        if iid == self.engine.iid:
            return "You"
        return self.engine.name_of(iid)

    def avatar_url(self, iid):
        e = self.engine
        fid = e.profile.get("avatar") if iid == e.iid else (e.store.contact(iid) or {}).get("avatar")
        if not fid:
            return ""
        b = e.store.blob(fid)
        return file_url(b["path"]) if b and b["complete"] else ""

    def chat_identity(self, ch):
        """(title, colour index, avatar url, online, initials or emoji) of a chat."""
        e = self.engine
        cid = ch["id"]
        kind = chat_kind(cid)
        if cid == ALL:
            n = sum(1 for c in e.store.contacts() if c["iid"] != e.iid and e.is_present(c["iid"]))
            return "Everyone nearby", 8, "", n > 0, "📡"
        if kind == "direct":
            a, b = (int(x) for x in cid.split(":")[1:])
            other = b if a == e.iid else a
            c = e.store.contact(other) or {}
            name = c.get("name") or "Unknown"
            return name, util.color_index(other, c.get("color")), self.avatar_url(other), \
                e.is_present(other), util.initials(name)
        title = ch["title"] or "Group"
        icon = ch["icon"] or ""
        avatar = ""
        if icon.startswith("f:"):
            b = e.store.blob(icon[2:])
            avatar = file_url(b["path"]) if b and b["complete"] else ""
            icon = ""
        return title, util.color_index(zlib.crc32(cid.encode())), avatar, False, icon or util.initials(title)

    def att_info(self, m):
        a = m["att"] or {}
        fid = a.get("f")
        if not fid:
            return None
        prog, complete, path = self.engine.file_state(fid)
        th = a.get("th")
        if th and fid not in self.thumbs.thumbs:
            try:
                self.thumbs.thumbs[fid] = bytes.fromhex(th)
            except ValueError:
                pass
        return {"fid": fid, "name": a.get("nm", "file"), "size": int(a.get("sz", 0) or 0),
                "sizeText": util.size_label(a.get("sz", 0)), "mime": a.get("mi", ""),
                "w": int(a.get("w", 0) or 0), "h": int(a.get("h", 0) or 0),
                "thumb": ("image://thumb/" + fid) if th else "", "url": file_url(path) if complete else "",
                "progress": prog, "complete": complete, "loading": fid in self.engine.fetch,
                "du": float(a.get("du", 0) or 0), "duText": util.duration_label(a.get("du", 0)),
                "wv": list(a.get("wv", []))[:64],
                "replay": a.get("mi") == REPLAY_MIME or str(a.get("nm", "")).lower().endswith(".ofr")}

    # ================================================================== properties
    def _me(self):
        e = self.engine
        p = e.profile
        return {"iid": str(e.iid), "name": p.get("name", "Me"), "about": p.get("about", ""),
                "color": util.color_index(e.iid, p.get("color")), "initials": util.initials(p.get("name", "Me")),
                "avatar": self.avatar_url(e.iid), "station": e.station if e.station is not None else -1,
                "connected": bool(e.connected), "demo": self.demo is not None,
                "needsSetup": p.get("name", "") in ("", "Station")}

    me = Property("QVariantMap", _me, notify=meChanged)

    def _get_current(self):
        return self._current

    current = Property(str, _get_current, notify=currentChanged)

    def _get_header(self):
        return self._header

    header = Property("QVariantMap", _get_header, notify=headerChanged)

    def _get_pinned(self):
        return self._pinned

    pinned = Property("QVariantMap", _get_pinned, notify=pinnedChanged)

    def _get_network(self):
        return self._network

    network = Property("QVariantMap", _get_network, notify=networkChanged)

    def _chats(self):
        return self.chats

    chatModel = Property(QObject, _chats, constant=True)

    def _messages(self):
        return self.messages

    messageModel = Property(QObject, _messages, constant=True)

    def _contacts(self):
        return self.contacts

    contactModel = Property(QObject, _contacts, constant=True)

    def _members(self):
        return self.members

    memberModel = Property(QObject, _members, constant=True)

    def _nearby(self):
        return self.nearby

    nearbyModel = Property(QObject, _nearby, constant=True)

    def _get_unread(self):
        return self._unread

    totalUnread = Property(int, _get_unread, notify=unreadChanged)

    def _get_selected(self):
        return len(self.contacts.selected)

    selectedCount = Property(int, _get_selected, notify=selectionChanged)

    def _theme_changed(self):
        self._sounds = {}

    # ================================================================== header, pins, network
    def _update_header(self):
        e = self.engine
        cid = self._current
        if not cid:
            if self._header:
                self._header = {}
                self.headerChanged.emit()
            return
        ch = e.store.chat(cid)
        if not ch:
            return
        title, color, avatar, online, ini = self.chat_identity(ch)
        kind = chat_kind(cid)
        typing = e.typing(cid)
        sub, link = "", {}
        mem = e.members(cid)
        if typing:
            who = [e.name_of(i).split(" ")[0] for i, w in typing]
            rec = typing[0][1] == "recording"
            if kind == "direct":
                sub = "recording audio…" if rec else "typing…"
            else:
                sub = "%s %s…" % (" and ".join(who[:2]) if len(who) <= 2 else "%d people" % len(who),
                                  ("is recording" if rec else "is typing") if len(who) == 1 else "are typing")
        elif cid == ALL:
            n = sum(1 for c in e.store.contacts() if c["iid"] != e.iid and e.is_present(c["iid"]))
            sub = "%d station%s in range" % (n, "" if n == 1 else "s") if n else "nobody in range right now"
        elif kind == "direct":
            other = [i for i in mem if i != e.iid][0]
            c = e.store.contact(other) or {}
            sub = "online" if online else util.last_seen_label(c.get("last_seen"))
            l = e.link_of(other)
            if l and online:
                link = {"sinr": round(l["sinr"], 1) if l.get("sinr") is not None else None,
                        "mcs": l.get("mcs"), "text": mcs_name(l.get("mcs")),
                        "station": c.get("station")}
        else:
            on = sum(1 for i in mem if i != e.iid and e.is_present(i))
            sub = "%d members" % len(mem) + (", %d online" % on if on else "")
        other = ""
        if kind == "direct":
            other = str([i for i in mem if i != e.iid][0]) if any(i != e.iid for i in mem) else str(e.iid)
        me_in = cid == ALL or kind == "direct" or e.iid in mem
        h = {"id": cid, "title": title, "subtitle": sub, "kind": kind, "color": color, "avatar": avatar,
             "initials": ini, "online": online, "typing": bool(typing), "members": len(mem),
             "canSend": me_in, "isAdmin": e.iid in (ch["admins"] or []), "about": ch.get("about") or "",
             "link": link, "muted": bool((ch["settings"] or {}).get("muted")), "other": other,
             "pinnedChat": bool((ch["settings"] or {}).get("pinned"))}
        if h != self._header:
            self._header = h
            self.headerChanged.emit()

    def _update_pinned(self):
        cid = self._current
        p = {}
        if cid:
            rows = self.engine.store.q("SELECT origin, n FROM messages WHERE chat=? AND pinned=1 AND deleted=0 "
                                       "ORDER BY pin_ts DESC", (cid,))
            if rows:
                m = self.engine.store.message(cid, rows[0][0], rows[0][1])
                p = {"key": "%d:%d" % rows[0], "text": util.preview(m, self.short_name), "count": len(rows),
                     "keys": ["%d:%d" % r for r in rows]}
        if p != self._pinned:
            self._pinned = p
            self.pinnedChanged.emit()

    def _update_network(self):
        e = self.engine
        peers = []
        for st, l in sorted(e.links.items()):
            iid = e.iid_at.get(st)
            c = e.store.contact(iid) if iid is not None else None
            peers.append({"station": st, "name": c["name"] if c else "Station %d" % st,
                          "sinr": l.get("sinr") if l.get("sinr") is not None else -100,
                          "mcs": l.get("mcs") if l.get("mcs") is not None else -1,
                          "mcsText": mcs_name(l.get("mcs")), "up": bool(l.get("up")),
                          "color": util.color_index(iid, (c or {}).get("color")) if iid else 0})
        rep = e.mac_report or {}
        phy = rep.get("phy") or {}
        n = {"connected": bool(e.connected), "station": e.station if e.station is not None else -1,
             "halfDuplex": bool(rep.get("half_duplex")), "coordinator": phy.get("coord", -1),
             "state": phy.get("state", ""), "peers": peers, "demo": self.demo is not None,
             "mode": rep.get("mode", "auto"),
             "best": max([p["sinr"] for p in peers if p["up"]] or [-100])}
        if n != self._network:
            self._network = n
            self.networkChanged.emit()
            self.meChanged.emit()

    # ================================================================== radio stats
    def _radio_tick(self):
        e = self.engine
        fresh = False
        if e.radio_seq != self._radio_seq and e.radio is not None:
            self._radio_seq = e.radio_seq
            self.radio_view.on_radio(e.radio)
            fresh = True
        if e.mac_links is not self._radio_links:
            self._radio_links = e.mac_links
            self.radio_view.on_status(e.mac_links)
        now = time.time()
        if self._radio_watch > 0 and (fresh or now - self._radio_built > 1.0) and now - self._radio_built > 0.2:
            self._radio_built = now
            self._build_radio()

    def _build_radio(self):
        e = self.engine
        names, colors, mcs = {}, {}, {}
        for st in range(5):
            iid = e.iid_at.get(st)
            c = e.store.contact(iid) if iid is not None else None
            if c:
                names[st] = c.get("name") or "Station %d" % st
                colors[st] = util.color_index(iid, c.get("color"))
        for st, l in e.links.items():
            mcs[st] = (l.get("mcs"), l.get("mcs_out"))
        self._radio = self.radio_view.view(e.station, names, colors, e.mac_report, mcs)
        self.radioChanged.emit()

    def _get_radio(self):
        return self._radio

    radio = Property("QVariantMap", _get_radio, notify=radioChanged)

    @Slot(bool)
    def watchRadio(self, on):
        """The Radio page is open (on) or closed: the stats are only built for it."""
        self._radio_watch = max(0, self._radio_watch + (1 if on else -1))
        if on:
            self._build_radio()

    # ================================================================== window and sounds
    @Slot(bool)
    def setWindowActive(self, on):
        self._window_active = bool(on)
        if on and self._current:
            self.engine.set_viewing(self._current)

    @Slot(str)
    def play(self, name):
        pack = self.theme.get("sounds")
        if pack == "Off" or pack not in self.sound_files:
            return
        now = time.time()
        if now - self._last_sound.get(name, 0) < 0.08:
            return
        self._last_sound[name] = now
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        fx = self._sounds.get(name)
        if fx is None:
            path = self.sound_files[pack].get(name)
            if not path:
                return
            fx = QSoundEffect(self)
            fx.setSource(QUrl.fromLocalFile(path))
            self._sounds[name] = fx
        fx.setVolume(max(0.0, min(1.0, float(self.theme.get("volume") or 0.7))))
        fx.play()

    def play_loop(self, name):
        """Play a sound over and over (ringtones) until stop_loop."""
        self.stop_loop()
        pack = self.theme.get("sounds")
        if pack not in self.sound_files:
            pack = next(iter(self.sound_files), None)
        if pack is None:
            return
        path = self.sound_files[pack].get(name)
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        if not path:
            return
        fx = QSoundEffect(self)
        fx.setSource(QUrl.fromLocalFile(path))
        fx.setLoopCount(-2)  # QSoundEffect.Infinite
        fx.setVolume(max(0.2, min(1.0, float(self.theme.get("volume") or 0.7))))
        fx.play()
        self._loops[name] = fx

    def stop_loop(self):
        for fx in self._loops.values():
            fx.stop()
            fx.deleteLater()
        self._loops = {}

    # ================================================================== calls
    def _on_call_change(self):
        cm = self.calls
        c = cm.call if cm else None
        st = c.state if c is not None else "idle"
        prev, self._call_state = self._call_state, st
        if st != prev:
            if st == "incoming":
                self.play_loop("ring")
                if not self._window_active or not self.isVisibleChat(c):
                    name = self.engine.name_of(c.peer)
                    contact = self.engine.store.contact(c.peer) or {}
                    self.incoming.emit(self._call_chat(c), name, "📞 Incoming voice call",
                                       util.color_index(c.peer, contact.get("color")), util.initials(name),
                                       self.avatar_url(c.peer))
            elif st == "ringing":
                self.play_loop("ringback")
            else:
                self.stop_loop()
            if st == "active":
                self.play("call_connect")
                self._start_call_audio()
            elif prev == "active":
                self._stop_call_audio()
            if st == "ended":
                self.play("call_end")
                QTimer.singleShot(2600, self._clear_call)
            if st in ("calling", "ringing", "incoming", "active"):
                self.call_timer.start()
                self.timer.setInterval(10)  # voice wants a quick engine
            else:
                self.call_timer.stop()
                self.timer.setInterval(20)
        self._update_call()

    def isVisibleChat(self, c):
        return self._current == self._call_chat(c)

    def _call_chat(self, c):
        return direct_id(self.engine.iid, c.peer)

    def _clear_call(self):
        if self.calls and self.calls.call is not None and self.calls.call.state == "ended":
            self.calls.clear()

    def _start_call_audio(self):
        from .audio import MicSource, SpeakerSink
        from ..opus import StreamResampler
        if self.call_mic is None:
            self.call_mic = MicSource(self._call_mic_pcm, self)
            self.call_mic.silent.connect(self._mic_silent)
        if not self.call_mic.start():
            self.toast.emit((self.call_mic.error or "No microphone") + ": they will not hear you")
        self._call_rs = StreamResampler(self.call_mic.rate, 16000) if self.call_mic.rate != 16000 else None
        if self.call_spk is None:
            self.call_spk = SpeakerSink(self.calls.pull, self)
        if not self.call_spk.start():
            self.toast.emit((self.call_spk.error or "No speaker") + ": you will not hear them")

    def _stop_call_audio(self):
        if self.call_mic is not None:
            self.call_mic.stop()
        if self.call_spk is not None:
            self.call_spk.stop()

    def _call_mic_pcm(self, pcm):
        if self._call_rs is not None:
            pcm = self._call_rs.process(pcm)
        if self.calls is not None:
            self.calls.feed_mic(pcm)

    def _update_call(self):
        cm = self.calls
        info = cm.info() if cm else {"state": "idle"}
        if info["state"] != "idle":
            e = self.engine
            peer = info["peer"]
            c = e.store.contact(peer) or {}
            name = c.get("name") or e.name_of(peer)
            secs = info["seconds"]
            st = info["state"]
            reason = info.get("reason", "")
            status = {"calling": "Calling…", "ringing": "Ringing…", "incoming": "Incoming voice call",
                      "active": util.duration_label(secs)}.get(st, "")
            if st == "ended":
                status = {"ended": "Call ended", "lost": "Connection lost", "declined": "Declined",
                          "busy": "Busy on another call", "no answer": "No answer", "missed": "Missed call",
                          "cancelled": "Call cancelled", "unreachable": "Not reachable"}.get(reason, "Call ended")
                if secs > 0:
                    status += " · " + util.duration_label(secs)
            link = e.links.get(e.station_of.get(peer, -1)) or {}
            sinr = link.get("sinr")
            loss = max(info.get("loss", 0.0), info.get("peerLoss", 0))
            bars = 0 if st != "active" else (4 if loss < 2 and info["rtt"] < 250 else
                                             3 if loss < 6 else 2 if loss < 15 else 1)
            info.update({"name": name, "first": name.split(" ")[0], "initials": util.initials(name),
                         "color": util.color_index(peer, c.get("color")), "avatar": self.avatar_url(peer),
                         "chat": self._call_chat(cm.call), "status": status, "bars": bars,
                         "sinr": -100 if sinr is None else sinr,
                         "quality": ("%s · %d kb/s · %d ms" % ("HD voice" if info["codec"] == "opus" else "G.711",
                                                              info["kbps"], info["delay"] + info["rtt"] // 2))
                         if st == "active" else ""})
        self._call = info
        self.callChanged.emit()

    def _get_call(self):
        return self._call

    call = Property("QVariantMap", _get_call, notify=callChanged)

    @Slot(str)
    def startCall(self, cid):
        """Call the other person of a direct chat (the open one when cid is empty)."""
        cid = cid or self._current
        if not self.calls:
            self.toast.emit("Voice calls need numpy and Qt Multimedia")
            return
        if chat_kind(cid) != "direct":
            self.toast.emit("Calls are for one-to-one chats")
            return
        lo, hi = (int(x) for x in cid.split(":")[1:3])
        peer = hi if lo == self.engine.iid else lo
        if self._rec is not None:
            self.stopRecording(False)
        why = self.calls.start(peer)
        if why:
            self.toast.emit(why)
            self.play("error")

    @Slot()
    def acceptCall(self):
        if self.calls:
            self.calls.accept()

    @Slot()
    def declineCall(self):
        if self.calls:
            self.calls.reject()

    @Slot()
    def endCall(self):
        if self.calls:
            self.calls.hangup()

    @Slot(bool)
    def muteCall(self, on):
        if self.calls:
            self.calls.set_muted(on)

    @Slot(float)
    def setCallVolume(self, v):
        if self.call_spk is not None:
            self.call_spk.set_volume(v)

    # ================================================================== chats
    @Slot(str)
    def openChat(self, cid):
        e = self.engine
        if cid and not e.store.chat(cid):
            return
        if self._current and self._current != cid:
            e.set_typing(self._current, "")
            if self._rec is not None:
                self.stopRecording(False)
                self.toast.emit("Voice note discarded")
        self._current = cid
        self.messages.open(cid)
        e.set_viewing(cid if self._window_active else None)
        if cid:
            e.set_chat_setting(cid, keep=True) if chat_kind(cid) == "direct" else None
            ch = e.store.chat(cid)
            if ch and (ch["settings"] or {}).get("mention"):
                e.set_chat_setting(cid, mention=False)
        self.currentChanged.emit()
        self._update_header()
        self._update_pinned()
        self.chats.rebuild()
        if cid and chat_kind(cid) == "group":
            self.members.chat = cid
            self.members.rebuild()

    @Slot()
    def closeChat(self):
        self.openChat("")

    @Slot(result=int)
    def loadOlder(self):
        return self.messages.load_older()

    @Slot(str, result=int)
    def indexOf(self, key):
        """Row of a message, loading older ones until it is found (-1 if gone)."""
        for _ in range(50):
            i = self.messages.find(key)
            if i >= 0:
                return i
            if not self.messages.load_older():
                return -1
        return -1

    @Slot(str)
    def highlight(self, key):
        self.messages.set_highlight(key)
        QTimer.singleShot(1600, lambda: self.messages.set_highlight("") if self.messages.highlight == key else None)

    @Slot(str)
    def openDirect(self, iid):
        cid = self.engine.open_direct(int(iid))
        self.engine.set_chat_setting(cid, keep=True, hidden=False)
        self.chats.rebuild()
        self.openChat(cid)

    @Slot(str, "QVariantList", str, str, result=str)
    def createGroup(self, name, iids, icon, about):
        name = name.strip() or "New group"
        cid = self.engine.create_group(name, [int(i) for i in iids], icon=icon, about=about)
        self.chats.rebuild()
        self.openChat(cid)
        self.effect.emit("confetti")
        return cid

    @Slot(str, "QVariantList")
    def groupAdd(self, cid, iids):
        self._safe(lambda: self.engine.add_members(cid, [int(i) for i in iids]))

    @Slot(str, str)
    def groupRemove(self, cid, iid):
        self._safe(lambda: self.engine.remove_members(cid, [int(iid)]))

    @Slot(str, str, bool)
    def groupAdmin(self, cid, iid, on):
        self._safe(lambda: self.engine.set_admin(cid, int(iid), on))

    @Slot(str)
    def groupLeave(self, cid):
        self._safe(lambda: self.engine.leave_group(cid))

    @Slot(str, str, str, str)
    def groupInfo(self, cid, name, icon, about):
        ch = self.engine.store.chat(cid)
        if not ch:
            return
        self._safe(lambda: self.engine.update_group(
            cid, name=name if name != ch["title"] else None, icon=icon if icon != ch["icon"] else None,
            about=about if about != (ch.get("about") or "") else None))

    def _safe(self, fn):
        try:
            fn()
        except ValueError as e:
            self.toast.emit(str(e))

    @Slot(str, str, "QVariant")
    def chatSetting(self, cid, key, value):
        if key in ("muted", "pinned", "hidden", "wallpaper"):
            self.engine.set_chat_setting(cid, **{key: value})
            self.chats.rebuild()
            self._update_header()

    @Slot(str)
    def markRead(self, cid):
        self.engine.mark_read(cid)
        self._rebuild_chats()

    @Slot(str)
    def setFilter(self, text):
        self.chats.filter = text
        self.chats.rebuild()

    # ================================================================== sending
    @Slot(str, str, "QVariantList")
    def sendText(self, text, reply, mentions):
        text = text.strip()
        cid = self._current
        if not text or not cid:
            return
        ref = _key(reply)
        e = self.engine
        found = {int(m) for m in mentions}
        for name_iid in self._mention_candidates(cid):  # @Name typed by hand
            if re.search(r"@" + re.escape(name_iid[0]) + r"\b", text, re.I):
                found.add(name_iid[1])
        self._safe(lambda: e.send_text(cid, text, reply=ref, mentions=sorted(found)))
        e.set_typing(cid, "")
        e.set_draft(cid, "")
        self.play("send")
        eff = EFFECTS.get(text)
        if eff:
            self.effect.emit(eff)

    def _mention_candidates(self, cid):
        e = self.engine
        out = []
        for i in e.members(cid):
            if i != e.iid:
                out.append((e.name_of(i).split(" ")[0], i))
        return out

    @Slot(str, result="QVariantList")
    def mentionList(self, prefix):
        e = self.engine
        cid = self._current
        if not cid or chat_kind(cid) == "direct":
            return []
        out = []
        for i in e.members(cid):
            if i == e.iid:
                continue
            c = e.store.contact(i) or {}
            name = c.get("name") or "Unknown"
            if name.lower().startswith(prefix.lower()):
                out.append({"iid": str(i), "name": name, "initials": util.initials(name),
                            "color": util.color_index(i, c.get("color")), "avatar": self.avatar_url(i)})
        return out[:8]

    @Slot(str, str)
    def sendSticker(self, pack, sticker):
        if self._current:
            self._safe(lambda: self.engine.send_sticker(self._current, pack, sticker))
            self.play("send")

    @Slot(str, "QVariantList", bool)
    def sendPoll(self, question, options, multi):
        opts = [str(o).strip() for o in options if str(o).strip()]
        if self._current and question.strip() and len(opts) >= 2:
            self._safe(lambda: self.engine.send_poll(self._current, question.strip(), opts[:10], multi))
            self.play("send")

    @Slot(str, str)
    def sendFileUrl(self, url, caption):
        path = QUrl(url).toLocalFile() if url.startswith("file:") else url
        if not path or not os.path.isfile(path):
            self.toast.emit("Cannot open that file")
            return
        size = os.path.getsize(path)
        if size > MAX_FILE:
            self.toast.emit("Files up to %s can be sent" % util.size_label(MAX_FILE))
            return
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        name = os.path.basename(path)
        if mime.startswith("image/") and not mime.endswith("gif"):
            img = _read_image(path)
            if not img.isNull():
                self._send_image(img, name, caption)
                return
        with open(path, "rb") as f:
            data = f.read()
        self._safe(lambda: self.engine.send_file(self._current, data, kind="file", name=name, mime=mime))
        self.play("send")

    def _send_image(self, img, name, caption=""):
        if max(img.width(), img.height()) > IMAGE_MAX_SIDE:
            img = img.scaled(IMAGE_MAX_SIDE, IMAGE_MAX_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        data, ext, mime = None, ".png", "image/png"
        if _see_through(img):
            data = _encode(img, "PNG", -1)
        img = _on_white(img)
        if data is None or len(data) > PNG_MAX:
            data, ext, mime = _encode(img, "JPG", 82), ".jpg", "image/jpeg"
        thumb = _encode(img.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation), "JPG", 60)
        meta = {"w": img.width(), "h": img.height(), "th": thumb}
        base = os.path.splitext(name)[0] + ext
        cid = self._current
        self._safe(lambda: self.engine.send_file(cid, data, kind="image", name=base, mime=mime, meta=meta))
        self.play("send")

    @Slot(result=bool)
    def pasteImage(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull() or not self._current:
            return False
        self._send_image(img, "pasted.png")
        return True

    @Slot(str)
    def setTyping(self, text):
        if self._current:
            self.engine.set_typing(self._current, "typing" if text else "")
            self.engine.set_draft(self._current, text)

    # ================================================================== voice notes
    @Slot(result=bool)
    def startRecording(self):
        """Start recording a voice note for the open chat."""
        cid = self._current
        if not cid or self._rec is not None:
            return False
        from .audio import MicSource
        from ..voice import NoteRecorder
        if self.mic is None:
            self.mic = MicSource(self._on_mic, self)
            self.mic.silent.connect(self._mic_silent)
        if not self.mic.start():
            self.toast.emit(self.mic.error or "The microphone could not be opened")
            return False
        self._rec = NoteRecorder(self.mic.rate)
        self._rec_cid = cid
        self._rec_levels.clear()
        self._rec_chunk = []
        self._rec_level = 0.0
        self.play("voice_start")
        self.engine.set_typing(cid, "recording")
        self.recordingChanged.emit()
        self.recTick.emit()
        return True

    def _mic_silent(self):
        if sys.platform == "darwin":
            self.toast.emit("The microphone gives only silence. Allow it for this app (or Terminal) in "
                            "System Settings, Privacy & Security, Microphone")
        else:
            self.toast.emit("The microphone gives only silence. Check the input device and its volume")

    def _on_mic(self, pcm):
        r = self._rec
        if r is None:
            return
        from ..voice import level_of
        r.feed(pcm)
        self._rec_chunk.append(pcm)
        n = sum(c.size for c in self._rec_chunk)
        if n >= r.rate // 10:  # one bar per 100 ms
            import numpy as np
            lv = level_of(np.concatenate(self._rec_chunk))
            self._rec_chunk = []
            self._rec_level = lv
            self._rec_levels.append(round(lv, 3))
            self.recTick.emit()
        if r.full():
            QTimer.singleShot(0, lambda: self.stopRecording(True))

    @Slot(bool)
    def stopRecording(self, send):
        """Stop recording; send the note, or discard it."""
        r = self._rec
        if r is None:
            return
        self.mic.stop()
        self._rec = None
        cid = self._rec_cid
        self._rec_level = 0.0
        self.engine.set_typing(cid, "")
        self.recordingChanged.emit()
        self.recTick.emit()
        if not send:
            self.play("delete")
            return
        if r.seconds < 0.6:
            self.play("voice_stop")
            self.toast.emit("Too short: hold the mic button while you talk, or tap it to record")
            return
        data, mime, name, du, wv = r.finish()
        self._safe(lambda: self.engine.send_file(cid, data, kind="voice", name=name, mime=mime,
                                                 meta={"du": du, "wv": wv}))
        self.play("voice_stop")

    def _get_recording(self):
        return self._rec is not None

    def _get_rec_seconds(self):
        return self._rec.seconds if self._rec is not None else 0.0

    def _get_rec_levels(self):
        return list(self._rec_levels)

    def _get_rec_level(self):
        return self._rec_level

    recording = Property(bool, _get_recording, notify=recordingChanged)
    recSeconds = Property(float, _get_rec_seconds, notify=recTick)
    recLevels = Property("QVariantList", _get_rec_levels, notify=recTick)
    recLevel = Property(float, _get_rec_level, notify=recTick)

    @Slot(str, result=str)
    def draft(self, cid):
        ch = self.engine.store.chat(cid)
        return ch["draft"] if ch else ""

    # ================================================================== message actions
    @Slot(str, str)
    def editMessage(self, key, text):
        k = _key(key)
        if k and text.strip():
            self._safe(lambda: self.engine.edit(self._current, k, text.strip()))

    @Slot(str)
    def deleteMessage(self, key):
        k = _key(key)
        if k:
            self._safe(lambda: self.engine.delete(self._current, k))
            self.play("delete")

    @Slot(str, str)
    def toggleReaction(self, key, emoji):
        k = _key(key)
        if not k:
            return
        m = self.engine.store.message(self._current, *k)
        if not m:
            return
        cur = (m["reactions"] or {}).get(emoji, {}).get(str(self.engine.iid))
        on = not (cur and cur[0])
        self._safe(lambda: self.engine.react(self._current, k, emoji, on=on))
        if on:
            self.play("react")
            self.reactionBurst.emit(key, emoji)

    @Slot(str, bool)
    def pinMessage(self, key, on):
        k = _key(key)
        if k:
            self._safe(lambda: self.engine.pin(self._current, k, on=on))

    @Slot(str, "QVariantList")
    def vote(self, key, options):
        k = _key(key)
        if k:
            self._safe(lambda: self.engine.vote(self._current, k, [int(o) for o in options]))
            self.play("tap")

    @Slot(str, str)
    def forward(self, key, to_cid):
        k = _key(key)
        e = self.engine
        m = e.store.message(self._current, *k) if k else None
        if not m or m["deleted"]:
            return
        fwd = {"n": e.name_of(m["origin"])}
        if m["kind"] == "text":
            self._safe(lambda: e.send_text(to_cid, m["text"], fwd=fwd))
        elif m["att"] and m["kind"] in ("image", "file", "voice"):
            data = e.blob_bytes(m["att"]["f"])
            if data is None:
                self.toast.emit("Load it first, then forward it")
                return
            meta = {k2: v for k2, v in m["att"].items() if k2 in ("w", "h", "du", "wv")}
            if m["att"].get("th"):
                meta["th"] = bytes.fromhex(m["att"]["th"])
            self._safe(lambda: e.send_file(to_cid, data, kind=m["kind"], name=m["att"].get("nm", "file"),
                                           mime=m["att"].get("mi", ""), meta=meta))
        self.toast.emit("Forwarded")

    @Slot(str)
    def download(self, key):
        k = _key(key)
        if k:
            self.engine.download(self._current, *k)

    def file_path_of(self, key):
        """Where the file of a message in the open chat is, or None until it is complete."""
        k = _key(key)
        m = self.engine.store.message(self._current, *k) if k else None
        if not m or not m["att"] or not m["att"].get("f"):
            return None
        _, complete, path = self.engine.file_state(m["att"]["f"])
        return path if complete else None

    @Slot(str, result=str)
    def exportFile(self, key):
        """Copy a received file under its own name to Downloads; returns its URL."""
        k = _key(key)
        m = self.engine.store.message(self._current, *k) if k else None
        if not m or not m["att"]:
            return ""
        data = self.engine.blob_bytes(m["att"]["f"])
        if data is None:
            return ""
        d = os.path.join(os.path.expanduser("~"), "Downloads", "OFDMA Chat")
        os.makedirs(d, exist_ok=True)
        name = os.path.basename(m["att"].get("nm") or "file")
        path = os.path.join(d, name)
        base, ext = os.path.splitext(path)
        k2 = 1
        while os.path.exists(path):
            with open(path, "rb") as f:
                if f.read() == data:
                    return file_url(path)
            path = "%s (%d)%s" % (base, k2, ext)
            k2 += 1
        with open(path, "wb") as f:
            f.write(data)
        return file_url(path)

    @Slot(str, result="QVariantList")
    def receipts(self, key):
        k = _key(key)
        m = self.engine.store.message(self._current, *k) if k else None
        if not m:
            return []
        out = []
        for iid, state in self.engine.receipt_detail(m).items():
            c = self.engine.store.contact(iid) or {}
            out.append({"name": c.get("name") or "Unknown", "state": state,
                        "color": util.color_index(iid, c.get("color")), "initials": util.initials(c.get("name", "?")),
                        "avatar": self.avatar_url(iid)})
        out.sort(key=lambda r: ({"read": 0, "delivered": 1}.get(r["state"], 2), r["name"]))
        return out

    @Slot(result=str)
    def lastMineKey(self):
        """My newest text message in the open chat (Up arrow edits it)."""
        if not self._current:
            return ""
        r = self.engine.store.q("SELECT origin, n FROM messages WHERE chat=? AND origin=? AND kind='text' "
                                "AND deleted=0 ORDER BY ts DESC LIMIT 1", (self._current, self.engine.iid))
        return "%d:%d" % r[0] if r else ""

    @Slot(str, result=str)
    def messageText(self, key):
        k = _key(key)
        m = self.engine.store.message(self._current, *k) if k else None
        return (m["text"] or "") if m else ""

    @Slot(str, result="QVariantList")
    def search(self, text):
        text = text.strip()
        if len(text) < 2:
            return []
        out = []
        for m in self.engine.store.search(text)[:60]:
            ch = self.engine.store.chat(m["chat"])
            if not ch:
                continue
            title = self.chat_identity(ch)[0]
            out.append({"chat": m["chat"], "key": "%d:%d" % (m["origin"], m["n"]), "title": title,
                        "who": self.short_name(m["origin"]), "text": m["text"], "time": util.time_label(m["ts"])})
        return out

    # ================================================================== profile
    @Slot(str, str, int)
    def setProfile(self, name, about, color):
        name = name.strip()[:40] or "Station %s" % (self.engine.station if self.engine.station is not None else "")
        self.engine.set_profile(name=name, about=about.strip()[:140], color=str(color))
        self.meChanged.emit()

    @Slot(str)
    def setAvatar(self, url):
        path = QUrl(url).toLocalFile() if url.startswith("file:") else url
        img = _read_image(path)
        if img.isNull():
            self.toast.emit("That is not a picture")
            return
        img = _on_white(img)
        side = min(img.width(), img.height())
        img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
        img = img.scaled(256, 256, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        data = _encode(img, "JPG", 85)
        fid = self.engine.store_file(data, "image/jpeg", "avatar.jpg")
        self.engine.set_profile(avatar=fid)
        self.meChanged.emit()

    @Slot()
    def clearAvatar(self):
        self.engine.set_profile(avatar="")
        self.meChanged.emit()

    @Slot(str)
    def setHalfDuplex(self, mode):
        try:
            self.engine.tr.set_half_duplex(mode)
        except AttributeError:
            self.toast.emit("Not available in demo mode")

    @Slot(result="QVariantList")
    def themeNames(self):
        return self.theme.names()

    # ================================================================== pickers and info pages
    @Slot(str)
    def toggleSelect(self, iid):
        sel = self.contacts.selected
        sel.symmetric_difference_update({str(iid)})
        self.contacts.rebuild()
        self.selectionChanged.emit()

    @Slot()
    def clearSelection(self):
        self.contacts.selected.clear()
        self.contacts.rebuild()
        self.selectionChanged.emit()

    @Slot(result="QVariantList")
    def selection(self):
        return sorted(self.contacts.selected)

    @Slot(str)
    def setListFilter(self, kind):
        self.chats.kind_filter = kind
        self._rebuild_chats()

    @Slot(str)
    def showMembers(self, cid):
        self.members.chat = cid or None
        self.members.rebuild()

    @Slot(str, result="QVariantMap")
    def contactInfo(self, iid):
        e = self.engine
        try:
            i = int(iid)
        except ValueError:
            return {}
        c = e.store.contact(i) or {}
        name = c.get("name") or "Unknown"
        online = i == e.iid or e.is_present(i)
        l = e.link_of(i) or {}
        groups = []
        for ch in e.store.chats():
            if ch["kind"] == "group" and i in (ch["members"] or []) and e.iid in (ch["members"] or []):
                t, col, av, _, ini = self.chat_identity(ch)
                groups.append({"id": ch["id"], "title": t, "color": col, "avatar": av, "initials": ini,
                               "members": len(ch["members"] or [])})
        sinr = l.get("sinr")
        st = c.get("station")
        return {"iid": str(i), "name": name, "about": c.get("about") or "", "isMe": i == e.iid,
                "color": util.color_index(i, c.get("color")), "initials": util.initials(name),
                "avatar": self.avatar_url(i), "online": online,
                "lastSeen": "online" if online else util.last_seen_label(c.get("last_seen")),
                "station": st if st is not None else -1, "sinr": round(sinr, 1) if sinr is not None else -100,
                "mcs": l.get("mcs") if l.get("mcs") is not None else -1, "mcsText": mcs_name(l.get("mcs")),
                "mcsOut": l.get("mcs_out") if l.get("mcs_out") is not None else -1,
                "mcsOutText": mcs_name(l.get("mcs_out")), "groups": groups,
                "history": self.linkHistory(st) if st is not None else []}

    @Slot(int, result="QVariantList")
    def linkHistory(self, station):
        return [v if v is not None else -100.0 for v in self.history.get(station, [])]

    @Slot(str, result="QVariantList")
    def sharedMedia(self, cid):
        e = self.engine
        out = []
        rows = e.store.q("SELECT origin, n FROM messages WHERE chat=? AND kind IN ('image','file','voice') "
                         "AND deleted=0 ORDER BY ts DESC LIMIT 60", (cid,))
        for o, n in rows:
            m = e.store.message(cid, o, n)
            a = self.att_info(m) if m else None
            if a:
                a["key"] = "%d:%d" % (o, n)
                a["kind"] = m["kind"]
                a["time"] = util.time_label(m["ts"])
                out.append(a)
        return out

    @Slot(str, result="QVariantList")
    def searchChat(self, text):
        """Keys of the open chat's messages that contain text, newest first."""
        text = text.strip()
        if len(text) < 2 or not self._current:
            return []
        return ["%d:%d" % (m["origin"], m["n"]) for m in self.engine.store.search(text, chat=self._current,
                                                                                    limit=200)]

    @Slot(str, str, int)
    def finishSetup(self, name, about, color):
        self.setProfile(name, about, color)

    @Slot(str)
    def copyText(self, text):
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("Copied")

    @Slot(str)
    def openUrl(self, url):
        QDesktopServices.openUrl(QUrl(url))

    @Slot(result="QVariantMap")
    def stats(self):
        e = self.engine
        st = e.store
        n_msgs = st.q("SELECT COUNT(*) FROM messages")[0][0]
        size = st.q("SELECT COALESCE(SUM(size),0) FROM blobs WHERE complete=1")[0][0]
        return {"messages": n_msgs, "files": util.size_label(size), "queued": util.size_label(
            (e.mac_report or {}).get("queued", 0)), "iid": str(e.iid),
            "sent": int(e.stats.get("bytes_out", 0)), "received": int(e.stats.get("bytes_in", 0))}


def _key(s):
    try:
        o, n = str(s).split(":")
        return int(o), int(n)
    except (ValueError, AttributeError):
        return None


def _read_image(path):
    """A picture file the right way up: phones store photos as the sensor saw them, with a
    note on how to turn them."""
    r = QImageReader(path)
    r.setAutoTransform(True)
    return r.read()


def _see_through(img):
    """Whether any pixel lets the background through (an alpha channel alone does not say)."""
    if not img.hasAlphaChannel():
        return False
    a, w = img.convertToFormat(QImage.Format_Alpha8), img.width()
    return any(bytes(a.constScanLine(y))[:w].count(255) < w for y in range(a.height()))


def _on_white(img):
    """JPEG has no transparency: put the picture on white, or see-through parts turn black."""
    if not img.hasAlphaChannel():
        return img
    out = QImage(img.size(), QImage.Format_RGB32)
    out.fill(Qt.white)
    p = QPainter(out)
    p.drawImage(out.rect(), img)
    p.end()
    return out


def _encode(img, fmt, quality):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, fmt, quality)
    buf.close()
    return bytes(ba.data())
