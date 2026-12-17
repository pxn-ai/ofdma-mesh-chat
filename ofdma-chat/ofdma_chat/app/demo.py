#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Demo mode: four chatty stations in the same process, on the stand-in network,
so the app can be tried (and its screens tested) without radios."""

import math
import os
import random
import re
import time

import numpy as np

from ..engine import ChatEngine, ALL, chat_kind
from ..loopnet import LoopNet
from ..store import Store

PERSONAS = [
    {"name": "Nova Reyes", "about": "Antenna tinkerer 📡", "color": "3", "pitch": 205.0,
     "style": ["haha nice", "totally", "let me check the waterfall 📈", "brb, re-flashing firmware",
               "that SINR though 🔥", "who's up for Ludo later? 🎲"]},
    {"name": "Kai Moreno", "about": "Arena champion 🏆", "color": "1", "pitch": 118.0,
     "style": ["gg", "lol", "no way 😂", "arena rematch?", "my link is solid today", "same here"]},
    {"name": "Mira Chen", "about": "Signals & coffee ☕", "color": "2", "pitch": 220.0,
     "style": ["sounds good!", "interesting 🤔", "I measured 24 dB on my side", "coffee first ☕",
               "the mesh is so quiet tonight", "👍"]},
    {"name": "Orion Pike", "about": "Making the radios talk", "color": "5", "pitch": 105.0,
     "style": ["copy that", "roger 📻", "nice one", "testing 1 2 3", "half duplex? never heard of it 😎",
               "loud and clear"]},
]

GREETINGS = ["Hey {n}! 👋", "Hi {n} 🙂", "Hello there!", "Yo {n}!", "Hey hey 👋"]
QUESTIONS = ["Good question 🤔", "I think so!", "Not sure, let me check", "Yes!", "Probably not 😅",
             "Ask me again after coffee ☕"]
GAMES = ["I'm in! 🎲", "Ludo? Only if I'm blue 💙", "Arena battle, now! ⚔️", "Give me 5 minutes"]
RADIO = ["Link looks great from here 📶", "My E200 is warm but happy", "256-QAM all the way 🚀",
         "Moving my antenna a bit, one sec"]
THANKS = ["Anytime!", "😊", "No problem", "👍"]
REACTS = ["👍", "❤️", "😂", "🔥", "😮", "🎉"]
STARTERS = ["Anyone around?", "The mesh is up 🎉", "Who wants to play Ludo tonight?",
            "Just got 26 dB SINR, new record 📡", "Morning everyone ☀️", "Testing a new antenna 📡",
            "Arena rematch at 9? ⚔️", "Coffee break ☕"]


class Bot:
    def __init__(self, demo, engine, persona, rng):
        self.demo = demo
        self.e = engine
        self.p = persona
        self.rng = rng
        self.todo = []  # (time, fn)
        self.next_idle = time.time() + rng.uniform(25, 60)
        self.away_until = 0.0
        self.cm = None  # voice calls: the bots answer and talk (a synthetic voice)
        self.voice = None
        self.call_t0 = 0.0
        self.call_fed = 0
        self.call_heard = 0
        self.call_state = "idle"
        engine.add_listener(self._on)

    def enable_calls(self, pitch):
        try:
            from ..calls import CallManager
            from ..voice import synth_speech
            self.cm = CallManager(self.e)
            seed = self.rng.randrange(1000)
            self._make_voice = lambda: synth_speech(8.0, 16000, seed=seed, pitch=pitch)
        except Exception as ex:
            print("demo calls off:", repr(ex))

    def _on_call(self):
        c = self.cm.call
        st = c.state if c is not None else "idle"
        if st == self.call_state:
            return
        self.call_state = st
        if st == "incoming":
            if self.rng.random() < 0.85:
                self.later(self.rng.uniform(2.5, 4.5), self._answer_call)
            else:
                self.later(self.rng.uniform(3, 6), self._decline_call)
        elif st == "active":
            if self.voice is None:
                self.voice = self._make_voice()
            self.call_t0 = time.time()
            self.call_fed = self.call_heard = 0
            cid = c.id
            self.later(self.rng.uniform(25, 70), lambda: self._hang_up(cid))
        elif st == "ended":
            self.later(3.0, self.cm.clear)

    def _answer_call(self):
        if self.cm.call is not None and self.cm.call.state == "incoming":
            self.cm.accept()

    def _decline_call(self):
        c = self.cm.call
        if c is not None and c.state == "incoming":
            self.cm.reject()
            cid = self.e.open_direct(c.peer)
            self.later(2.0, lambda: self._send(cid, self.rng.choice(
                ["Can't talk right now, text me? 🙂", "In the middle of a game, call you later ⚔️"])))

    def _hang_up(self, call_id):
        c = self.cm.call
        if c is not None and c.id == call_id and c.state == "active":
            self.cm.hangup()

    def call(self, iid):
        if self.cm is not None:
            return self.cm.start(iid)
        return "no calls"

    def _call_audio(self, now):
        """Talk and listen in real time while a call runs."""
        c = self.cm.call if self.cm is not None else None
        if c is None or c.state != "active":
            return
        due = int((now - self.call_t0) * 16000)
        n = due - self.call_fed
        if n >= 320:
            n -= n % 320
            v = self.voice
            idx = (self.call_fed + np.arange(n)) % v.size
            self.cm.feed_mic(v[idx])
            self.call_fed += n
        while self.call_heard + 320 <= due - 960:  # listen ~60 ms behind
            self.cm.pull(320)
            self.call_heard += 320

    def first(self):
        return self.p["name"].split(" ")[0]

    def _on(self, kind, *args):
        if kind == "call" and self.cm is not None:
            self._on_call()
            return
        if kind != "incoming":
            return
        cid, origin, n = args
        if origin != self.demo.me.iid:
            if self.rng.random() < 0.15:  # bots answer each other now and then
                self.later(self.rng.uniform(2, 6), lambda: self._react(cid, origin, n))
            return
        m = self.e.store.message(cid, origin, n)
        if not m or m["kind"] == "call":
            return
        kind_c = chat_kind(cid)
        if m["kind"] == "poll":
            self.later(self.rng.uniform(1.5, 6), lambda: self._vote(cid, origin, n))
            return
        if kind_c == "direct":
            self._reply_soon(cid, m, 1.0)
        else:
            mentioned = self.e.iid in (m.get("mentions") or []) or self.first().lower() in (m["text"] or "").lower()
            r = self.rng.random()
            if mentioned or r < 0.35:
                self._reply_soon(cid, m, self.rng.uniform(1.0, 3.0))
            elif r < 0.75:
                self.later(self.rng.uniform(0.8, 3.0), lambda: self._react(cid, origin, n))

    def later(self, dt, fn):
        self.todo.append((time.time() + dt, fn))

    def _reply_soon(self, cid, m, delay):
        text = self._answer(m)
        typing_for = min(6.0, 0.8 + 0.06 * len(text))
        self.later(delay, lambda: self.e.set_typing(cid, "typing"))
        self.later(delay + typing_for, lambda: self._send(cid, text, reply=(m["origin"], m["n"])
                                                          if self.rng.random() < 0.3 else None))

    def _send(self, cid, text, reply=None):
        if not self.e.store.chat(cid):
            return
        try:
            self.e.send_text(cid, text, reply=reply)
        except ValueError:
            pass
        self.e.set_typing(cid, "")

    def _react(self, cid, origin, n):
        m = self.e.store.message(cid, origin, n)
        if m and not m["deleted"]:
            emoji = self.rng.choice(REACTS)
            t = (m["text"] or "").strip()
            if t and len(t) <= 4 and not t.isalnum():
                emoji = t  # echo an emoji
            try:
                self.e.react(cid, (origin, n), emoji)
            except ValueError:
                pass

    def _vote(self, cid, origin, n):
        m = self.e.store.message(cid, origin, n)
        if m and m["poll"]:
            k = len(m["poll"].get("o", []))
            if k:
                try:
                    self.e.vote(cid, (origin, n), [self.rng.randrange(k)])
                except ValueError:
                    pass

    def _answer(self, m):
        t = (m["text"] or "").lower()
        me = self.demo.me.profile.get("name", "there").split(" ")[0]
        if m["kind"] == "image":
            return self.rng.choice(["Nice picture! 😍", "Ooh 📸", "Where is that?"])
        if m["kind"] in ("voice",):
            return self.rng.choice(["Haha, love the voice note 😄", "Got it 👍"])
        if m["kind"] == "file":
            return "Thanks for the file 📄"
        if re.search(r"\b(hi|hello|hey|yo|morning|evening)\b", t):
            return self.rng.choice(GREETINGS).format(n=me)
        if re.search(r"\b(ludo|game|play|arena|battle)\b", t):
            return self.rng.choice(GAMES)
        if re.search(r"\b(signal|sinr|radio|antenna|link|mesh|qam|e200)\b", t):
            return self.rng.choice(RADIO)
        if re.search(r"\b(thanks|thank you|thx)\b", t):
            return self.rng.choice(THANKS)
        if t.strip() and all(not c.isalnum() for c in t.strip()):
            return self.rng.choice(["😂", "🔥🔥", "❤️", "🙌"])
        if "?" in t:
            return self.rng.choice(QUESTIONS)
        return self.rng.choice(self.p["style"])

    def tick(self, now):
        self._call_audio(now)
        if self.todo:
            due = [x for x in self.todo if x[0] <= now]
            if due:
                self.todo = [x for x in self.todo if x[0] > now]
                for _, fn in sorted(due, key=lambda x: x[0]):
                    try:
                        fn()
                    except Exception as ex:  # a bot must never stop the app
                        print("demo bot:", repr(ex))
        if now >= self.next_idle:
            self.next_idle = now + self.rng.uniform(40, 110)
            self._idle()

    def _idle(self):
        r = self.rng.random()
        groups = [c["id"] for c in self.e.store.chats() if c["kind"] == "group" and self.e.iid in c["members"]]
        if r < 0.45:
            cid = self.rng.choice([ALL] + groups)
            text = self.rng.choice(STARTERS)
            self.e.set_typing(cid, "typing")
            self.later(1.5 + 0.05 * len(text), lambda: self._send(cid, text))
        elif r < 0.6:
            cid = self.e.open_direct(self.demo.me.iid)
            text = self.rng.choice(["Hey, got a minute?", "Check out my new antenna setup 📡",
                                    "Ludo later? 🎲", "How's your link to me?"])
            self.e.set_typing(cid, "typing")
            self.later(2.0, lambda: self._send(cid, text))
        elif r < 0.7 and groups:
            cid = self.rng.choice(groups)
            try:
                self.e.send_poll(cid, self.rng.choice(["Game tonight?", "Best band for the mesh?",
                                                       "Pizza or noodles?"]),
                                 self.rng.choice([["Ludo 🎲", "Arena ⚔️", "Both!"], ["2.45 GHz", "5.8 GHz", "433 MHz"],
                                                  ["Pizza 🍕", "Noodles 🍜"]]))
            except ValueError:
                pass
        elif r < 0.8:
            cid = self.rng.choice([ALL] + groups)
            data, meta = self.demo.picture(self.rng)
            if data:
                try:
                    self.e.send_file(cid, data, kind="image", name="snapshot.jpg", mime="image/jpeg", meta=meta)
                except ValueError:
                    pass
        elif r < 0.9:
            recent = [m for m in self.e.store.messages(ALL, limit=8) if m["origin"] != self.e.iid]
            if recent:
                m = self.rng.choice(recent)
                self._react(ALL, m["origin"], m["n"])
        else:
            # walk out of range for a while
            st = self.e.station
            self.demo.net.set_radio(st, False)
            self.later(self.rng.uniform(20, 40), lambda: self.demo.net.set_radio(st, True))


class Demo:
    def __init__(self, data_dir, seed=None):
        self.dir = os.path.join(data_dir, "demo")
        os.makedirs(self.dir, exist_ok=True)
        self.rng = random.Random(seed)
        self.net = LoopNet(time.time, seed=self.rng.randrange(1 << 30), latency=0.04, jitter=0.03)
        self.transport = self.net.attach(0)
        self.me = None
        self.bots = []
        for i, p in enumerate(PERSONAS, 1):
            st = Store(os.path.join(self.dir, "bot%d.db" % i))
            e = ChatEngine(st, self.net.attach(i), blob_dir=os.path.join(self.dir, "bot%d-blobs" % i),
                           seed=self.rng.randrange(1 << 30))
            if e.profile.get("name") != p["name"]:
                e.set_profile(name=p["name"], about=p["about"], color=p["color"])
            self.bots.append(Bot(self, e, p, random.Random(self.rng.randrange(1 << 30))))
            self.bots[-1].enable_calls(p.get("pitch", 150.0))
        self._seeded = False
        self._next_radio = 0.0
        self._radio_rng = random.Random(self.rng.randrange(1 << 30))

    def attach_me(self, engine):
        self.me = engine

    def bot_game(self, i, game="arena", cid=None, players=5, start_after=1.5, **opts):
        """Bot i (0..3) hosts a match with the computer in every seat (its own too) and
        posts an invite card in chat cid, so the user can watch it live. Returns the match id."""
        from ..games import protocol
        bot = self.bots[i]
        gm = getattr(bot, "games", None)
        if gm is None:
            gm = bot.games = protocol.GameManager(bot.e, replay_dir=os.path.join(self.dir, "bot%d-replays" % (i + 1)))
        mid = gm.host(game, players=players, **opts)
        for seat in range(len(gm.hosting[mid].seats)):
            gm.set_ai_seat(mid, seat)
        if cid is not None:
            gm.invite(cid, mid)
        bot.later(start_after, lambda: gm.start(mid))
        return mid

    def call_me(self, i=0):
        """Bot i (0..3) calls the user (for screenshots and tests)."""
        return self.bots[i].call(self.me.iid)

    def tick(self):
        now = time.time()
        self.net.pump()
        if now >= self._next_radio and self.me is not None and self.me.connected:
            self._next_radio = now + 0.25
            self._radio(now)
        for b in self.bots:
            b.e.tick()
            b.tick(now)
        if not self._seeded and self.me is not None and self.me.connected:
            self._seeded = True
            self._seed()

    def _radio(self, now):
        """Radio stats like a station's MAC sends them, made up from the links' SINR
        (the demo has no radio)."""
        from ..radio import synth_stats
        sinrs = {st: l.get("sinr") for st, l in self.me.links.items() if l.get("up")}
        if sinrs:
            self.transport.q.append(synth_stats(0, sinrs, self._radio_rng, now))

    def _seed(self):
        """First run: a group with everyone and a few messages, so the demo is not empty."""
        b = self.bots
        if any(c["kind"] == "group" for c in b[0].e.store.chats()):
            return
        me = self.me.iid
        gid = b[0].e.create_group("Radio Club", [x.e.iid for x in b] + [me], icon="📻",
                                  about="Five E200s, one mesh")
        script = [(0.5, 0, gid, "Welcome to the Radio Club 📻"), (2.0, 1, gid, "Finally! 🎉"),
                  (3.5, 2, gid, "Full duplex is working on my side, 23 dB SINR"),
                  (5.0, 3, gid, "Loud and clear 📶"), (6.5, 1, ALL, "Anyone up for an arena battle later? ⚔️"),
                  (8.0, 2, None, "Hi! I'm Mira 👋 Ping me if you want to test the link")]
        for dt, k, cid, text in script:
            bot = b[k]
            if cid is None:
                cid = bot.e.open_direct(me)
            bot.later(dt, (lambda bot=bot, cid=cid, text=text: bot._send(cid, text)))

    def picture(self, rng):
        """A small generated picture (bots share 'photos')."""
        try:
            from PySide6.QtGui import QImage, QPainter, QLinearGradient, QColor, QRadialGradient
            from PySide6.QtCore import Qt, QPointF, QBuffer, QByteArray, QIODevice
        except ImportError:
            return None, None
        w, h = 640, 480
        img = QImage(w, h, QImage.Format_RGB32)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        hue = rng.random()
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor.fromHsvF(hue, 0.7, 0.35))
        g.setColorAt(1, QColor.fromHsvF((hue + 0.3) % 1, 0.8, 0.9))
        p.fillRect(0, 0, w, h, g)
        for _ in range(14):
            x, y, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(20, 140)
            rg = QRadialGradient(QPointF(x, y), r)
            c = QColor.fromHsvF((hue + rng.uniform(-0.2, 0.4)) % 1, 0.6, 1.0, 0.55)
            rg.setColorAt(0, c)
            c2 = QColor(c)
            c2.setAlphaF(0.0)
            rg.setColorAt(1, c2)
            p.setBrush(rg)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x, y), r, r)
        # a little radio mast
        p.setPen(QColor(255, 255, 255, 200))
        cx, base = w * 0.5, h * 0.85
        p.drawLine(cx, base, cx, base - 160)
        for k in range(1, 4):
            rr = 30 * k
            p.drawArc(int(cx - rr), int(base - 160 - rr), int(2 * rr), int(2 * rr), 30 * 16, 120 * 16)
        p.end()

        def enc(im, q):
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            im.save(buf, "JPG", q)
            buf.close()
            return bytes(ba.data())
        th = enc(img.scaled(28, 21, Qt.KeepAspectRatio, Qt.SmoothTransformation), 60)
        return enc(img, 80), {"w": w, "h": h, "th": th}
