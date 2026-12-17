#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""OFDMA Chat, the desktop app.

    python -m ofdma_chat.app.main --station 2          # talk to the MAC of station 2
    python -m ofdma_chat.app.main --demo               # try it with four bot stations

The station's MAC (the GNU Radio flowgraph, real radio or Fake Air) must run on
the same computer; the app reaches it on tcp://127.0.0.1:56100+station."""

import argparse
import json
import os
import sys
import time


def default_data_dir(tag):
    base = os.environ.get("OFDMA_CHAT_HOME") or os.path.join(os.path.expanduser("~"), ".ofdma-chat")
    return os.path.join(base, tag)


def parse(argv):
    ap = argparse.ArgumentParser(prog="ofdma-chat", description=__doc__.split("\n\n")[0])
    ap.add_argument("--station", type=int, default=None, help="station id of the local MAC (0..4)")
    ap.add_argument("--host", default="127.0.0.1", help="computer running the MAC (default this one)")
    ap.add_argument("--port", type=int, default=None, help="MAC app port (default 56100 + station)")
    ap.add_argument("--demo", action="store_true", help="no radio: chat with four bot stations")
    ap.add_argument("--data", default=None, help="data folder (default ~/.ofdma-chat/<station or demo>)")
    ap.add_argument("--name", default=None, help="set my name")
    ap.add_argument("--theme", default=None, help="start with this theme")
    ap.add_argument("--size", default="1280x800", help="window size WxH")
    ap.add_argument("--screenshot", default=None, help="save a picture of the window and quit")
    ap.add_argument("--after", type=float, default=6.0, help="seconds before --screenshot")
    ap.add_argument("--script", default=None, help="JSON list of [seconds, action, arg] steps for the UI; "
                                                   "action 'shot' saves a picture to arg, 'quit' ends")
    ap.add_argument("--seed", type=int, default=None, help="demo randomness")
    a = ap.parse_args(argv)
    if a.station is None and not a.demo:
        ap.error("give --station N (the MAC of this computer's radio) or --demo")
    return a


def app_icon():
    from PySide6.QtGui import QIcon, QImage, QPainter, QLinearGradient, QColor, QPen
    from PySide6.QtCore import Qt, QRectF, QPointF
    icon = QIcon()
    for size in (16, 32, 64, 128, 256, 512):
        img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        s = size / 64.0
        g = QLinearGradient(0, 0, size, size)
        g.setColorAt(0, QColor("#6d7dff"))
        g.setColorAt(1, QColor("#22d3ee"))
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 15 * s, 15 * s)
        # five stations in a mesh
        import math
        pts = [QPointF(32 * s + 17 * s * math.cos(math.radians(-90 + 72 * k)),
                       34 * s + 17 * s * math.sin(math.radians(-90 + 72 * k))) for k in range(5)]
        p.setPen(QPen(QColor(255, 255, 255, 150), max(1.0, 2.2 * s)))
        for i in range(5):
            for j in range(i + 1, 5):
                p.drawLine(pts[i], pts[j])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        for q in pts:
            p.drawEllipse(q, 5 * s, 5 * s)
        p.end()
        icon.addPixmap(__import__("PySide6.QtGui", fromlist=["QPixmap"]).QPixmap.fromImage(img))
    return icon


def main(argv=None):
    args = parse(sys.argv[1:] if argv is None else argv)
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QUrl, QTimer, QMetaObject, Q_ARG, QCoreApplication, Qt
    from PySide6.QtGui import QFont, QFontDatabase
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from ..engine import ChatEngine
    from ..store import Store
    from .backend import Backend
    from .icons import IconProvider
    from .prefs import Prefs
    from .sounds import ensure as ensure_sounds
    from .theme import Theme

    QCoreApplication.setOrganizationName("OFDMA")
    QCoreApplication.setApplicationName("OFDMA Chat")
    QQuickStyle.setStyle("Basic")
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(app_icon())
    if sys.platform.startswith("linux"):
        fams = QFontDatabase.families()
        for fam in ("Inter", "Noto Sans", "DejaVu Sans"):
            if fam in fams:
                f = QFont(fam)
                f.setPointSizeF(10.5)
                app.setFont(f)
                break

    tag = "demo" if args.demo else "station%d" % args.station
    data = os.path.abspath(args.data or default_data_dir(tag))
    os.makedirs(data, exist_ok=True)

    demo = None
    if args.demo:
        from .demo import Demo
        demo = Demo(data, seed=args.seed)
        transport = demo.transport
    else:
        from ..mac_client import MacClient
        port = args.port or 56100 + args.station
        transport = MacClient(host=args.host, port=port, ports=[1, 2, 3, 4, 5], name="chat", radio=True)

    store = Store(os.path.join(data, "chat.db"))
    log_path = os.path.join(data, "chat.log")
    logf = open(log_path, "a", buffering=1)

    def log(s):
        logf.write("%s %s\n" % (time.strftime("%H:%M:%S"), s))

    engine = ChatEngine(store, transport, blob_dir=os.path.join(data, "files"), log=log)
    if args.name:
        engine.set_profile(name=args.name)
    if demo is not None:
        demo.attach_me(engine)

    theme = Theme(data)
    if args.theme:
        theme.apply(args.theme)
    prefs = Prefs(data)
    sounds = ensure_sounds(data)
    backend = Backend(engine, theme, sounds, data, demo=demo, prefs=prefs)
    from PySide6.QtQml import qmlRegisterType
    from .games_ui import GameHub, ArenaView, ArenaMinimap, LudoBoard
    games = GameHub(backend, engine, data)  # without the game core library it only says so
    qmlRegisterType(ArenaView, "OfdmaGames", 1, 0, "ArenaView")
    qmlRegisterType(LudoBoard, "OfdmaGames", 1, 0, "LudoBoard")
    qmlRegisterType(ArenaMinimap, "OfdmaGames", 1, 0, "ArenaMinimap")
    from .render3d import Dice3D
    qmlRegisterType(Dice3D, "OfdmaGames", 1, 0, "Dice3D")

    qml = QQmlApplicationEngine()
    qml.addImageProvider("thumb", backend.thumbs)
    qml.addImageProvider("icon", IconProvider())
    ctx = qml.rootContext()
    ctx.setContextProperty("Backend", backend)
    ctx.setContextProperty("Games", games)
    ctx.setContextProperty("Theme", theme.map)
    ctx.setContextProperty("Themes", theme)
    ctx.setContextProperty("Prefs", prefs.map)
    try:
        w, h = (int(x) for x in args.size.lower().split("x"))
    except ValueError:
        w, h = 1280, 800
    ctx.setContextProperty("StartSize", {"w": w, "h": h})
    qml_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml")
    qml.load(QUrl.fromLocalFile(os.path.join(qml_dir, "Main.qml")))
    if not qml.rootObjects():
        print("The window could not be built (QML errors above).")
        return 1
    win = qml.rootObjects()[0]

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app.windowIcon())
        tray.setToolTip("OFDMA Chat")
        tray.activated.connect(lambda *_: (win.show(), win.raise_(), win.requestActivate()))
        tray.show()

    def on_incoming(cid, title, text, color, initials, avatar):
        if tray is not None and prefs.get("desktopNotify") and not win.isActive():
            tray.showMessage(title, text if prefs.get("notifyPreview") else "New message",
                             app.windowIcon(), 4000)
    backend.incoming.connect(on_incoming)
    backend.start()

    def shot(path):
        img = win.grabWindow()
        img.save(path)
        print("saved", path, img.width(), "x", img.height(), flush=True)

    steps = []
    if args.script:
        with open(args.script) as f:
            steps = json.load(f)
    if args.screenshot:
        steps.append([args.after, "shot", args.screenshot])
        steps.append([args.after + 0.3, "quit", ""])
    for t, action, arg in steps:
        def run(action=action, arg=arg):
            if action == "shot":
                shot(arg)
            elif action == "quit":
                app.quit()
            elif action == "py":
                exec(arg, {"backend": backend, "engine": engine, "demo": demo, "app": app, "win": win, "games": games})
            else:
                QMetaObject.invokeMethod(win, "automate", Q_ARG("QVariant", action), Q_ARG("QVariant", arg))
        # precise: a coarse timer may fire a step a minute in up to 3 s off, which
        # bunches steps that are meant to be apart
        timer = QTimer(app)
        timer.setSingleShot(True)
        timer.setTimerType(Qt.TimerType.PreciseTimer)
        timer.timeout.connect(run)
        timer.start(int(float(t) * 1000))

    rc = app.exec()
    # tear the window down before the objects it binds to
    import shiboken6
    backend.timer.stop()
    backend.slow.stop()
    shiboken6.delete(qml)
    try:
        transport.close()
    except Exception:
        pass
    store.close() if hasattr(store, "close") else None
    logf.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
