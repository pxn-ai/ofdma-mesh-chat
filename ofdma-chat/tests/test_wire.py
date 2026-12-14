import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ofdma_chat import wire  # noqa: E402


class TestWire(unittest.TestCase):
    def sample(self, rng, depth=0):
        k = rng.randrange(9 if depth < 3 else 6)
        if k == 0:
            return None
        if k == 1:
            return rng.random() < 0.5
        if k == 2:
            return rng.choice([0, 1, 127, 128, 255, 256, 65535, 65536, 2 ** 32, 2 ** 63, -1, -32, -33,
                               -128, -129, -2 ** 15, -2 ** 31 - 1, -2 ** 63, rng.randrange(-10 ** 12, 10 ** 12)])
        if k == 3:
            return rng.random() * 1e6
        if k == 4:
            return "".join(rng.choice("aé€😀 z") for _ in range(rng.choice([0, 5, 31, 32, 300])))
        if k == 5:
            return bytes(rng.getrandbits(8) for _ in range(rng.choice([0, 3, 255, 256, 70000])))
        if k in (6, 7):
            return [self.sample(rng, depth + 1) for _ in range(rng.choice([0, 3, 15, 16, 40]))]
        return {("k%d" % j if rng.random() < 0.8 else j): self.sample(rng, depth + 1)
                for j in range(rng.choice([0, 2, 15, 16, 20]))}

    def test_builtin_matches_msgpack(self):
        rng = random.Random(1)
        for _ in range(300):
            o = self.sample(rng)
            b = wire.builtin_packb(o)
            self.assertEqual(wire.builtin_unpackb(b), o)
            if wire._msgpack is not None:
                self.assertEqual(wire._msgpack.unpackb(b, raw=False, strict_map_key=False), o)
                self.assertEqual(wire.builtin_unpackb(wire._msgpack.packb(o, use_bin_type=True)), o)

    def test_frames(self):
        recs = [{"k": "ev", "x": "hello " * 50, "n": i} for i in range(30)]
        f = wire.encode(recs)
        self.assertEqual(f[0], wire.FMT_ZLIB)
        self.assertEqual(wire.decode(f), recs)
        small = wire.encode([{"k": "typ"}])
        self.assertEqual(small[0], wire.FMT_PLAIN)
        for frame in wire.pack_records(recs, 300):
            self.assertLessEqual(len(frame), 300 + 5)
        self.assertEqual(sum((wire.decode(fr) for fr in wire.pack_records(recs, 300)), []), recs)

    def test_garbage(self):
        self._garbage()
        saved = wire._msgpack
        wire._msgpack = None  # the built-in coder, as without msgpack installed
        try:
            self._garbage()
        finally:
            wire._msgpack = saved

    def _garbage(self):
        rng = random.Random(2)
        good = wire.encode([{"k": "ev", "b": {"x": "hi", "r": [1, 2]}}])
        for _ in range(3000):
            b = bytearray(good)
            for _ in range(rng.randrange(1, 4)):
                b[rng.randrange(len(b))] = rng.randrange(256)
            if rng.random() < 0.3:
                b = b[:rng.randrange(len(b))]
            try:
                wire.decode(bytes(b))
            except wire.WireError:
                pass
        for junk in (b"", b"\x09", b"\x02garbage", bytes([1, 0xC1])):
            with self.assertRaises(wire.WireError):
                wire.decode(junk)


if __name__ == "__main__":
    unittest.main()
