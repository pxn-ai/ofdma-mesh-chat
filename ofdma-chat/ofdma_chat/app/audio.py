#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Microphone and speaker for voice notes and calls (Qt Multimedia, push and pull of
int16 mono PCM through Python callbacks).

Set OFDMA_FAKE_MIC=1 to use a synthetic voice instead of the microphone, and
OFDMA_FAKE_SPEAKER=1 to discard played audio at real-time pace (tests, demo
screenshots, computers without audio devices)."""

import os
import time

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .. import voice

try:
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices
except ImportError:  # Qt Multimedia missing: only the fake devices work
    QAudioFormat = QAudioSink = QAudioSource = QMediaDevices = None

FAKE_MIC = bool(os.environ.get("OFDMA_FAKE_MIC"))
FAKE_SPEAKER = bool(os.environ.get("OFDMA_FAKE_SPEAKER"))


def _to_mono_int16(data, fmt):
    """bytes from a QAudioSource in format fmt -> mono int16 numpy array."""
    sf = fmt.sampleFormat()
    ch = max(1, fmt.channelCount())
    F = QAudioFormat.SampleFormat
    if sf == F.Int16:
        a = np.frombuffer(data[:len(data) // 2 * 2], dtype=np.int16).astype(np.int32)
    elif sf == F.Int32:
        a = np.frombuffer(data[:len(data) // 4 * 4], dtype=np.int32) >> 16
    elif sf == F.Float:
        a = (np.clip(np.frombuffer(data[:len(data) // 4 * 4], dtype=np.float32), -1, 1) * 32767).astype(np.int32)
    elif sf == F.UInt8:
        a = (np.frombuffer(data, dtype=np.uint8).astype(np.int32) - 128) << 8
    else:
        return np.zeros(0, np.int16)
    if ch > 1:
        a = a[:a.size // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.asarray(a, dtype=np.int16)


class MicSource(QObject):
    """The microphone. on_pcm(int16 array) is called with chunks while it runs.
    rate is the sample rate of those chunks (16 kHz when the device allows it)."""

    silent = Signal()  # nothing but zeros for 2 s: no microphone permission, most likely

    def __init__(self, on_pcm, parent=None, want_rate=16000, fake=None):
        super().__init__(parent)
        self.on_pcm = on_pcm
        self.want_rate = want_rate
        self.fake = FAKE_MIC if fake is None else fake
        self.rate = want_rate
        self.src = None
        self.io = None
        self.fmt = None
        self.error = ""
        self.timer = None
        self._t0 = 0.0
        self._fed = 0
        self._loop = None
        self._heard = False
        self._started = 0.0

    def start(self):
        """True when it runs; otherwise self.error says why."""
        self.stop()
        self._heard = False
        self._started = time.monotonic()
        if self.fake or QAudioSource is None:
            if not self.fake:
                self.error = "Qt Multimedia is not installed"
                return False
            self.rate = self.want_rate
            if self._loop is None:
                self._loop = voice.synth_speech(30.0, self.rate, seed=7)
            self._t0 = time.monotonic()
            self._fed = 0
            self.timer = QTimer(self)
            self.timer.setInterval(20)
            self.timer.timeout.connect(self._fake_tick)
            self.timer.start()
            return True
        dev = QMediaDevices.defaultAudioInput()
        if dev.isNull():
            self.error = "No microphone found"
            return False
        fmt = QAudioFormat()
        fmt.setSampleRate(self.want_rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not dev.isFormatSupported(fmt):
            fmt = dev.preferredFormat()
        self.fmt = fmt
        self.rate = fmt.sampleRate()
        self.src = QAudioSource(dev, fmt, self)
        self.src.setBufferSize(max(1024, fmt.bytesForDuration(100000)))
        self.io = self.src.start()
        if self.io is None:
            self.error = "The microphone could not be opened"
            self.src = None
            return False
        self.io.readyRead.connect(self._read)
        return True

    def _read(self):
        if self.io is None:
            return
        data = bytes(self.io.readAll().data())
        if data:
            pcm = _to_mono_int16(data, self.fmt)
            self._check_silence(pcm)
            self.on_pcm(pcm)

    def _check_silence(self, pcm):
        if self._heard:
            return
        if pcm.size and int(np.abs(pcm.astype(np.int32)).max()) > 0:
            self._heard = True
        elif time.monotonic() - self._started > 2.0:
            self._heard = True  # say it once
            self.silent.emit()

    def _fake_tick(self):
        due = int((time.monotonic() - self._t0) * self.rate)
        n = due - self._fed
        if n <= 0:
            return
        loop = self._loop
        start = self._fed % loop.size
        idx = (np.arange(n) + start) % loop.size
        self._fed = due
        self.on_pcm(loop[idx])

    def running(self):
        return self.timer is not None or self.src is not None

    def stop(self):
        if self.timer is not None:
            self.timer.stop()
            try:
                self._fake_tick()  # hand over the samples that were due up to now
            except Exception:
                pass
            self.timer.deleteLater()
            self.timer = None
        if self.src is not None:
            try:
                self._read()
            except Exception:
                pass
            self.src.stop()
            self.src.deleteLater()
            self.src = None
            self.io = None


class SpeakerSink(QObject):
    """The speaker for calls: every 10 ms it asks pull(n) for n int16 samples at `rate`
    while the device has room, keeping about `latency_ms` of audio queued."""

    def __init__(self, pull, parent=None, rate=16000, latency_ms=60, fake=None):
        super().__init__(parent)
        self.pull = pull
        self.rate = rate
        self.latency_ms = latency_ms
        self.fake = FAKE_SPEAKER if fake is None else fake
        self.sink = None
        self.io = None
        self.timer = None
        self.error = ""
        self.volume = 1.0
        self._t0 = 0.0
        self._played = 0
        self.played_samples = 0

    def start(self):
        self.stop()
        if not self.fake:
            if QAudioSink is None:
                self.error = "Qt Multimedia is not installed"
                return False
            dev = QMediaDevices.defaultAudioOutput()
            if dev.isNull():
                self.error = "No speaker found"
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(self.rate)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dev.isFormatSupported(fmt):
                self.error = "The speaker does not take 16 kHz audio"
                return False
            self.sink = QAudioSink(dev, fmt, self)
            self.sink.setBufferSize(fmt.bytesForDuration(self.latency_ms * 2000))
            self.sink.setVolume(self.volume)
            self.io = self.sink.start()
            if self.io is None:
                self.error = "The speaker could not be opened"
                self.sink = None
                return False
        self._t0 = time.monotonic()
        self._played = 0
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        return True

    def set_volume(self, v):
        self.volume = float(v)
        if self.sink is not None:
            self.sink.setVolume(self.volume)

    def _tick(self):
        frame = self.rate // 50  # 20 ms
        if self.sink is None:
            # fake: consume in real time, `latency_ms` ahead
            due = int((time.monotonic() - self._t0 + self.latency_ms / 1000.0) * self.rate)
            while due - self._played >= frame:
                self.pull(frame)
                self._played += frame
                self.played_samples += frame
            return
        while self.sink.bytesFree() >= frame * 2:
            pcm = np.asarray(self.pull(frame), dtype=np.int16)
            if pcm.size == 0:
                break
            self.io.write(pcm.tobytes())
            self.played_samples += pcm.size

    def stop(self):
        if self.timer is not None:
            self.timer.stop()
            self.timer.deleteLater()
            self.timer = None
        if self.sink is not None:
            self.sink.stop()
            self.sink.deleteLater()
            self.sink = None
            self.io = None
