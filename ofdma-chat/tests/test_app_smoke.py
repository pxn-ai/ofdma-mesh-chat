#!/usr/bin/env python3
"""Smoke test of the chat app: runs the demo (four bot stations, no radio)
off screen, visits every screen, panel, theme and effect through the app's
--script automation, records a voice note, makes and takes voice calls with the
demo bots, and fails on any QML warning or Python error.

Needs PySide6; skipped without it. Takes about 40 s.

    python3 tests/test_app_smoke.py
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

THEMES = ["Daylight", "Aurora", "Sunset", "Ocean", "Terminal", "Rose", "Mono", "Midnight"]
PAGES = ["Appearance", "ThemeEditor", "Sounds", "ChatSettings", "Network", "RadioStats", "Profile"]
EFFECTS = ["confetti", "hearts", "fire", "stars", "fireworks", "rocket"]

# lines that are noise from the platform, not from our code
IGNORE = re.compile(r"pipewire|PulseAudio|QSoundEffect|FFmpeg|qt\.multimedia|propagateSizeHints|"
                    r"QFont::|fontconfig|xkbcommon|libEGL|MESA|QRhi|Fontconfig|qt\.qpa")
# what counts as a problem
BAD = re.compile(r"\.qml:\d+|qrc:|TypeError|ReferenceError|Traceback|Error:|Unable to assign|"
                 r"Cannot read property|is not a function|Binding loop|QML \w+: ")


try:  # the Game Hub part needs the game core library (games/core/build.sh)
    sys.path.insert(0, ROOT)
    from ofdma_chat.games import cores as _cores
    GAMES = _cores.available()
except Exception:
    GAMES = False

CALLSCREEN = "__import__('PySide6.QtCore', fromlist=['QObject']) and win.findChild(__import__('PySide6.QtCore', fromlist=['QObject']).QObject, 'callScreen')"


def script():
    t = [3.0]
    steps = []

    def at(dt, action, arg=""):
        t[0] += dt
        steps.append([round(t[0], 2), action, arg])

    at(0.0, "py", "backend.finishSetup('Tester', 'smoke test', 3)")
    at(1.5, "openGroup")
    for panel in ["emoji", "stickers", "attach", "poll"]:
        at(0.4, "ui", panel)
    at(0.4, "ui", "search")
    at(0.4, "ui", "type:hello **bold** _it_ ~st~ `code` https://example.org @Mira")
    at(0.3, "send", "Smoke test message with **bold** and a link https://example.org")
    at(0.6, "ui", "menuLast")
    at(0.4, "ui", "reactLast")
    # a voice note (the fake microphone talks)
    at(0.4, "py", "assert backend.startRecording()")
    at(1.6, "py", "backend.stopRecording(True)")
    at(0.4, "py", "assert backend.startRecording()")
    at(0.6, "py", "backend.stopRecording(False)")
    at(0.4, "info")
    at(0.6, "closeSheet")
    at(0.4, "sheet", "Settings")
    for page in PAGES:
        at(0.5, "push", page)
    at(0.5, "closeSheet")
    at(0.4, "sheet", "NewGroup")
    at(0.5, "pageSet", "step=1")
    at(0.4, "closeSheet")
    at(0.4, "openDirectIndex", "0")
    at(0.6, "info")
    at(0.8, "closeSheet")
    # voice calls with the demo bots: call one, it answers, put the call aside, mute, end;
    # another one calls, answer, end
    at(0.3, "py", "backend.openChat(engine.open_direct(demo.bots[0].e.iid))")
    at(0.5, "py", "backend.startCall('')")
    at(0.8, "py", "assert backend.call['state'] in ('calling', 'ringing'), backend.call")
    at(5.0, "py", "assert backend.call['state'] == 'active', backend.call")
    at(0.3, "py", CALLSCREEN + ".setProperty('minimised', True)")
    at(0.6, "py", CALLSCREEN + ".setProperty('minimised', False)")
    at(0.3, "py", "backend.muteCall(True)")
    at(0.4, "py", "backend.endCall()")
    at(0.4, "py", "assert backend.call['state'] == 'ended', backend.call")
    at(3.0, "py", "assert backend.call['state'] == 'idle', backend.call")
    at(0.3, "py", "assert demo.call_me(1) == ''")
    at(1.2, "py", "assert backend.call['state'] == 'incoming', backend.call")
    at(0.2, "py", "backend.acceptCall()")
    at(1.5, "py", "assert backend.call['state'] == 'active' and backend.call['jitter'] >= 0, backend.call")
    at(0.3, "py", "backend.endCall()")
    at(3.0, "py", "assert backend.call['state'] == 'idle', backend.call")
    for th in THEMES:
        at(0.35, "theme", th)
    for fx in EFFECTS:
        at(0.5, "effect", fx)
    at(0.5, "resize", "700x800")
    at(0.6, "close")
    at(0.5, "openIndex", "0")
    at(0.6, "resize", "1280x800")
    at(0.5, "toast", "Toast")
    at(0.8, "close")
    # Game Hub: a Ludo lobby with the computer in three seats, a few moves, spectator
    # chat; then an arena match driven from the keyboard, ended, and its replay
    if GAMES:
        at(0.5, "openGroup")
        at(0.5, "sheet", "GameHub")
        at(0.6, "closeSheet")
        at(0.3, "game", "ludo")
        at(0.5, "gameAi", "3")
        at(0.3, "py", "games.setOption('safe_squares', 0); games.setOption('move_timer_s', 30)")
        at(0.5, "gameStart")
        at(0.8, "py", "games.roll()")
        at(0.6, "py", "c = games.gm.joined[games._room]; c.ludo_my_turn() and c.core.phase == 1 and games.move(c.core.legal()[0])")
        at(0.3, "py", "games.say('nice <b>move</b>'); games.react('🔥')")
        at(2.0, "gameClose")
        at(0.4, "py", "mid = [m for m in games.gm.hosting][0]; games.fromCard(mid, False)")
        at(0.6, "gameClose")
        at(0.3, "game", "arena")
        at(0.5, "gameAi", "4")
        at(0.4, "gameStart")
        at(3.6, "gameKey", "up=1")
        at(0.1, "gameKey", "fire=1")
        at(0.6, "gameKey", "left=1")
        at(0.5, "gameKey", "left=0")
        at(0.5, "gameKey", "up=0")
        at(0.1, "gameKey", "fire=0")
        at(0.3, "py", "h = [h for h in games.gm.hosting.values() if h.game == 'arena'][0]; h.finish({'winner': 0, 'teams': False}); print('ARENA ticks', h.core.tick)")
        at(1.0, "py", "games.shareReplay(backend.current)")
        at(0.6, "py", "games.playReplay([m for m, h in games.gm.hosting.items() if h.game == 'arena'][0]); games.replaySpeed(4)")
        at(2.0, "gameClose")
        at(0.4, "sheet", "GameHub")
        at(0.6, "closeSheet")
        # watching a match another station hosts: follow camera, next vehicle, free camera,
        # zoom, minimap, whole arena, then a knockout replay and back to live
        at(0.3, "py", "games._smoke_mid = demo.bot_game(1, 'arena', backend.current, players=5, "
                      "shrink_start_s=2, shrink_len_s=6, time_limit_s=40)")
        at(1.0, "py", "games.fromCard(games._smoke_mid, False)")
        at(3.5, "py", "assert games._cam_props()['mode'] == 'follow', games._cam_props()")
        at(0.5, "py", "games.followStep(1); games.zoomBy(1.3)")
        at(0.8, "py", "games.setCamera('free'); games.panBy(-200, 120); games.zoomBy(1.4); games.minimapClicked(0.7, 0.6)")
        at(0.8, "py", "games.setCamera('arena'); games.zoomBy(0.8); games.followSeat(2)")
        at(16.0, "py", "print('SPECTATOR', games._cam_props(), games._kill_feed(), games._knockouts()); "
                      "assert games._kill_feed() and games._knockouts(), 'no knockouts seen'")
        at(0.3, "py", "games.setAutoReplay(False); ko = games._knockouts(); ko and games.playKnockout(ko[0]['i']); "
                      "assert not ko or games._ko_props()['active']")
        at(1.5, "py", "games.stopKnockout(); games.setAutoReplay(True)")
        at(0.5, "gameClose")
        # its host shares the replay in the chat: it plays from the message
        at(0.3, "py", "gm = demo.bots[1].games; h = gm.hosting[games._smoke_mid]; "
                      "h.state == 'ended' or h.finish({'winner': 0, 'teams': False}); "
                      "games._smoke_key = '%d:%d' % gm.share_replay(backend.current, h.id)[1:]")
        at(1.5, "py", "games.playReplay(games._smoke_key); "
                      "assert games._replay and games.room['title'].endswith('(replay)'), games.room; games.replaySpeed(4)")
        at(1.0, "gameClose")
    at(1.5, "quit")
    return steps


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class AppSmoke(unittest.TestCase):
    def test_every_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.json")
            with open(path, "w") as f:
                json.dump(script(), f)
            env = dict(os.environ)
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
            env["OFDMA_FAKE_MIC"] = "1"  # voice notes and calls without audio devices
            env["OFDMA_FAKE_SPEAKER"] = "1"
            env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
            p = subprocess.run([sys.executable, "-m", "ofdma_chat.app.main", "--demo", "--seed", "3",
                                "--data", os.path.join(tmp, "data"), "--script", path],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
            out = (p.stdout or "") + (p.stderr or "")
            problems = [ln for ln in out.splitlines() if BAD.search(ln) and not IGNORE.search(ln)]
            if p.returncode != 0 or problems:
                print(out[-6000:])
            self.assertEqual(p.returncode, 0, "the app exited with %d" % p.returncode)
            self.assertEqual(problems, [], "QML or Python problems:\n" + "\n".join(problems[:40]))


if __name__ == "__main__":
    unittest.main()
