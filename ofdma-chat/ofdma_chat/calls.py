#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Voice calls between two stations over the mesh, without Qt.

Signalling is records on the chat port (reliable through the MAC's ARQ):

    {"k": "call", "op": "inv", "id": call id, "i": caller, "to": callee, "co": [codecs]}
    "ring" (the callee's app is ringing), "acc" (answered, "co": codec), "rej"
    ("why": "declined" or "busy"), "end" ("why": "hangup", "cancel", "lost", "noanswer")

Audio is one 20 ms frame per packet on the voice port, unreliable with a 150 ms
lifetime (a late frame is worth nothing): Opus at 10-24 kbit/s with in-band FEC
when frames get lost, or G.711 mu-law without libopus. Every 25th packet carries a
receiver report (loss, jitter, echo for the round trip time).

The receiving side plays through an adaptive jitter buffer: it waits until about
2.5 times the measured jitter is buffered (40-300 ms), conceals a lost frame (Opus
PLC, or the next packet's FEC copy), stretches with concealment when it runs dry
and drops a frame when it has more than it needs for a while.

Both people's audio runs at 16 kHz mono int16: feed_mic() takes microphone audio,
pull() gives speaker audio, 20 ms at a time. The caller adds the call (answered,
missed, declined; how long) to the direct chat when it ends.
"""

import collections
import random
import struct

import numpy as np

from . import opus

RATE = 16000
FRAME = RATE // 50  # 20 ms
FRAME_MS = 20
VERSION = 0x40  # top two bits of the first byte
F_REPORT, F_MUTED = 0x01, 0x02
CODECS = {"opus": 0, "pcmu": 1}
CODEC_NAMES = {v: k for k, v in CODECS.items()}
LIFETIME = 0.15
RING_TIMEOUT = 45.0  # unanswered after this long: missed
REACH_TIMEOUT = 6.0  # the callee's app did not answer the invite: unreachable
MEDIA_TIMEOUT = 6.0  # nothing heard from the other side this long: the call is lost
REPORT_EVERY = 25  # packets


def _u16(x):
    return x & 0xFFFF


def _unwrap(seq, ref):
    """The full sequence number closest to ref whose low 16 bits are seq."""
    d = (seq - (ref & 0xFFFF) + 0x8000) % 0x10000 - 0x8000
    return ref + d


class JitterBuffer:
    """Frames by sequence number in, one action per 20 ms out:
    ("pkt", payload), ("fec", payload of the next frame), ("plc", None) or ("idle", None)."""

    def __init__(self, min_frames=2, max_frames=15):
        self.min_frames = min_frames
        self.max_frames = max_frames
        self.frames = {}
        self.next = None  # sequence number to play next
        self.top = None  # highest sequence number seen
        self.started = False
        self.target = 3
        self.jitter_ms = 0.0
        self._last = None  # (arrival ms, seq)
        self._first_arrival = 0.0
        self._deep = 0
        self.stats = collections.Counter()
        self.window = collections.deque(maxlen=250)  # 1 = played a real frame, 0 = concealed (5 s)

    def put(self, seq16, payload, arrival_ms):
        seq = seq16 if self.top is None else _unwrap(seq16, self.top)
        self.stats["received"] += 1
        if self._last is not None:
            a0, s0 = self._last
            d = (arrival_ms - a0) - (seq - s0) * FRAME_MS
            self.jitter_ms += (abs(d) - self.jitter_ms) / 16.0
        if self._last is None or seq > self._last[1]:
            self._last = (arrival_ms, seq)
        self.target = int(min(self.max_frames, max(self.min_frames, np.ceil((2.5 * self.jitter_ms + 15) / FRAME_MS))))
        if self.top is None or seq > self.top:
            self.top = seq
        if self.next is None:
            self.next = seq
            self._first_arrival = arrival_ms
        if seq < self.next:
            self.stats["late"] += 1
            return
        if seq in self.frames:
            self.stats["duplicate"] += 1
            return
        self.frames[seq] = payload
        # far too much queued (a burst after an outage): keep the newest target frames
        if self.top - self.next + 1 > self.max_frames + 10:
            new_next = self.top - self.target + 1
            for s in [s for s in self.frames if s < new_next]:
                del self.frames[s]
            self.stats["flushed"] += new_next - self.next
            self.next = new_next

    def depth(self):
        """Frames buffered from the next one to play up to the newest."""
        if self.next is None or self.top is None or self.top < self.next:
            return 0
        return self.top - self.next + 1

    def pull(self, now_ms):
        if self.next is None:
            return "idle", None
        if not self.started:
            if self.depth() >= self.target or now_ms - self._first_arrival >= self.target * FRAME_MS + 40:
                self.started = True
            else:
                return "idle", None
        # more buffered than needed (a stall made it stretch): drop frames to cut the
        # delay again, one per second when it is a little too deep, up to one per
        # 120 ms when it is far too deep (200 ms extra is gone in about 3 s)
        extra = self.depth() - self.target
        if extra > 2:
            self._deep += 1
            if self._deep >= max(6, 100 // extra) and self.next in self.frames:
                self.frames.pop(self.next, None)
                self.next += 1
                self._deep = 0
                self.stats["dropped"] += 1
        else:
            self._deep = 0
        p = self.frames.pop(self.next, None)
        if p is not None:
            self.next += 1
            self.stats["played"] += 1
            self.window.append(1)
            return "pkt", p
        if self.top is not None and self.top > self.next:
            # the frame is missing but later ones are here: it was lost
            self.next += 1
            self.stats["lost"] += 1
            self.window.append(0)
            nxt = self.frames.get(self.next)
            if nxt is not None:
                self.stats["fec"] += 1
                return "fec", nxt
            return "plc", None
        # nothing here yet: conceal and wait for it (the delay grows by a frame)
        self.stats["stretched"] += 1
        return "plc", None

    def loss(self):
        """Share of frames concealed over the last 5 s."""
        return 1.0 - sum(self.window) / float(len(self.window)) if self.window else 0.0


class Call:
    def __init__(self, cid, peer, station, outgoing, now):
        self.id = cid  # call id (16 bits)
        self.peer = peer  # the other side's install id
        self.station = station
        self.outgoing = outgoing
        self.state = "calling" if outgoing else "incoming"
        self.created = now
        self.answered = None
        self.ended = None
        self.reason = ""
        self.codec = "opus"
        self.muted = False
        self.last_heard = now
        self.ringing_since = None


class CallManager:
    """One per chat engine (engine.calls). Listeners of the engine get ("call",)
    notifications whenever the state changes."""

    def __init__(self, engine, rate=RATE):
        self.e = engine
        self.call = None
        # call ids and first sequence numbers; from the engine's generator, so a
        # simulation with a seeded engine plays out the same every time
        self.rng = random.Random(engine.rng.getrandbits(64) if hasattr(engine, "rng") else None)
        self.codecs = ["opus", "pcmu"] if opus.available() else ["pcmu"]
        self.enc = None
        self.dec = None
        self.jb = None
        self.mic_buf = np.zeros(0, np.int16)
        self.seq = 0
        self.sent_at = {}  # seq -> send time (ms), for the round trip
        self.last_rx_seq = None
        self.last_rx_at = 0.0
        self.peer_report = {}
        self.rtt_ms = None
        self.bitrate = 0
        self.level_in = 0.0
        self.level_out = 0.0
        self.history = []  # ended calls (for tests)
        self._next_check = 0.0
        self._up = opus.StreamResampler(8000, RATE)
        self._down = opus.StreamResampler(RATE, 8000)
        engine.calls = self

    # ------------------------------------------------------------------ helpers
    def now(self):
        return self.e.clock()

    def _ms(self):
        return self.now() * 1000.0

    def _notify(self):
        self.e._notify("call")

    def _signal(self, op, **f):
        c = self.call
        if c is None:
            return
        rec = {"k": "call", "op": op, "id": c.id, "i": self.e.iid}
        rec.update(f)
        self.e._send_records([c.station], [rec])

    def _reply(self, station, cid, op, **f):
        rec = {"k": "call", "op": op, "id": cid, "i": self.e.iid}
        rec.update(f)
        self.e._send_records([station], [rec])

    def busy(self):
        return self.call is not None and self.call.state in ("calling", "ringing", "incoming", "active")

    # ------------------------------------------------------------------ actions
    def start(self, peer):
        """Call another install id. Returns "" or why it cannot."""
        peer = int(peer)
        if self.busy():
            return "Already in a call"
        if peer == self.e.iid:
            return "That is you"
        st = self.e.station_of.get(peer)
        if st is None or not self.e.is_present(peer) or not self.e.connected:
            return "%s is not in range right now" % self.e.name_of(peer)
        self.call = Call(self.rng.randrange(1, 0xFFFF), peer, st, True, self.now())
        self._signal("inv", to=peer, co=self.codecs)
        self._notify()
        return ""

    def accept(self):
        c = self.call
        if c is None or c.state != "incoming":
            return
        c.state = "active"
        c.answered = self.now()
        c.last_heard = self.now()
        self._signal("acc", co=c.codec)
        self._start_media()
        self._notify()

    def reject(self):
        c = self.call
        if c is None or c.state != "incoming":
            return
        self._signal("rej", why="declined")
        self._finish("declined")

    def hangup(self):
        c = self.call
        if c is None or c.state == "ended":
            return
        if c.state == "incoming":
            return self.reject()
        self._signal("end", why="cancel" if c.state in ("calling", "ringing") else "hangup")
        self._finish("cancelled" if c.state in ("calling", "ringing") else "ended")

    def set_muted(self, on):
        if self.call is not None:
            self.call.muted = bool(on)
            self._notify()

    # ------------------------------------------------------------------ signalling in
    def on_signal(self, r, src):
        op, cid, who = r.get("op"), int(r.get("id", 0)), int(r.get("i", 0))
        c = self.call
        if op == "inv":
            if int(r.get("to", self.e.iid)) != self.e.iid:
                return
            if c is not None and c.peer == who and c.id == cid and c.state != "ended":
                self._reply(src, cid, "ring" if c.state == "incoming" else "acc", co=c.codec)
                return
            glare = False
            if c is not None and c.state in ("calling", "ringing") and c.peer == who:
                # both called each other at once: the call of the lower install id wins,
                # and the other side answers it at once (it wanted to talk anyway)
                if self.e.iid < who:
                    return
                self.call = None
                c = None
                glare = True
            if self.busy():
                self._reply(src, cid, "rej", why="busy")
                return
            offered = [x for x in (r.get("co") or ["pcmu"]) if x in self.codecs]
            if not offered:
                self._reply(src, cid, "rej", why="codec")
                return
            self.call = Call(cid, who, src, False, self.now())
            self.call.codec = offered[0]
            self.call.ringing_since = self.now()
            if glare:
                self.accept()
                return
            self._reply(src, cid, "ring")
            self._notify()
            return
        if c is None or c.id != cid or c.peer != who or c.state == "ended":
            return
        c.last_heard = self.now()
        if op == "ring" and c.state == "calling":
            c.state = "ringing"
            c.ringing_since = self.now()
            self._notify()
        elif op == "acc" and c.state in ("calling", "ringing"):
            codec = r.get("co", "opus")
            c.codec = codec if codec in self.codecs else self.codecs[-1]
            c.state = "active"
            c.answered = self.now()
            self._start_media()
            self._notify()
        elif op == "rej":
            why = r.get("why", "declined")
            self._finish("busy" if why == "busy" else "declined")
        elif op == "end":
            why = r.get("why", "hangup")
            if c.state == "incoming":  # it stopped ringing before we answered
                self._finish("missed")
            else:
                self._finish("lost" if why == "lost" else "ended")

    # ------------------------------------------------------------------ media
    def _start_media(self):
        c = self.call
        self.jb = JitterBuffer()
        self.mic_buf = np.zeros(0, np.int16)
        self.seq = self.rng.randrange(0, 0xFFFF)
        self.sent_at = {}
        self.last_rx_seq = None
        self.peer_report = {}
        self.rtt_ms = None
        self._up = opus.StreamResampler(8000, RATE)
        self._down = opus.StreamResampler(RATE, 8000)
        if c.codec == "opus":
            self.enc = opus.Encoder(RATE, bitrate=16000, fec=True, loss_percent=5)
            self.dec = opus.Decoder(RATE)
            self.bitrate = 16000
        else:
            self.enc = self.dec = None
            self.bitrate = 64000
        self._adapt()

    def _adapt(self):
        """Bitrate from the link's modulation (MCS), FEC from the loss the other side sees."""
        c = self.call
        if c is None or self.enc is None:
            return
        link = self.e.links.get(c.station) or {}
        mcs = link.get("mcs_out", link.get("mcs"))
        if mcs is None:
            want = 16000
        else:
            want = 10000 if mcs <= 2 else 16000 if mcs <= 8 else 24000
        if want != self.bitrate:
            self.enc.set_bitrate(want)
            self.bitrate = want
        loss = self.peer_report.get("loss", 0)
        self.enc.ctl(opus.OPUS_SET_PACKET_LOSS_PERC, int(min(30, max(5, loss))))

    def feed_mic(self, pcm):
        """Microphone audio (int16 at 16 kHz), any length; sends whole 20 ms frames."""
        c = self.call
        if c is None or c.state != "active":
            return
        a = np.asarray(pcm, dtype=np.int16)
        self.mic_buf = np.concatenate([self.mic_buf, a]) if self.mic_buf.size else a.copy()
        while self.mic_buf.size >= FRAME:
            frame, self.mic_buf = self.mic_buf[:FRAME], self.mic_buf[FRAME:]
            self._send_frame(frame)

    def _send_frame(self, frame):
        c = self.call
        if c.muted:
            frame = np.zeros(FRAME, np.int16)
            self.level_out = 0.0
        else:
            from .voice import level_of
            self.level_out = level_of(frame)
        if c.codec == "opus":
            payload = self.enc.encode(frame)
        else:
            payload = opus.ulaw_encode(self._down.process(frame)).tobytes()
        flags = (F_MUTED if c.muted else 0)
        report = b""
        if self.seq % REPORT_EVERY == 0 and self.jb is not None:
            flags |= F_REPORT
            echo = self.last_rx_seq if self.last_rx_seq is not None else 0
            hold = int(min(65535, self._ms() - self.last_rx_at)) if self.last_rx_seq is not None else 65535
            report = struct.pack("<BBHH", int(round(100 * self.jb.loss())), int(min(255, self.jb.jitter_ms)),
                                 _u16(echo), hold)
        hdr = struct.pack("<BBHH", VERSION | flags, CODECS.get(c.codec, 0), c.id, _u16(self.seq))
        self.sent_at[_u16(self.seq)] = self._ms()
        if len(self.sent_at) > 200:
            for k in list(self.sent_at)[:100]:
                del self.sent_at[k]
        self.seq += 1
        self.e.tr.send(c.station, hdr + report + payload, port=4, reliable=False, lifetime=LIFETIME)
        self.e.stats["voice_out"] += 1

    def on_media(self, src, data):
        c = self.call
        if c is None or c.state != "active" or src != c.station or len(data) < 6:
            return
        flags, codec, cid, seq = struct.unpack_from("<BBHH", data)
        if flags & 0xC0 != VERSION or cid != c.id:
            return
        pos = 6
        now = self._ms()
        if flags & F_REPORT and len(data) >= pos + 6:
            loss, jit, echo, hold = struct.unpack_from("<BBHH", data, pos)
            pos += 6
            self.peer_report = {"loss": loss, "jitter": jit}
            t = self.sent_at.get(echo)
            if t is not None and hold != 65535:
                rtt = now - t - hold
                if 0 <= rtt < 5000:
                    self.rtt_ms = rtt if self.rtt_ms is None else 0.8 * self.rtt_ms + 0.2 * rtt
        c.last_heard = self.now()
        self.last_rx_seq = seq
        self.last_rx_at = now
        self.jb.put(seq, (codec, bytes(data[pos:])), now)
        self.e.stats["voice_in"] += 1

    def pull(self, n=FRAME):
        """Speaker audio: n int16 samples at 16 kHz (whole 20 ms frames are decoded)."""
        out = []
        have = 0
        while have < n:
            pcm = self._next_frame()
            out.append(pcm)
            have += pcm.size
        a = np.concatenate(out)
        if a.size > n:  # n is not a multiple of 20 ms: keep the rest for next time
            self._spill = a[n:]
            a = a[:n]
        return a

    _spill = np.zeros(0, np.int16)

    def _next_frame(self):
        if self._spill.size:
            s, self._spill = self._spill, np.zeros(0, np.int16)
            return s
        c = self.call
        if c is None or c.state != "active" or self.jb is None:
            self.level_in = 0.0
            return np.zeros(FRAME, np.int16)
        what, p = self.jb.pull(self._ms())
        if what == "idle":
            self.level_in = 0.0
            return np.zeros(FRAME, np.int16)
        try:
            if self.dec is not None:
                if what == "pkt":
                    pcm = self.dec.decode(p[1])
                elif what == "fec":
                    pcm = self.dec.decode(p[1], fec=True, samples=FRAME)
                else:
                    pcm = self.dec.decode(None, samples=FRAME)
            else:
                pcm = (self._up.process(opus.ulaw_decode(p[1])) if what == "pkt"
                       else np.zeros(FRAME, np.int16))
        except opus.OpusError:
            pcm = np.zeros(FRAME, np.int16)
        if pcm.size != FRAME:
            pcm = np.resize(pcm, FRAME) if pcm.size else np.zeros(FRAME, np.int16)
        from .voice import level_of
        self.level_in = level_of(pcm)
        return pcm

    # ------------------------------------------------------------------ time
    def tick(self):
        c = self.call
        if c is None:
            return
        now = self.now()
        if c.state == "ended":
            return
        if c.state == "calling" and now - c.created > REACH_TIMEOUT:
            self._signal("end", why="cancel")
            self._finish("unreachable")
        elif c.state == "ringing" and now - (c.ringing_since or c.created) > RING_TIMEOUT:
            self._signal("end", why="noanswer")
            self._finish("no answer")
        elif c.state == "incoming" and now - (c.ringing_since or c.created) > RING_TIMEOUT + 5:
            self._finish("missed")
        elif c.state == "active":
            if now - c.last_heard > MEDIA_TIMEOUT:
                self._signal("end", why="lost")
                self._finish("lost")
            elif now >= self._next_check:
                self._next_check = now + 2.0
                self._adapt()

    def _finish(self, reason):
        c = self.call
        if c is None:
            return
        c.state = "ended"
        c.reason = reason
        c.ended = self.now()
        self.enc = self.dec = None
        self.history.append(c)
        if c.outgoing:
            self._log_call(c)
        self._notify()

    def _log_call(self, c):
        """The caller puts the call in the direct chat, so both see it there."""
        from .engine import direct_id
        st = {"ended": "answered", "lost": "answered", "declined": "declined", "busy": "busy",
              "no answer": "missed", "cancelled": "cancelled", "unreachable": "unreachable"}.get(c.reason, c.reason)
        du = round(c.ended - c.answered, 1) if c.answered else 0
        try:
            cid = direct_id(self.e.iid, c.peer)
            self.e.open_direct(c.peer)
            self.e._event(cid, "msg", {"kind": "call", "x": "", "cl": {"st": st, "du": du}})
        except Exception as ex:  # never let the call log break a call
            self.e.log("call log failed: %r" % (ex,))

    def clear(self):
        """Forget an ended call (the UI has shown it)."""
        if self.call is not None and self.call.state == "ended":
            self.call = None
            self._notify()

    def info(self):
        """What the UI shows."""
        c = self.call
        if c is None:
            return {"state": "idle"}
        now = self.now()
        jb = self.jb
        return {"state": c.state, "peer": c.peer, "outgoing": c.outgoing, "reason": c.reason,
                "seconds": (now if c.ended is None else c.ended) - c.answered if c.answered else 0.0,
                "muted": c.muted, "codec": c.codec, "kbps": self.bitrate // 1000,
                "loss": round(100 * jb.loss(), 1) if jb else 0.0,
                "jitter": round(jb.jitter_ms, 1) if jb else 0.0,
                "delay": (jb.target * FRAME_MS if jb else 0), "rtt": round(self.rtt_ms or 0.0),
                "peerLoss": self.peer_report.get("loss", 0), "levelIn": self.level_in,
                "levelOut": self.level_out}
