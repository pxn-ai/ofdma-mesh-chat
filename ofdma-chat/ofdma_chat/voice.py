#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Voice notes without Qt: turning recorded PCM into a note file with its waveform,
and a voice-like test signal for the fake microphone and the tests."""

import numpy as np

from . import opus

NOTE_RATE = 16000  # Opus wideband: speech sounds natural at 16 kbit/s
NOTE_BITRATE = 16000
FALLBACK_RATE = 8000  # mu-law WAV when libopus is missing (64 kbit/s)
NOTE_MAX_SECONDS = 600
WAVE_BARS = 48
LEVEL_FLOOR_DB = -50.0
LEVEL_TOP_DB = -8.0


def level_of(pcm):
    """Loudness of a chunk of int16 PCM, 0..1 (log scale, -50..-8 dBFS)."""
    x = np.asarray(pcm, dtype=np.float32)
    if x.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(x * x))) / 32768.0
    db = 20 * np.log10(max(rms, 1e-6))
    return float(min(1.0, max(0.0, (db - LEVEL_FLOOR_DB) / (LEVEL_TOP_DB - LEVEL_FLOOR_DB))))


def waveform(pcm, bars=WAVE_BARS):
    """Bar heights 3..30 for the note's waveform, as stored in the attachment ("wv")."""
    x = np.asarray(pcm, dtype=np.int16)
    if x.size == 0:
        return [3] * bars
    edges = np.linspace(0, x.size, bars + 1).astype(int)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        out.append(int(round(3 + 27 * level_of(x[a:max(b, a + 1)]))))
    return out


def encode_note(pcm, rate):
    """(file bytes, mime, file name, seconds, waveform) of a voice note recorded as int16
    PCM at `rate`: Ogg Opus, or mu-law WAV without libopus."""
    pcm = np.asarray(pcm, dtype=np.int16)
    seconds = round(pcm.size / float(rate), 2)
    wv = waveform(pcm)
    if opus.available():
        x = opus.resample(pcm, rate, NOTE_RATE)
        enc = opus.Encoder(NOTE_RATE, bitrate=NOTE_BITRATE)
        n = enc.frame
        # the encoder delays its output by its lookahead: feed that much silence after the
        # note so the decoder gets every sample (the file's pre-skip drops the leading delay)
        total = x.size + enc.lookahead
        x = np.concatenate([x, np.zeros(total + (-total) % n - x.size, np.int16)])
        packets = [enc.encode(x[i:i + n]) for i in range(0, x.size, n)]
        data = opus.ogg_opus_file(packets, NOTE_RATE, enc.lookahead, int(round(seconds * NOTE_RATE)))
        enc.close()
        return data, "audio/ogg", "Voice note.ogg", seconds, wv
    x = opus.resample(pcm, rate, FALLBACK_RATE)
    return opus.wav_file(x, FALLBACK_RATE, ulaw=True), "audio/wav", "Voice note.wav", seconds, wv


def decode_note(data, mime=""):
    """(int16 PCM, rate) of a voice note file (Ogg Opus or WAV)."""
    data = bytes(data)
    if data[:4] == b"OggS":
        return opus.decode_ogg_opus(data, NOTE_RATE), NOTE_RATE
    return opus.read_wav(data)


class NoteRecorder:
    """Collects microphone PCM while a note is recorded; finish() makes the note."""

    def __init__(self, rate):
        self.rate = int(rate)
        self.chunks = []
        self.samples = 0
        self.peak = 0
        self.levels = []  # one level (0..1) per fed chunk, for the live waveform

    @property
    def seconds(self):
        return self.samples / float(self.rate)

    def full(self):
        return self.seconds >= NOTE_MAX_SECONDS

    def feed(self, pcm):
        """Add a chunk of int16 PCM; returns its level (0..1)."""
        a = np.asarray(pcm, dtype=np.int16)
        if a.size == 0 or self.full():
            return 0.0
        self.chunks.append(a.copy())
        self.samples += a.size
        self.peak = max(self.peak, int(np.abs(a.astype(np.int32)).max()))
        lv = level_of(a)
        self.levels.append(lv)
        return lv

    def pcm(self):
        return np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.int16)

    def finish(self):
        return encode_note(self.pcm(), self.rate)


def synth_speech(seconds, rate=16000, seed=1, level_db=-16.0, pitch=150.0):
    """A voice-like test signal: a pitch-wandering glottal pulse train shaped by two moving
    formants, in syllables of 120-320 ms with short pauses between words. int16 PCM."""
    rng = np.random.default_rng(seed)
    n = int(seconds * rate)
    t = np.arange(n) / rate
    out = np.zeros(n, np.float32)
    # syllable envelope
    env = np.zeros(n, np.float32)
    pos = int(0.05 * rate)
    vowels = []
    while pos < n:
        dur = int(rng.uniform(0.12, 0.32) * rate)
        end = min(n, pos + dur)
        if end - pos > 8:
            env[pos:end] = np.hanning(end - pos) ** 0.6
            vowels.append((pos, end, rng.uniform(300, 800), rng.uniform(900, 2300)))
        pos = end + int(rng.choice([0.03, 0.05, 0.08, 0.25], p=[0.4, 0.3, 0.2, 0.1]) * rate)
    # pitch contour
    f0 = pitch * (1 + 0.23 * np.sin(2 * np.pi * 0.7 * t + rng.uniform(0, 6)) + 0.1 * np.sin(2 * np.pi * 2.3 * t))
    phase = 2 * np.pi * np.cumsum(f0) / rate
    f1 = np.full(n, 500.0, np.float32)
    f2 = np.full(n, 1500.0, np.float32)
    for a, b, v1, v2 in vowels:
        f1[a:b] = v1
        f2[a:b] = v2
    k_max = min(48, int((rate / 2 - 200) / (0.7 * pitch)))
    for k in range(1, k_max + 1):
        fk = k * f0
        amp = (1.0 / k) * (1.0 / (1 + ((fk - f1) / 120.0) ** 2) + 0.6 / (1 + ((fk - f2) / 180.0) ** 2) + 0.02)
        amp = np.where(fk < rate / 2 - 100, amp, 0.0)
        out += (amp * np.sin(k * phase)).astype(np.float32)
    out *= env
    out += rng.normal(0, 0.002, n).astype(np.float32) * (0.3 + env)  # breath noise
    peak = np.sqrt(np.mean(out[env > 0.3] ** 2)) if np.any(env > 0.3) else 1.0
    out *= (10 ** (level_db / 20.0)) * 32768.0 / max(peak, 1e-9)
    return np.clip(out, -32768, 32767).astype(np.int16)


def match(sent, heard, max_lag, min_overlap=8000):
    """How well `heard` reproduces `sent` delayed by 0..max_lag samples:
    (normalised correlation, lag). Every lag is tried (FFT cross-correlation):
    a voice has a correlation peak only a few samples wide, which a search on a
    coarse grid of lags misses."""
    a = np.asarray(sent, np.float64)
    b = np.asarray(heard, np.float64)
    if a.size == 0 or b.size == 0:
        return 0.0, 0
    min_overlap = min(min_overlap, a.size)
    top = min(int(max_lag), b.size - min_overlap)
    if top < 0:
        return 0.0, 0
    size = 1 << int(np.ceil(np.log2(a.size + b.size)))
    xc = np.fft.irfft(np.conj(np.fft.rfft(a, size)) * np.fft.rfft(b, size), size)
    lags = np.arange(top + 1)
    n = np.minimum(a.size, b.size - lags)  # overlap at each lag
    ea = np.concatenate([[0.0], np.cumsum(a * a)])
    eb = np.concatenate([[0.0], np.cumsum(b * b)])
    den = np.sqrt(ea[n] * (eb[lags + n] - eb[lags]))
    ok = den > 1e-9
    c = np.zeros(lags.size)
    c[ok] = xc[lags[ok]] / den[ok]
    k = int(np.argmax(c))
    return float(c[k]), k


def match_windows(sent, heard, lag, win=16000, spread=6400):
    """Median, over `win`-sample stretches of `sent` that are not silent, of the best
    correlation with `heard` within lag +- spread samples (default 0.4 s at 16 kHz).
    A jitter buffer that stretches or drops frames moves the lag in 20 ms steps;
    this measure follows it."""
    a = np.asarray(sent, np.float64)
    b = np.asarray(heard, np.float64)
    out = []
    for s in range(0, a.size - win + 1, win):
        x = a[s:s + win]
        if float(np.dot(x, x)) < win * 100.0:  # silence: nothing to compare
            continue
        lo = max(0, s + lag - spread)
        hi = min(b.size, s + lag + spread + win)
        if hi - lo < win:
            continue
        c, _ = match(x, b[lo:hi], hi - lo - win, min_overlap=win)
        out.append(c)
    return float(np.median(out)) if out else 0.0
