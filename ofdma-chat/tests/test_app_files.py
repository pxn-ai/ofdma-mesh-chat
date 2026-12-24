"""The app without its window: playing a replay that someone shared."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from harness import Sim, ALL  # noqa: E402
from ofdma_chat.games import cores  # noqa: E402

try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from ofdma_chat.app import backend as B
    from ofdma_chat.app import games_ui
    from ofdma_chat.games import protocol
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class AppFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Theme(QObject):
            changed = Signal()

            def get(self, key):
                return "Off"  # no sounds
        cls.app = QApplication.instance() or QApplication([])
        cls.Theme = Theme

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sim = Sim(2, seed=4)
        self.sim.run(4.0)
        self.b = B.Backend(self.sim.engines[1], self.Theme(), {}, self.tmp.name)
        self.toasts = []
        self.b.toast.connect(self.toasts.append)
        self.b.openChat(ALL)

    def tearDown(self):
        self.sim.close()
        self.tmp.cleanup()

    @unittest.skipUnless(cores.available(), "game core library not built")
    def test_play_a_shared_replay(self):
        gm = protocol.GameManager(self.sim.engines[0])
        hub = games_ui.GameHub(self.b, self.sim.engines[1], self.tmp.name)
        hub.timer.stop()
        try:
            mid = gm.host("ludo", players=2)
            gm.set_ai_seat(mid, 0)
            gm.set_ai_seat(mid, 1)
            self.assertTrue(gm.start(mid))
            self.sim.run(20.0)
            host = gm.hosting[mid]
            host.finish({"winners": [1]})
            key = "%d:%d" % gm.share_replay(ALL, mid)[1:]
            self.assertIsNone(self.b.file_path_of(key))
            self.sim.run(2.0)
            m = self.sim.engines[1].store.message(ALL, *map(int, key.split(":")))
            self.assertTrue(self.b.att_info(m)["replay"])
            hub.playReplay(key)
            self.assertEqual((self.toasts, hub.room["title"], len(hub.room["seats"])), ([], "Ludo (replay)", 2))
            player = hub._replay
            player.last -= 3600.0  # an hour goes by
            player.tick()
            self.assertTrue(player.done)
            self.assertEqual(player.state.hash(), host.core.hash())
            hub.close()
            # files that are no replay, or go wrong halfway, only say so
            e = self.sim.engines[0]
            good = protocol.Replay(gm.replays[mid]).r
            broken = b"OFR1" + protocol.wire.packb(dict(good, log=good["log"][:5] + [[7, -1]] + good["log"][5:]))
            for data, says in ((b"hello", "That file is not a match replay"),
                               (broken, "The rest of this replay is damaged")):
                key = "%d:%d" % e.send_file(ALL, data, name="Match.OFR")[1:]
                self.sim.run(2.0)
                hub.playReplay(key)
                if hub._replay is not None:
                    hub._replay.last -= 3600.0
                    hub._replay.tick()
                    self.assertTrue(hub._replay.done)
                self.assertEqual(self.toasts.pop(), says)
            hub.playReplay("no such thing")
            self.assertEqual(self.toasts, ["Replay not found"])
        finally:
            hub.close()

if __name__ == "__main__":
    unittest.main()
