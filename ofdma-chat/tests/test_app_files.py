"""Pictures and replays in the app, without its window: photos the right way up, see-through
pictures, playing a replay someone shared, and a group's colour."""

import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from harness import Sim, ALL  # noqa: E402
from ofdma_chat.games import cores  # noqa: E402

try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    from ofdma_chat.app import backend as B
    from ofdma_chat.app import games_ui
    from ofdma_chat.games import protocol
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


def turned_photo(path, orientation):
    """A 400 x 300 JPEG as a phone writes it, red on the left, with an EXIF orientation."""
    img = QImage(400, 300, QImage.Format_RGB32)
    img.fill(QColor("blue"))
    for x in range(200):
        for y in range(300):
            img.setPixelColor(x, y, QColor("red"))
    raw = B._encode(img, "JPG", 95)
    exif = (b"Exif\0\0MM\0\x2a\0\0\0\x08" + struct.pack(">H", 1)
            + struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + bytes(4))
    with open(path, "wb") as f:
        f.write(raw[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + raw[2:])


def name(color):
    """The nearest plain colour, as JPEG shifts them a little."""
    r, g, b, a = color.getRgb()
    return "clear" if a < 50 else {(1, 0, 0): "red", (0, 0, 1): "blue", (1, 1, 1): "white", (0, 0, 0): "black"}.get(
        (r > 128, g > 128, b > 128), "?")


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

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def arrived(self):
        """The newest attachment as the other station gets it: (attachment, picture)."""
        self.sim.run(3.0)
        e = self.sim.engines[0]
        att = [m["att"] for m in e.store.messages(ALL) if m["att"]][-1]
        img = QImage()
        img.loadFromData(e.blob_bytes(att["f"]) or b"")
        return att, img

    def test_photos_are_sent_the_right_way_up(self):
        for orientation, size, corners in ((1, (400, 300), ("red", "blue")), (3, (400, 300), ("blue", "red")),
                                           (6, (300, 400), ("red", "red")), (8, (300, 400), ("blue", "blue"))):
            turned_photo(self.path("photo%d.jpg" % orientation), orientation)
            self.b.sendFileUrl(self.path("photo%d.jpg" % orientation), "")
            att, img = self.arrived()
            self.assertEqual((img.width(), img.height()), size)
            self.assertEqual((att["w"], att["h"], att["mi"]), size + ("image/jpeg",))
            self.assertEqual((name(img.pixelColor(20, 20)), name(img.pixelColor(size[0] - 20, 20))), corners)
        # and so is my own picture
        self.b.setAvatar(self.path("photo6.jpg"))
        img = QImage()
        img.loadFromData(self.sim.engines[1].blob_bytes(self.sim.engines[1].profile["avatar"]))
        self.assertEqual((name(img.pixelColor(20, 20)), name(img.pixelColor(236, 20)), name(img.pixelColor(20, 236))),
                         ("red", "red", "blue"))

    def test_see_through_pictures(self):
        logo = QImage(200, 100, QImage.Format_ARGB32)
        logo.fill(QColor(0, 0, 0, 0))
        for x in range(60, 140):
            for y in range(30, 70):
                logo.setPixelColor(x, y, QColor("red"))
        # a retina file name must not change its size either
        logo.save(self.path("logo@2x.png"))
        self.b.sendFileUrl(self.path("logo@2x.png"), "")
        att, img = self.arrived()
        self.assertEqual((att["nm"], att["mi"], att["w"], att["h"]), ("logo@2x.png", "image/png", 200, 100))
        self.assertEqual((name(img.pixelColor(5, 5)), name(img.pixelColor(100, 50))), ("clear", "red"))
        # the small preview and my own picture are JPEGs: on white, not black
        img.loadFromData(bytes.fromhex(att["th"]))
        self.assertEqual(name(img.pixelColor(0, 0)), "white")
        self.b.setAvatar(self.path("logo@2x.png"))
        img.loadFromData(self.sim.engines[1].blob_bytes(self.sim.engines[1].profile["avatar"]))
        self.assertEqual((name(img.pixelColor(5, 5)), name(img.pixelColor(128, 128))), ("white", "red"))
        # an alpha channel that hides nothing: a JPEG, as before
        full = QImage(200, 100, QImage.Format_ARGB32)
        full.fill(QColor("red"))
        full.save(self.path("full.png"))
        self.b.sendFileUrl(self.path("full.png"), "")
        att, img = self.arrived()
        self.assertEqual((att["nm"], att["mi"], name(img.pixelColor(5, 5))), ("full.jpg", "image/jpeg", "red"))
        # too big as a PNG (noise does not compress): a JPEG on white
        noise = QImage(os.urandom(700 * 700 * 4), 700, 700, QImage.Format_ARGB32).copy()
        for x in range(60):
            for y in range(60):
                noise.setPixelColor(x, y, QColor(0, 0, 0, 0))
        noise.save(self.path("noise.png"))
        self.b.sendFileUrl(self.path("noise.png"), "")
        self.sim.run(20.0)
        att, img = self.arrived()
        self.assertEqual((att["mi"], name(img.pixelColor(20, 20))), ("image/jpeg", "white"))
        self.assertLess(att["sz"], B.PNG_MAX)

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

    def test_a_group_keeps_its_colour(self):
        # Python's own hash() differs at every start, so the expected colours are written out
        for cid, color in (("g:1234567:1", 0), ("g:1234567:2", 9), ("g:7654321:1", 4)):
            ch = {"id": cid, "title": "Radio club", "icon": ""}
            self.assertEqual(self.b.chat_identity(ch)[1], color)


if __name__ == "__main__":
    unittest.main()
