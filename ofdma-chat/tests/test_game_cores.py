#!/usr/bin/env python3
"""The C++ game cores seen from Python: sizes match, a Ludo game replays from its
log, an arena match runs with snapshots decoded exactly. Needs the library
(games/core/build.sh, or $OFDMA_GAMES_LIB)."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ofdma_chat.games import cores  # noqa: E402

HAVE = cores.available()


@unittest.skipUnless(HAVE, "game cores library not built")
class GameCores(unittest.TestCase):
    def test_ludo_game_replays(self):
        rnd = random.Random(5)
        o = cores.ludo_options(players=4, blockades=1)
        g = cores.Ludo(o)
        log = []
        while g.phase != cores.LUDO_OVER:
            d = rnd.randint(1, 6)
            g.roll(d)
            t = None
            if g.phase == cores.LUDO_MOVE:
                t = g.ai(2, rnd.getrandbits(64))
                self.assertIn(t, g.legal())
                g.move(t)
            log.append((d, t))
        r = cores.Ludo(o)
        for d, t in log:
            r.roll(d)
            if t is not None:
                r.move(t)
        self.assertEqual(r.hash(), g.hash())
        self.assertEqual(cores.Ludo(state=g.to_bytes()).hash(), g.hash())
        with self.assertRaises(ValueError):
            r.roll(3)
        with self.assertRaises(ValueError):
            cores.Ludo(cores.ludo_options(players=3, team_play=1))

    def test_inputs_pack(self):
        for args in ((0, 0, False, 0), (127, -127, True, 9), (-5, 77, False, 15)):
            p = cores.pack_input(*args)
            u = cores.unpack_input(p)
            self.assertEqual((u["throttle"], u["steer"], u["fire"], u["lag"]), args)

    def test_arena_with_snapshots(self):
        a = cores.Arena(cores.arena_options(players=5, time_limit_s=90), seed=11)
        client = cores.snap_decode(cores.snap_encode(a))
        history = {a.tick: a.copy()}
        sizes = []
        while a.phase != cores.ARENA_OVER:
            a.step([a.ai_input(i) for i in range(5)])
            base = history[max(0, a.tick - random.Random(a.tick).randint(1, 6))] if a.tick > 6 else client
            data = cores.snap_encode(a, base)
            self.assertEqual(cores.snap_peek(data)[0], a.tick)
            client = cores.snap_decode(data, base)
            self.assertEqual(client.hash(), a.hash())
            history[a.tick] = client.copy()
            sizes.append(len(data))
        self.assertEqual(len(a.vehicles()), 5)
        self.assertTrue(any(v["place"] == 1 for v in a.vehicles()))
        print("arena from Python: %d ticks, snapshots %.0f bytes on average" % (a.tick, sum(sizes) / len(sizes)))


if __name__ == "__main__":
    unittest.main()
