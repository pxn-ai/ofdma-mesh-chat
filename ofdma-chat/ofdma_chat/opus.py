#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Voice codecs for voice notes and calls, without Qt.

Opus comes from the system's libopus through ctypes (RadioConda ships it). Voice
notes are stored as standard Ogg Opus files (RFC 7845), so any player can open a
saved note. When libopus is missing, G.711 mu-law (8 kHz) is the fallback: notes
become mu-law WAV files and calls use 64 kbit/s mu-law frames.

PCM is mono int16 in numpy arrays throughout.
"""

import ctypes
import ctypes.util
import os
import struct
import sys

import numpy as np

OPUS_OK = 0
OPUS_APPLICATION_VOIP = 2048
OPUS_SET_BITRATE = 4002
OPUS_SET_VBR = 4006
OPUS_SET_COMPLEXITY = 4010
OPUS_SET_INBAND_FEC = 4012
OPUS_SET_PACKET_LOSS_PERC = 4014
OPUS_SET_DTX = 4016
OPUS_SET_SIGNAL = 4024
OPUS_GET_LOOKAHEAD = 4027
OPUS_SIGNAL_VOICE = 3001
OPUS_RATES = (8000, 12000, 16000, 24000, 48000)

_lib = None
_lib_error = None


def _candidates():
    env = os.environ.get("OFDMA_LIBOPUS")
    if env:
        yield env
    if os.environ.get("OFDMA_NO_OPUS"):
        return
    names = {"darwin": ("libopus.0.dylib", "libopus.dylib"),
             "win32": ("opus.dll", "libopus-0.dll")}.get(sys.platform, ("libopus.so.0", "libopus.so"))
    dirs = []
    for p in (os.environ.get("CONDA_PREFIX"), sys.prefix, sys.base_prefix,
              os.path.dirname(os.path.dirname(os.path.realpath(sys.executable)))):
        if p:
            d = os.path.join(p, "Library", "bin") if sys.platform == "win32" else os.path.join(p, "lib")
            if d not in dirs:
                dirs.append(d)
    for d in dirs:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                yield p
    found = ctypes.util.find_library("opus")
    if found:
        yield found
    yield from names


def _load():
    global _lib, _lib_error
    if _lib is not None or _lib_error is not None:
        return _lib
    for path in _candidates():
        try:
            lib = ctypes.CDLL(path)
            lib.opus_get_version_string.restype = ctypes.c_char_p
            lib.opus_encoder_create.restype = ctypes.c_void_p
            lib.opus_encoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int,
                                                ctypes.POINTER(ctypes.c_int)]
            lib.opus_decoder_create.restype = ctypes.c_void_p
            lib.opus_decoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
            lib.opus_encode.restype = ctypes.c_int32
            lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                        ctypes.c_int32]
            lib.opus_decode.restype = ctypes.c_int
            lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p,
                                        ctypes.c_int, ctypes.c_int]
            # the ctl functions are variadic: only the two fixed arguments are declared, so
            # ctypes passes the third one the variadic way (it matters on Apple silicon)
            for f in (lib.opus_encoder_ctl, lib.opus_decoder_ctl):
                f.restype = ctypes.c_int
                f.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
            lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
            lib.opus_encoder_destroy.restype = None
            lib.opus_decoder_destroy.restype = None
            _lib = lib
            return lib
        except (OSError, AttributeError) as e:
            _lib_error = str(e)
            continue
    _lib_error = _lib_error or "libopus not found"
    return None


def available():
    """True when libopus could be loaded."""
    return _load() is not None


def version():
    lib = _load()
    return lib.opus_get_version_string().decode() if lib else None


class OpusError(Exception):
    pass


class Encoder:
    """Opus voice encoder: feed frames of frame_ms milliseconds of int16 PCM."""

    def __init__(self, rate=16000, bitrate=16000, frame_ms=20, fec=False, loss_percent=0,
                 complexity=9, dtx=False):
        lib = _load()
        if lib is None:
            raise OpusError(_lib_error or "libopus not available")
        if rate not in OPUS_RATES:
            raise ValueError("Opus needs one of %s Hz" % (OPUS_RATES,))
        self.lib = lib
        self.rate = rate
        self.frame = rate * frame_ms // 1000
        err = ctypes.c_int(0)
        self.st = lib.opus_encoder_create(rate, 1, OPUS_APPLICATION_VOIP, ctypes.byref(err))
        if err.value != OPUS_OK or not self.st:
            raise OpusError("opus_encoder_create failed (%d)" % err.value)
        self.ctl(OPUS_SET_BITRATE, int(bitrate))
        self.ctl(OPUS_SET_COMPLEXITY, int(complexity))
        self.ctl(OPUS_SET_SIGNAL, OPUS_SIGNAL_VOICE)
        self.ctl(OPUS_SET_INBAND_FEC, 1 if fec else 0)
        self.ctl(OPUS_SET_PACKET_LOSS_PERC, int(loss_percent))
        self.ctl(OPUS_SET_DTX, 1 if dtx else 0)
        la = ctypes.c_int32(0)
        lib.opus_encoder_ctl(self.st, OPUS_GET_LOOKAHEAD, ctypes.byref(la))
        self.lookahead = la.value
        self._out = ctypes.create_string_buffer(1500)

    def ctl(self, request, value):
        r = self.lib.opus_encoder_ctl(self.st, request, ctypes.c_int32(value))
        if r != OPUS_OK:
            raise OpusError("opus_encoder_ctl(%d, %d) failed (%d)" % (request, value, r))

    def set_bitrate(self, bps):
        self.ctl(OPUS_SET_BITRATE, int(bps))

    def encode(self, pcm):
        """One frame (exactly self.frame samples) -> one Opus packet (bytes)."""
        a = np.ascontiguousarray(pcm, dtype=np.int16)
        if a.size != self.frame:
            raise ValueError("an Opus frame is %d samples, got %d" % (self.frame, a.size))
        n = self.lib.opus_encode(self.st, a.ctypes.data, self.frame, self._out, len(self._out))
        if n < 0:
            raise OpusError("opus_encode failed (%d)" % n)
        return self._out.raw[:n]

    def close(self):
        if self.st:
            self.lib.opus_encoder_destroy(self.st)
            self.st = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class Decoder:
    """Opus decoder. decode(None) conceals a lost frame (packet loss concealment)."""

    def __init__(self, rate=16000, frame_ms=20):
        lib = _load()
        if lib is None:
            raise OpusError(_lib_error or "libopus not available")
        self.lib = lib
        self.rate = rate
        self.frame = rate * frame_ms // 1000
        err = ctypes.c_int(0)
        self.st = lib.opus_decoder_create(rate, 1, ctypes.byref(err))
        if err.value != OPUS_OK or not self.st:
            raise OpusError("opus_decoder_create failed (%d)" % err.value)
        self._pcm = np.zeros(rate * 120 // 1000, dtype=np.int16)  # the longest Opus packet

    def decode(self, packet, fec=False, samples=None):
        """Decode one packet; packet None (or b"") conceals one lost frame of `samples`
        samples (default: one frame). With fec, decodes the in-band FEC copy of the frame
        before this packet."""
        if packet:
            buf = ctypes.create_string_buffer(bytes(packet), len(packet))
            size = (samples or self.frame) if fec else (samples or self._pcm.size)
            n = self.lib.opus_decode(self.st, buf, len(packet), self._pcm.ctypes.data, size, 1 if fec else 0)
        else:
            n = self.lib.opus_decode(self.st, None, 0, self._pcm.ctypes.data, samples or self.frame, 0)
        if n < 0:
            raise OpusError("opus_decode failed (%d)" % n)
        return self._pcm[:n].copy()

    def close(self):
        if self.st:
            self.lib.opus_decoder_destroy(self.st)
            self.st = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------- Ogg
def _crc_table():
    t = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else (r << 1)
        t.append(r & 0xFFFFFFFF)
    return t


_CRC = _crc_table()


def ogg_crc(data):
    crc = 0
    t = _CRC
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ t[((crc >> 24) & 0xFF) ^ b]
    return crc


def _ogg_page(packets, granule, serial, seq, bos=False, eos=False):
    lacing = bytearray()
    for p in packets:
        n = len(p)
        lacing += b"\xff" * (n // 255) + bytes([n % 255])
    if len(lacing) > 255:
        raise ValueError("too many segments for one Ogg page")
    head = struct.pack("<4sBBqIIIB", b"OggS", 0, (2 if bos else 0) | (4 if eos else 0), granule,
                       serial, seq, 0, len(lacing))
    page = bytearray(head + bytes(lacing) + b"".join(packets))
    struct.pack_into("<I", page, 22, ogg_crc(page))
    return bytes(page)


def ogg_opus_file(packets, rate, preskip, samples, frame_ms=20, serial=0x4F464D41,
                  vendor="ofdma-chat", tags=None):
    """An Ogg Opus file from Opus packets of frame_ms each, encoded at `rate` from
    `samples` input samples, with the encoder's lookahead (at `rate`) as pre-skip."""
    k = 48000 // rate
    head = struct.pack("<8sBBHIhB", b"OpusHead", 1, 1, preskip * k, rate, 0, 0)
    vb = vendor.encode()
    comments = [("%s=%s" % kv).encode() for kv in (tags or {}).items()]
    opustags = b"OpusTags" + struct.pack("<I", len(vb)) + vb + struct.pack("<I", len(comments))
    for c in comments:
        opustags += struct.pack("<I", len(c)) + c
    pages = [_ogg_page([head], 0, serial, 0, bos=True), _ogg_page([opustags], 0, serial, 1)]
    seq = 2
    per = 48000 * frame_ms // 1000
    final = preskip * k + samples * k
    pending, segs, granule = [], 0, preskip * k
    for i, p in enumerate(packets):
        need = len(p) // 255 + 1
        if pending and (segs + need > 255 or len(pending) >= 50):
            pages.append(_ogg_page(pending, min(granule, final), serial, seq))
            seq += 1
            pending, segs = [], 0
        pending.append(p)
        segs += need
        granule += per
    pages.append(_ogg_page(pending, final, serial, seq, eos=True))
    return b"".join(pages)


def read_ogg(data):
    """The packets of the first logical stream of an Ogg file, and the last granule."""
    pos, packets, part, granule, serial = 0, [], b"", 0, None
    while pos + 27 <= len(data):
        if data[pos:pos + 4] != b"OggS":
            raise ValueError("not an Ogg page at byte %d" % pos)
        _, _, htype, gr, ser, _, crc, nseg = struct.unpack_from("<4sBBqIIIB", data, pos)
        lacing = data[pos + 27:pos + 27 + nseg]
        body = pos + 27 + nseg
        end = body + sum(lacing)
        if end > len(data):
            raise ValueError("truncated Ogg page")
        page = bytearray(data[pos:end])
        struct.pack_into("<I", page, 22, 0)
        if ogg_crc(page) != crc:
            raise ValueError("bad Ogg page checksum")
        if serial is None:
            serial = ser
        if ser == serial:
            off = body
            for lv in lacing:
                part += data[off:off + lv]
                off += lv
                if lv < 255:
                    packets.append(part)
                    part = b""
            if gr != -1:
                granule = gr
        pos = end
    return packets, granule


def read_ogg_opus(data):
    """(OpusHead fields, audio packets, final granule) of an Ogg Opus file."""
    packets, granule = read_ogg(data)
    if len(packets) < 2 or not packets[0].startswith(b"OpusHead") or not packets[1].startswith(b"OpusTags"):
        raise ValueError("not an Ogg Opus file")
    _, ver, ch, preskip, rate, gain, family = struct.unpack_from("<8sBBHIhB", packets[0])
    return {"channels": ch, "preskip": preskip, "rate": rate, "gain": gain}, packets[2:], granule


def decode_ogg_opus(data, rate=16000):
    """Decode a mono Ogg Opus file to int16 PCM at `rate`."""
    head, packets, granule = read_ogg_opus(data)
    dec = Decoder(rate)
    out = [dec.decode(p) for p in packets]
    pcm = np.concatenate(out) if out else np.zeros(0, np.int16)
    k = 48000 // rate
    skip = head["preskip"] // k
    total = max(0, (granule - head["preskip"]) // k)
    return pcm[skip:skip + total]


# ---------------------------------------------------------------------------- mu-law
def _ulaw_tables():
    dec = np.zeros(256, np.int16)
    for u in range(256):
        v = ~u & 0xFF
        sign, exp, man = v & 0x80, (v >> 4) & 7, v & 0x0F
        mag = ((man << 3) + 0x84) << exp
        dec[u] = -(mag - 0x84) if sign else (mag - 0x84)
    exp_lut = np.zeros(256, np.int32)
    for i in range(1, 256):
        exp_lut[i] = int(np.floor(np.log2(i)))
    return dec, exp_lut


_ULAW_DEC, _EXP_LUT = _ulaw_tables()


def ulaw_encode(pcm):
    x = np.asarray(pcm, dtype=np.int32)
    sign = (x < 0).astype(np.int32) << 7
    mag = np.minimum(np.abs(x), 32635) + 0x84
    exp = _EXP_LUT[(mag >> 7) & 0xFF]
    man = (mag >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | man) & 0xFF).astype(np.uint8)


def ulaw_decode(data):
    return _ULAW_DEC[np.frombuffer(bytes(data), dtype=np.uint8)]


def wav_file(pcm, rate, ulaw=False):
    """A WAV file: 16-bit PCM, or 8-bit G.711 mu-law (format 7)."""
    if ulaw:
        body = ulaw_encode(pcm).tobytes()
        fmt = struct.pack("<HHIIHHH", 7, 1, rate, rate, 1, 8, 0)
        fact = b"fact" + struct.pack("<II", 4, len(body))
    else:
        body = np.asarray(pcm, dtype="<i2").tobytes()
        fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
        fact = b""
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt + fact + b"data" + struct.pack("<I", len(body)) + body
    if len(body) % 2:
        chunks += b"\0"
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks


def read_wav(data):
    """(int16 PCM mono, rate) of a 16-bit PCM or mu-law WAV file."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    pos, fmt, body = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        chunk = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", chunk)
        elif cid == b"data":
            body = chunk
        pos += 8 + size + (size & 1)
    if fmt is None or body is None:
        raise ValueError("WAV file without fmt or data")
    tag, ch, rate, _, _, bits = fmt
    if tag == 7:
        pcm = ulaw_decode(body)
    elif tag == 1 and bits == 16:
        pcm = np.frombuffer(body[:len(body) // 2 * 2], dtype="<i2").astype(np.int16)
    else:
        raise ValueError("unsupported WAV format %d/%d bits" % (tag, bits))
    if ch > 1:
        pcm = pcm[:len(pcm) // ch * ch].reshape(-1, ch).mean(axis=1).astype(np.int16)
    return pcm, rate


# ---------------------------------------------------------------------------- resampling
def resample(pcm, rate_in, rate_out):
    """Resample mono int16 PCM (windowed-sinc low-pass when going down, then linear
    interpolation): good enough for speech."""
    x = np.asarray(pcm, dtype=np.float32)
    if rate_in == rate_out or x.size == 0:
        return np.asarray(pcm, dtype=np.int16)
    if rate_out < rate_in:
        cut = 0.45 * rate_out / rate_in  # cycles per input sample
        taps = 63
        n = np.arange(taps) - (taps - 1) / 2
        h = 2 * cut * np.sinc(2 * cut * n) * np.hamming(taps)
        h /= h.sum()
        x = np.convolve(x, h.astype(np.float32), mode="same")
    m = int(round(x.size * rate_out / rate_in))
    t = np.arange(m) * (rate_in / rate_out)
    y = np.interp(t, np.arange(x.size), x)
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


class StreamResampler:
    """Resamples a stream of int16 chunks (microphone or speaker) without clicks at the
    chunk edges: a low-pass FIR with history when going down, then linear interpolation."""

    def __init__(self, rate_in, rate_out):
        self.rate_in, self.rate_out = int(rate_in), int(rate_out)
        self.ratio = self.rate_in / float(self.rate_out)
        self.h = None
        if self.rate_out < self.rate_in:
            cut = 0.45 * self.rate_out / self.rate_in
            taps = 47
            n = np.arange(taps) - (taps - 1) / 2
            h = 2 * cut * np.sinc(2 * cut * n) * np.hamming(taps)
            self.h = (h / h.sum()).astype(np.float32)
            self.hist = np.zeros(taps - 1, np.float32)
        self.buf = np.zeros(0, np.float32)
        self.pos = 0.0

    def process(self, pcm):
        x = np.asarray(pcm, dtype=np.float32)
        if self.rate_in == self.rate_out:
            return np.asarray(pcm, dtype=np.int16)
        if self.h is not None:
            xx = np.concatenate([self.hist, x])
            self.hist = xx[-(self.h.size - 1):]
            x = np.convolve(xx, self.h, mode="valid").astype(np.float32)
        buf = np.concatenate([self.buf, x])
        if buf.size < 2 or self.pos > buf.size - 1:
            self.buf = buf
            return np.zeros(0, np.int16)
        n = int(np.floor((buf.size - 1 - self.pos) / self.ratio)) + 1
        t = self.pos + np.arange(n) * self.ratio
        y = np.interp(t, np.arange(buf.size), buf)
        self.pos += n * self.ratio
        drop = min(int(np.floor(self.pos)), buf.size - 1)
        self.buf = buf[drop:]
        self.pos -= drop
        return np.clip(np.round(y), -32768, 32767).astype(np.int16)
