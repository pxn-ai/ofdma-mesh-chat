#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Sound packs made at first start (numpy synthesis, written as WAV files), so the
app ships no audio files. Each pack has the same named sounds."""

import os
import wave

import numpy as np

RATE = 44100
NAMES = ["send", "receive", "notify", "react", "typing", "error", "online", "ring", "tap",
         "delete", "voice_start", "voice_stop", "win", "dice", "ringback", "call_connect", "call_end"]
VERSION = 4  # bump to make the files again


def _env(n, attack=0.005, release=None, curve=6.0):
    t = np.arange(n) / RATE
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    dur = n / RATE
    r = np.exp(-curve * t / dur) if release is None else np.clip((dur - t) / release, 0, 1)
    return a * r


def _tone(freqs, dur, kind="sine", glide=0.0, curve=6.0, attack=0.004, partials=None):
    n = int(RATE * dur)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for f in freqs if isinstance(freqs, (list, tuple)) else [freqs]:
        f_t = f * (1 + glide * t / dur)
        ph = 2 * np.pi * np.cumsum(f_t) / RATE
        if kind == "sine":
            w = np.sin(ph)
        elif kind == "square":
            w = np.sign(np.sin(ph)) * 0.5
        elif kind == "tri":
            w = 2 / np.pi * np.arcsin(np.sin(ph))
        elif kind == "bell":
            w = np.zeros(n)
            for k, (m, a, d) in enumerate(partials or [(1, 1, 1), (2.76, 0.5, 1.8), (5.4, 0.25, 3), (8.9, 0.1, 4)]):
                w += a * np.sin(ph * m) * np.exp(-d * curve * t / dur)
        elif kind == "marimba":
            w = np.sin(ph) + 0.3 * np.sin(4 * ph) * np.exp(-30 * t)
        else:
            w = np.sin(ph)
        out += w
    out /= max(1, len(freqs) if isinstance(freqs, (list, tuple)) else 1)
    return out * _env(n, attack, curve=curve)


def _seq(parts, gap=0.0):
    out = []
    for p in parts:
        out.append(p)
        if gap:
            out.append(np.zeros(int(RATE * gap)))
    return np.concatenate(out)


def _noise(dur, curve=30.0, lp=0.2):
    n = int(RATE * dur)
    x = np.random.default_rng(7).standard_normal(n)
    y = np.zeros(n)
    acc = 0.0
    for i in range(n):  # one-pole low-pass
        acc += lp * (x[i] - acc)
        y[i] = acc
    return y / (np.max(np.abs(y)) + 1e-9) * _env(n, 0.001, curve=curve)


def synth(pack, name):
    k = {"Soft": "sine", "Glass": "bell", "Retro": "square", "Wood": "marimba"}.get(pack, "sine")
    c = 6.0 if pack != "Glass" else 3.0
    if name == "send":
        x = _tone(660, 0.12, k, glide=0.6, curve=c)
    elif name == "receive":
        x = _seq([_tone(880, 0.07, k, curve=c), _tone(1320, 0.16, k, curve=c)])
    elif name == "notify":
        x = _seq([_tone(784, 0.1, k, curve=c), _tone(988, 0.1, k, curve=c), _tone(1319, 0.3, k, curve=c)])
    elif name == "react":
        x = _tone(1200, 0.08, k, glide=0.3, curve=c)
    elif name == "typing":
        x = _tone(2400, 0.02, "sine", curve=40) * 0.4
    elif name == "error":
        x = _seq([_tone(220, 0.12, "tri", curve=4), _tone(180, 0.18, "tri", curve=4)])
    elif name == "online":
        x = _seq([_tone(523, 0.08, k, curve=c), _tone(784, 0.14, k, curve=c)])
    elif name == "ring":
        # incoming call: a bright little tune in the pack's voice, then a pause (loops)
        notes = [1319, 1568, 2093, 1568, 1319, 1568, 2093, 2637]
        tune = _seq([_tone(f, 0.13, k, curve=max(2.5, c)) for f in notes])
        x = np.concatenate([tune, np.zeros(int(RATE * 0.25)), tune * 0.8, np.zeros(int(RATE * 1.2))])
    elif name == "ringback":
        # the other side is ringing: a soft dual tone, 1 s on, 3 s off (loops)
        on = _tone([425, 450], 1.0, "sine", curve=0.4, attack=0.03)
        x = np.concatenate([on * 0.6, np.zeros(int(RATE * 3.0))])
    elif name == "call_connect":
        x = _seq([_tone(660, 0.07, k, curve=c), _tone(990, 0.12, k, curve=c)])
    elif name == "call_end":
        x = _seq([_tone(784, 0.1, k, curve=c), _tone(622, 0.1, k, curve=c), _tone(466, 0.22, k, curve=c)])
    elif name == "tap":
        x = _tone(1800, 0.025, "sine", curve=30) * 0.5
    elif name == "delete":
        x = _tone(500, 0.18, k, glide=-0.6, curve=c)
    elif name == "voice_start":
        x = _tone(880, 0.09, k, glide=0.4, curve=c)
    elif name == "voice_stop":
        x = _tone(990, 0.09, k, glide=-0.4, curve=c)
    elif name == "win":
        x = _seq([_tone(f, 0.11, k, curve=c) for f in (523, 659, 784, 1047)] + [_tone([1047, 1319], 0.5, k, curve=3)])
    elif name == "dice":
        x = _seq([_noise(0.05, 40, 0.5) * 0.6 for _ in range(4)], gap=0.03)
    else:
        x = _tone(440, 0.1)
    peak = np.max(np.abs(x)) + 1e-9
    return (x / peak * 0.8 * 32767).astype(np.int16)


def ensure(base_dir):
    """Write every pack once; returns {pack: {name: path}}."""
    out = {}
    for pack in ("Soft", "Glass", "Retro", "Wood"):
        d = os.path.join(base_dir, "sounds", "v%d" % VERSION, pack)
        os.makedirs(d, exist_ok=True)
        out[pack] = {}
        for name in NAMES:
            p = os.path.join(d, name + ".wav")
            if not os.path.exists(p):
                pcm = synth(pack, name)
                tmp = p + ".tmp"
                with wave.open(tmp, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(pcm.tobytes())
                os.replace(tmp, p)
            out[pack][name] = p
    return out
