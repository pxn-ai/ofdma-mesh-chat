#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Wire format of the chat app: MessagePack records, zlib-compressed when it helps.

Every SDU the app hands to the MAC is one frame:
    byte 0      format: 1 = MessagePack, 2 = zlib-compressed MessagePack
    the rest    a MessagePack array of records (dicts), so small records share one SDU

The msgpack package is used when installed; otherwise a small built-in coder
handles the types the app uses (None, bool, int, float, str, bytes, list, dict).
"""

import struct
import zlib

try:  # pragma: no cover - depends on the environment
    import msgpack as _msgpack
except ImportError:  # pragma: no cover
    _msgpack = None

FMT_PLAIN = 1
FMT_ZLIB = 2
COMPRESS_FROM = 160  # bytes; smaller frames are not worth compressing


class WireError(ValueError):
    pass


# ---------------------------------------------------------------------- built-in coder
def _pack(o, out):
    if o is None:
        out.append(0xC0)
    elif o is True:
        out.append(0xC3)
    elif o is False:
        out.append(0xC2)
    elif isinstance(o, int):
        if 0 <= o < 0x80:
            out.append(o)
        elif -32 <= o < 0:
            out.append(o & 0xFF)
        elif 0 <= o <= 0xFF:
            out += b"\xcc" + struct.pack(">B", o)
        elif 0 <= o <= 0xFFFF:
            out += b"\xcd" + struct.pack(">H", o)
        elif 0 <= o <= 0xFFFFFFFF:
            out += b"\xce" + struct.pack(">I", o)
        elif 0 <= o <= 0xFFFFFFFFFFFFFFFF:
            out += b"\xcf" + struct.pack(">Q", o)
        elif -0x80 <= o < 0:
            out += b"\xd0" + struct.pack(">b", o)
        elif -0x8000 <= o < 0:
            out += b"\xd1" + struct.pack(">h", o)
        elif -0x80000000 <= o < 0:
            out += b"\xd2" + struct.pack(">i", o)
        elif -0x8000000000000000 <= o < 0:
            out += b"\xd3" + struct.pack(">q", o)
        else:
            raise WireError("integer out of range")
    elif isinstance(o, float):
        out += b"\xcb" + struct.pack(">d", o)
    elif isinstance(o, str):
        b = o.encode("utf-8")
        n = len(b)
        if n < 32:
            out.append(0xA0 | n)
        elif n <= 0xFF:
            out += b"\xd9" + struct.pack(">B", n)
        elif n <= 0xFFFF:
            out += b"\xda" + struct.pack(">H", n)
        else:
            out += b"\xdb" + struct.pack(">I", n)
        out += b
    elif isinstance(o, (bytes, bytearray, memoryview)):
        b = bytes(o)
        n = len(b)
        if n <= 0xFF:
            out += b"\xc4" + struct.pack(">B", n)
        elif n <= 0xFFFF:
            out += b"\xc5" + struct.pack(">H", n)
        else:
            out += b"\xc6" + struct.pack(">I", n)
        out += b
    elif isinstance(o, (list, tuple)):
        n = len(o)
        if n < 16:
            out.append(0x90 | n)
        elif n <= 0xFFFF:
            out += b"\xdc" + struct.pack(">H", n)
        else:
            out += b"\xdd" + struct.pack(">I", n)
        for x in o:
            _pack(x, out)
    elif isinstance(o, dict):
        n = len(o)
        if n < 16:
            out.append(0x80 | n)
        elif n <= 0xFFFF:
            out += b"\xde" + struct.pack(">H", n)
        else:
            out += b"\xdf" + struct.pack(">I", n)
        for k, v in o.items():
            _pack(k, out)
            _pack(v, out)
    else:
        raise WireError("cannot encode %r" % type(o).__name__)


class _Reader:
    __slots__ = ("b", "i", "depth")

    def __init__(self, b):
        self.b = b
        self.i = 0
        self.depth = 0

    def take(self, n):
        j = self.i + n
        if j > len(self.b):
            raise WireError("truncated")
        s = self.b[self.i:j]
        self.i = j
        return s

    def unpack(self, fmt, n):
        return struct.unpack(fmt, self.take(n))[0]

    def obj(self):
        if self.i >= len(self.b):
            raise WireError("truncated")
        c = self.b[self.i]
        self.i += 1
        if c < 0x80:
            return c
        if c >= 0xE0:
            return c - 0x100
        if 0xA0 <= c <= 0xBF:
            return self.text(c & 0x1F)
        if 0x90 <= c <= 0x9F:
            return self.array(c & 0x0F)
        if 0x80 <= c <= 0x8F:
            return self.map(c & 0x0F)
        if c == 0xC0:
            return None
        if c == 0xC2:
            return False
        if c == 0xC3:
            return True
        if c == 0xC4:
            return bytes(self.take(self.unpack(">B", 1)))
        if c == 0xC5:
            return bytes(self.take(self.unpack(">H", 2)))
        if c == 0xC6:
            return bytes(self.take(self.unpack(">I", 4)))
        if c == 0xCA:
            return self.unpack(">f", 4)
        if c == 0xCB:
            return self.unpack(">d", 8)
        fmts = {0xCC: (">B", 1), 0xCD: (">H", 2), 0xCE: (">I", 4), 0xCF: (">Q", 8),
                0xD0: (">b", 1), 0xD1: (">h", 2), 0xD2: (">i", 4), 0xD3: (">q", 8)}
        if c in fmts:
            return self.unpack(*fmts[c])
        if c == 0xD9:
            return self.text(self.unpack(">B", 1))
        if c == 0xDA:
            return self.text(self.unpack(">H", 2))
        if c == 0xDB:
            return self.text(self.unpack(">I", 4))
        if c == 0xDC:
            return self.array(self.unpack(">H", 2))
        if c == 0xDD:
            return self.array(self.unpack(">I", 4))
        if c == 0xDE:
            return self.map(self.unpack(">H", 2))
        if c == 0xDF:
            return self.map(self.unpack(">I", 4))
        raise WireError("unsupported type byte 0x%02x" % c)

    def text(self, n):
        try:
            return bytes(self.take(n)).decode("utf-8")
        except UnicodeDecodeError:
            raise WireError("bad utf-8")

    def array(self, n):
        self.depth += 1
        if self.depth > 32 or n > len(self.b):
            raise WireError("too deep or too long")
        out = [self.obj() for _ in range(n)]
        self.depth -= 1
        return out

    def map(self, n):
        self.depth += 1
        if self.depth > 32 or n > len(self.b):
            raise WireError("too deep or too long")
        out = {}
        for _ in range(n):
            k = self.obj()
            if isinstance(k, (list, dict)):
                raise WireError("bad key")
            out[k] = self.obj()
        self.depth -= 1
        return out


def packb(o):
    if _msgpack is not None:
        return _msgpack.packb(o, use_bin_type=True)
    out = bytearray()
    _pack(o, out)
    return bytes(out)


def unpackb(b):
    if _msgpack is not None:
        try:
            return _msgpack.unpackb(b, raw=False, strict_map_key=False)
        except Exception as e:
            raise WireError(str(e))
    r = _Reader(memoryview(b) if not isinstance(b, (bytes, bytearray)) else b)
    o = r.obj()
    if r.i != len(b):
        raise WireError("trailing bytes")
    return o


def builtin_packb(o):
    out = bytearray()
    _pack(o, out)
    return bytes(out)


def builtin_unpackb(b):
    r = _Reader(bytes(b))
    o = r.obj()
    if r.i != len(r.b):
        raise WireError("trailing bytes")
    return o


# ---------------------------------------------------------------------- frames
def encode(records):
    """One SDU carrying the given records (list of dicts)."""
    body = packb(list(records))
    if len(body) >= COMPRESS_FROM:
        z = zlib.compress(body, 6)
        if len(z) + 8 < len(body):
            return bytes([FMT_ZLIB]) + z
    return bytes([FMT_PLAIN]) + body


def decode(frame):
    """The records of an SDU; raises WireError when it is not a chat frame."""
    if not frame:
        raise WireError("empty frame")
    fmt = frame[0]
    body = frame[1:]
    if fmt == FMT_ZLIB:
        try:
            d = zlib.decompressobj()
            body = d.decompress(body, 4 << 20)
            if d.unconsumed_tail:
                raise WireError("frame too large")
        except zlib.error as e:
            raise WireError(str(e))
    elif fmt != FMT_PLAIN:
        raise WireError("unknown frame format %d" % fmt)
    recs = unpackb(body)
    if not isinstance(recs, list) or not all(isinstance(r, dict) for r in recs):
        raise WireError("not a record list")
    return recs


def pack_records(records, limit):
    """Split records into frames of at most limit bytes each (a record larger than
    limit gets a frame of its own). Sizes are counted uncompressed, so a frame
    never exceeds the limit even when compression does not help."""
    frames, cur, size = [], [], 6
    for r in records:
        n = len(packb(r))
        if cur and size + n > limit:
            frames.append(encode(cur))
            cur, size = [], 6
        cur.append(r)
        size += n
    if cur:
        frames.append(encode(cur))
    return frames
