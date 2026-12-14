#!/usr/bin/env python3
"""Voice calls between chat engines over the stand-in network (simulated clock):
signalling (answer, decline, busy, missed, both calling at once, lost), audio
through the jitter buffer with jitter and frame loss, Opus and mu-law, and the
call log in the direct chat.

    python3 tests/test_calls.py
"""

import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from harness import Sim  # noqa: E402
from ofdma_chat import calls, opus, voice  # noqa: E402
from ofdma_chat.engine import direct_id  # noqa: E402


class CallSim(Sim):
    """Engines with call managers; every step feeds 20 ms of each talker's voice
    and plays 20 ms of what each one hears (dt must be 20 ms)."""

    def __init__(self, n=3, voices=True, **kw):
        super().__init__(n=n, dt=0.02, **kw)
        self.cm = [calls.CallManager(e) for e in self.engines]
        self.voice = [voice.synth_speech(12.0, calls.RATE, seed=10 + i) for i in range(n)] if voices else None
        self.pos = [0] * n
        self.heard = [[] for _ in range(n)]
        self.sent = [[] for _ in range(n)]

    def step(self):
        super().step()
        for i, cm in enumerate(self.cm):
            c = cm.call
            if c is not None and c.state == "active":
                if self.voice is not None:
                    v = self.voice[i]
                    frame = v[np.arange(self.pos[i], self.pos[i] + calls.FRAME) % v.size]
                    self.pos[i] += calls.FRAME
                    self.sent[i].append(frame)
                    cm.feed_mic(frame)
                self.heard[i].append(cm.pull(calls.FRAME))

    def state(self, i):
        c = self.cm[i].call
        return c.state if c is not None else "idle"


class CallTest(unittest.TestCase):
    def setUp(self):
        self.s = None

    def tearDown(self):
        if self.s is not None:
            self.s.close()

    def meet(self, s):
        self.assertTrue(s.run_until(lambda: all(e.is_present(o.iid) for e in s.engines for o in s.engines
                                                 if o is not e), 20))

    def call_and_answer(self, s, a=0, b=1, ring=1.0):
        self.assertEqual(s.cm[a].start(s.iid(b)), "")
        self.assertTrue(s.run_until(lambda: s.state(b) == "incoming" and s.state(a) == "ringing", 5))
        s.run(ring)
        s.cm[b].accept()
        self.assertTrue(s.run_until(lambda: s.state(a) == "active", 3))

    def test_answered_call_carries_voice(self):
        self.s = s = CallSim(n=2)
        self.meet(s)
        self.call_and_answer(s)
        s.run(8.0)
        for me, other in ((0, 1), (1, 0)):
            # what `me` heard is `other`'s voice, delayed by the network and jitter buffer
            sent = np.concatenate(s.sent[other])
            heard = np.concatenate(s.heard[me])[-sent.size:]
            c, lag = voice.match(sent[:-8000], heard, 8000)
            c = voice.match_windows(sent, heard, lag)
            info = s.cm[me].info()
            self.assertGreater(c, 0.9, "station %d hears station %d poorly (corr %.2f)" % (me, other, c))
            self.assertLess(lag / 16.0, 250, "mouth to ear %.0f ms" % (lag / 16.0))
            self.assertLess(info["loss"], 1.0)
            self.assertGreater(info["rtt"], 50)
            self.assertLess(info["rtt"], 250)
        s.cm[0].hangup()
        self.assertTrue(s.run_until(lambda: s.state(1) == "ended", 3))
        self.assertEqual(s.cm[0].call.reason, "ended")
        self.assertEqual(s.cm[1].call.reason, "ended")
        # the caller logs the call in the direct chat, and the callee gets it too
        cid = direct_id(s.iid(0), s.iid(1))
        self.assertTrue(s.run_until(lambda: any(m["kind"] == "call" for m in s.engines[1].store.messages(cid)), 5))
        m = [m for m in s.engines[1].store.messages(cid) if m["kind"] == "call"][-1]
        self.assertEqual(m["att"]["call"], "answered")
        self.assertGreater(m["att"]["du"], 7.0)

    def test_loss_and_jitter(self):
        self.s = s = CallSim(n=2, seed=3)
        s.net.jitter = 0.06
        self.meet(s)
        self.call_and_answer(s)
        s.net.set_loss(0, 1, 0.1)
        s.net.set_loss(1, 0, 0.1)
        s.run(10.0)
        info = s.cm[1].info()
        st = s.cm[1].jb.stats
        self.assertGreater(info["loss"], 3.0)
        self.assertLess(info["loss"], 20.0)
        self.assertGreater(st["fec"], 0, "no lost frame was recovered from FEC")
        self.assertGreater(info["jitter"], 5)
        self.assertGreaterEqual(info["delay"], 60)
        sent = np.concatenate(s.sent[0])
        heard = np.concatenate(s.heard[1])[-sent.size:]
        c, lag = voice.match(sent[:-10000], heard, 10000)
        c = voice.match_windows(sent, heard, lag)  # follows the lag when the buffer stretches
        self.assertGreater(c, 0.85, "speech through 10%% loss and 60 ms jitter: corr %.2f" % c)

    def test_declined_busy_missed(self):
        self.s = s = CallSim(n=3, voices=False)
        self.meet(s)
        # declined
        s.cm[0].start(s.iid(1))
        self.assertTrue(s.run_until(lambda: s.state(1) == "incoming", 3))
        s.cm[1].reject()
        self.assertTrue(s.run_until(lambda: s.state(0) == "ended", 3))
        self.assertEqual(s.cm[0].call.reason, "declined")
        # busy: 1 is talking to 0 when 2 calls
        self.call_and_answer(s, 0, 1)
        self.assertEqual(s.cm[2].start(s.iid(1)), "")
        self.assertTrue(s.run_until(lambda: s.state(2) == "ended", 3))
        self.assertEqual(s.cm[2].call.reason, "busy")
        self.assertEqual(s.state(1), "active")
        s.cm[1].hangup()
        s.run(1.0)
        # missed: nobody answers
        s.cm[2].start(s.iid(0))
        self.assertTrue(s.run_until(lambda: s.state(0) == "incoming", 3))
        self.assertTrue(s.run_until(lambda: s.state(2) == "ended", calls.RING_TIMEOUT + 5))
        self.assertEqual(s.cm[2].call.reason, "no answer")
        self.assertTrue(s.run_until(lambda: s.state(0) == "ended", 3))
        self.assertEqual(s.cm[0].call.reason, "missed")
        cid = direct_id(s.iid(0), s.iid(2))
        self.assertTrue(s.run_until(lambda: any(m["kind"] == "call" for m in s.engines[0].store.messages(cid)), 5))
        # cancelled before the answer
        s.cm[1].clear()
        s.cm[1].start(s.iid(0))
        self.assertTrue(s.run_until(lambda: s.state(0) == "incoming", 3))
        s.cm[1].hangup()
        self.assertTrue(s.run_until(lambda: s.state(0) == "ended", 3))
        self.assertEqual(s.cm[0].call.reason, "missed")

    def test_both_call_at_once(self):
        self.s = s = CallSim(n=2)
        self.meet(s)
        s.cm[0].start(s.iid(1))
        s.cm[1].start(s.iid(0))
        self.assertTrue(s.run_until(lambda: s.state(0) == "active" and s.state(1) == "active", 3))
        self.assertEqual(s.cm[0].call.id, s.cm[1].call.id)
        s.run(2.0)
        self.assertGreater(s.cm[0].jb.stats["played"], 50)
        self.assertGreater(s.cm[1].jb.stats["played"], 50)

    def test_lost_and_unreachable(self):
        self.s = s = CallSim(n=2)
        self.meet(s)
        self.call_and_answer(s)
        s.run(1.0)
        s.net.set_radio(1, False)
        self.assertTrue(s.run_until(lambda: s.state(0) == "ended" and s.state(1) == "ended",
                                    calls.MEDIA_TIMEOUT + 3))
        self.assertEqual(s.cm[0].call.reason, "lost")
        self.assertEqual(s.cm[1].call.reason, "lost")
        # a station that is gone cannot be called
        s.run(12.0)
        self.assertIn("not in range", s.cm[0].start(s.iid(1)))

    def test_mulaw_without_opus(self):
        self.s = s = CallSim(n=2)
        s.cm[1].codecs = ["pcmu"]
        self.meet(s)
        self.call_and_answer(s)
        self.assertEqual(s.cm[0].call.codec, "pcmu")
        s.run(4.0)
        sent = opus.resample(opus.resample(np.concatenate(s.sent[0]), 16000, 8000), 8000, 16000)
        heard = np.concatenate(s.heard[1])[-sent.size:]
        c, _ = voice.match(sent[:-8000], heard, 8000)
        self.assertGreater(c, 0.8)

    def test_match_measure(self):
        """The quality measure finds a voice's narrow correlation peak at any delay,
        and follows the lag across a stretched and a dropped frame."""
        x = voice.synth_speech(6.0, calls.RATE, seed=5, pitch=130)
        for delay in (1607, 3333, 4091):
            y = np.concatenate([np.zeros(delay, np.int16), x])
            c, lag = voice.match(x, y, 8000)
            self.assertEqual(lag, delay)
            self.assertGreater(c, 0.999)
        y = np.concatenate([np.zeros(1607, np.int16), x])
        y = np.concatenate([y[:48000], y[47680:48000], y[48000:80000], y[80320:]])
        c, lag = voice.match(x, y, 8000)
        self.assertGreater(voice.match_windows(x, y, lag), 0.95)

    def test_jitter_buffer_alone(self):
        jb = calls.JitterBuffer()
        rng = np.random.default_rng(1)
        t = 0.0
        arrivals = []
        for seq in range(500):
            if rng.random() < 0.05:
                continue
            arrivals.append((seq * 20 + 30 + rng.uniform(0, 40), seq))
        arrivals.sort()
        out = []
        k = 0
        for step in range(560):
            t = step * 20.0
            while k < len(arrivals) and arrivals[k][0] <= t:
                jb.put(arrivals[k][1] & 0xFFFF, b"x", arrivals[k][0])
                k += 1
            out.append(jb.pull(t)[0])
        self.assertGreater(out.count("pkt"), 440)
        self.assertLess(jb.stats["late"], 10)
        self.assertTrue(2 <= jb.target <= 6, jb.target)
        # a 200 ms stall: the buffer stretches, then sheds the extra delay within about 3 s
        jb3 = calls.JitterBuffer()
        depth = []
        for step in range(400):
            t = step * 20.0
            for seq in range(400):
                # frames 100..109 are held up and come in one burst with frame 110
                a = 100 * 20.0 + 225.0 if 100 <= seq < 110 else seq * 20.0 + 25.0
                if t - 20.0 < a <= t:
                    jb3.put(seq, b"z", a)
            jb3.pull(t)
            depth.append(jb3.depth())
        self.assertGreaterEqual(jb3.stats["stretched"], 8)
        burst = next(i for i, d in enumerate(depth) if d >= 8)
        self.assertLessEqual(max(depth[burst + 150:]), jb3.target + 2, depth[burst:burst + 200])
        # sequence numbers wrap around
        jb2 = calls.JitterBuffer()
        for i, seq in enumerate(range(65530, 65545)):
            jb2.put(seq & 0xFFFF, b"y", i * 20.0)
        got = [jb2.pull(300 + i * 20.0)[0] for i in range(15)]
        self.assertEqual(got.count("pkt"), 15, got)


if __name__ == "__main__":
    unittest.main()
