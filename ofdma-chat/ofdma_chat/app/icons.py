#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The app's line icons (24x24, drawn for this project) and the image provider that
paints them in any colour: image://icon/<name>?<rrggbb or aarrggbb>[&w=<stroke>]."""

import math

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer


def _poly(points):
    return "M" + " L".join("%.2f %.2f" % p for p in points) + " Z"


def _gear():
    pts = []
    for k in range(8):
        a = k * 45.0
        for r, d in ((7.3, -17), (9.6, -10), (9.6, 10), (7.3, 17)):
            t = math.radians(a + d)
            pts.append((12 + r * math.cos(t), 12 + r * math.sin(t)))
    return '<path d="%s"/><circle cx="12" cy="12" r="3"/>' % _poly(pts)


def _star(filled=False):
    pts = []
    for k in range(10):
        r = 9.5 if k % 2 == 0 else 4.2
        t = math.radians(-90 + 36 * k)
        pts.append((12 + r * math.cos(t), 12.6 + r * math.sin(t)))
    return '<path d="%s"%s/>' % (_poly(pts), ' fill="currentColor"' if filled else "")


DOT = '<circle cx="%s" cy="%s" r="%s" fill="currentColor" stroke="none"/>'

ICONS = {
    "send": '<path d="M3.5 11.5 L20.5 4 L14.5 20.5 L11.2 13 Z"/><path d="M11.2 13 L20.5 4"/>',
    "send-fill": '<path d="M3.5 11.5 L20.5 4 L14.5 20.5 L11.2 13 Z" fill="currentColor"/>',
    "mic": '<rect x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/>'
           '<path d="M12 18v3"/>',
    "attach": '<path d="M20 11.2 L12.4 18.8 a5 5 0 0 1 -7.1 -7.1 L13 4 a3.4 3.4 0 0 1 4.8 4.8 '
              'L10.3 16.3 a1.8 1.8 0 0 1 -2.6 -2.6 L14.4 7"/>',
    "smile": '<circle cx="12" cy="12" r="9"/><path d="M8.3 14.3 a4.6 4.6 0 0 0 7.4 0"/>'
             + DOT % (9, 9.8, 1.1) + DOT % (15, 9.8, 1.1),
    "search": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="M20 20 L15.8 15.8"/>',
    "more": DOT % (12, 5.5, 1.6) + DOT % (12, 12, 1.6) + DOT % (12, 18.5, 1.6),
    "more-h": DOT % (5.5, 12, 1.6) + DOT % (12, 12, 1.6) + DOT % (18.5, 12, 1.6),
    "back": '<path d="M15 5 L8 12 L15 19"/>',
    "forward-arrow": '<path d="M9 5 L16 12 L9 19"/>',
    "close": '<path d="M6 6 L18 18 M18 6 L6 18"/>',
    "check": '<path d="M5 12.5 L10 17 L19 7"/>',
    "check2": '<path d="M1.8 12.8 L6.5 17.2 L15.5 7"/><path d="M11.8 16.2 L12.8 17.2 L21.8 7"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5 V12 L15 14"/>',
    "pin": '<path d="M9 3.5 h6 M10 3.5 v6.2 L6.8 14 h10.4 L14 9.7 V3.5 M12 14 v6.5"/>',
    "reply": '<path d="M10 6.5 L4.5 12 L10 17.5"/><path d="M4.5 12 h9 a5.5 5.5 0 0 1 5.5 5.5 v1"/>',
    "forward": '<path d="M14 6.5 L19.5 12 L14 17.5"/><path d="M19.5 12 h-9 a5.5 5.5 0 0 0 -5.5 5.5 v1"/>',
    "copy": '<rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2.2"/>'
            '<path d="M15.5 8.5 V6.2 a2.2 2.2 0 0 0 -2.2 -2.2 H6.2 A2.2 2.2 0 0 0 4 6.2 v7.1 a2.2 2.2 0 0 0 2.2 2.2 h2.3"/>',
    "edit": '<path d="M4 20 h4 L19.3 8.7 a2.1 2.1 0 0 0 0 -3 l-1 -1 a2.1 2.1 0 0 0 -3 0 L4 16 Z"/><path d="M13.5 6.5 l4 4"/>',
    "trash": '<path d="M4 7 h16 M9.5 7 V4.5 h5 V7 M6.2 7 l0.9 12.5 a1.6 1.6 0 0 0 1.6 1.5 h6.6 a1.6 1.6 0 0 0 1.6 -1.5 L17.8 7"/>'
             '<path d="M10 11 v5.5 M14 11 v5.5"/>',
    "settings": _gear(),
    "palette": '<path d="M12 3 a9 9 0 1 0 0 18 c1.2 0 2 -0.8 2 -1.8 c0 -0.5 -0.2 -0.9 -0.5 -1.2 c-0.3 -0.3 -0.5 -0.7 -0.5 -1.2 '
               'c0 -1 0.8 -1.8 1.8 -1.8 H17 a4 4 0 0 0 4 -4 C21 6.6 17 3 12 3 Z"/>'
               + DOT % (7.5, 11, 1.3) + DOT % (10, 7.3, 1.3) + DOT % (14.6, 7.3, 1.3) + DOT % (17, 10.8, 1.3),
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5 a7.5 7.5 0 0 1 15 0"/>',
    "users": '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20 a6.5 6.5 0 0 1 13 0"/>'
             '<path d="M15.5 5 a3.5 3.5 0 0 1 0 7 M17.5 14.2 a6 6 0 0 1 4 5.8"/>',
    "user-plus": '<circle cx="10" cy="8" r="4"/><path d="M2.5 20.5 a7.5 7.5 0 0 1 13 -5"/><path d="M19 14 v6 M16 17 h6"/>',
    "signal": '<circle cx="12" cy="12" r="1.6" fill="currentColor"/><path d="M8.6 15.4 a4.8 4.8 0 0 1 0 -6.8 '
              'M15.4 8.6 a4.8 4.8 0 0 1 0 6.8 M5.6 18.4 a9 9 0 0 1 0 -12.8 M18.4 5.6 a9 9 0 0 1 0 12.8"/>',
    "antenna": '<path d="M12 10 V21 M8 21 h8"/><circle cx="12" cy="8" r="1.6" fill="currentColor"/>'
               '<path d="M8.8 11.2 a4.5 4.5 0 0 1 0 -6.4 M15.2 4.8 a4.5 4.5 0 0 1 0 6.4 M6 13.8 a8.4 8.4 0 0 1 0 -11.6 '
               'M18 2.2 a8.4 8.4 0 0 1 0 11.6"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="9" cy="9.5" r="1.8"/>'
             '<path d="M21 15.5 l-5 -5 L5.5 20"/>',
    "file": '<path d="M14 3 H7 a2 2 0 0 0 -2 2 v14 a2 2 0 0 0 2 2 h10 a2 2 0 0 0 2 -2 V8 Z"/><path d="M14 3 v5 h5"/>',
    "download": '<path d="M12 4 v11 M7 10.5 l5 5 5 -5 M5 20 h14"/>',
    "upload": '<path d="M12 16 V5 M7 9.5 l5 -5 5 5 M5 20 h14"/>',
    "play": '<path d="M8 5 v14 l11 -7 Z" fill="currentColor"/>',
    "pause": '<rect x="6.5" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none"/>'
             '<rect x="13.5" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',
    "plus": '<path d="M12 5 v14 M5 12 h14"/>',
    "minus": '<path d="M5 12 h14"/>',
    "camera": '<path d="M4 8 h3 l2 -3 h6 l2 3 h3 a1 1 0 0 1 1 1 v9.5 a1.5 1.5 0 0 1 -1.5 1.5 h-15 A1.5 1.5 0 0 1 3 18.5 V9 a1 1 0 0 1 1 -1 Z"/>'
              '<circle cx="12" cy="13" r="3.6"/>',
    "bell": '<path d="M6 16.5 V11 a6 6 0 0 1 12 0 v5.5 l1.8 1.8 H4.2 Z"/><path d="M10 21 h4"/>',
    "bell-off": '<path d="M6 16.5 V11 a6 6 0 0 1 9.5 -4.9 M18 10.5 v6 l1.8 1.8 H4.2"/><path d="M10 21 h4 M3.5 3.5 l17 17"/>',
    "poll": '<path d="M5 20 V11 M12 20 V4 M19 20 v-6"/>',
    "sticker": '<path d="M20.5 13 V6 a2.5 2.5 0 0 0 -2.5 -2.5 H6 A2.5 2.5 0 0 0 3.5 6 v12 A2.5 2.5 0 0 0 6 20.5 h7 Z"/>'
               '<path d="M13 20.5 v-5 a2.5 2.5 0 0 1 2.5 -2.5 h5"/>',
    "game": '<path d="M7 7 h10 a5 5 0 0 1 0 10 c-1.6 0 -2.6 -1 -3.4 -2 h-3.2 c-0.8 1 -1.8 2 -3.4 2 a5 5 0 0 1 0 -10 Z"/>'
            '<path d="M7.5 10 v4 M5.5 12 h4"/>' + DOT % (15.5, 11, 1.1) + DOT % (17.8, 13.2, 1.1),
    "dice": '<rect x="4" y="4" width="16" height="16" rx="3.5"/>' + DOT % (8.5, 8.5, 1.4) + DOT % (15.5, 8.5, 1.4)
            + DOT % (12, 12, 1.4) + DOT % (8.5, 15.5, 1.4) + DOT % (15.5, 15.5, 1.4),
    "sword": '<path d="M14.5 4 H20 V9.5 L10 19.5 L4.5 14 Z"/><path d="M7 16 l-3 3 M5 21 l-2 -2 M8.5 13 l2.5 2.5"/>',
    "chat": '<path d="M4 5.5 A1.5 1.5 0 0 1 5.5 4 h13 A1.5 1.5 0 0 1 20 5.5 v9 a1.5 1.5 0 0 1 -1.5 1.5 H9.5 L4 20.5 Z"/>',
    "chat-plus": '<path d="M4 5.5 A1.5 1.5 0 0 1 5.5 4 h13 A1.5 1.5 0 0 1 20 5.5 v9 a1.5 1.5 0 0 1 -1.5 1.5 H9.5 L4 20.5 Z"/>'
                 '<path d="M12 7 v6 M9 10 h6"/>',
    "phone": '<path d="M5.2 3.5 h3.3 l1.8 4.6 -2.4 1.5 a11.5 11.5 0 0 0 6.5 6.5 l1.5 -2.4 4.6 1.8 v3.3 a1.9 1.9 0 0 1 -2 1.9 '
             'A16.5 16.5 0 0 1 3.3 5.5 a1.9 1.9 0 0 1 1.9 -2 Z"/>',
    "phone-off": '<path d="M3 13.5 c5 -4.5 13 -4.5 18 0 l-2 2.5 -3.5 -1.2 v-2.4 a10.5 10.5 0 0 0 -7 0 v2.4 L5 16 Z" '
                 'fill="currentColor"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11 v5.5"/>' + DOT % (12, 7.8, 1.2),
    "leave": '<path d="M14.5 4 H18.5 a1.5 1.5 0 0 1 1.5 1.5 v13 a1.5 1.5 0 0 1 -1.5 1.5 H14.5"/>'
             '<path d="M10 8 l-4 4 4 4 M6 12 h10"/>',
    "crown": '<path d="M3.5 8 l4.2 4 4.3 -6.5 4.3 6.5 4.2 -4 -1.8 10.5 H5.3 Z"/>',
    "star": _star(),
    "star-fill": _star(True),
    "shield": '<path d="M12 3 l7.5 2.8 v6 c0 4.7 -3.2 7.9 -7.5 9.2 C7.7 19.7 4.5 16.5 4.5 11.8 v-6 Z"/>',
    "arrow-down": '<path d="M12 4.5 v15 M6 13.5 l6 6 6 -6"/>',
    "arrow-up": '<path d="M12 19.5 v-15 M6 10.5 l6 -6 6 6"/>',
    "chevron-down": '<path d="M6 9 l6 6 6 -6"/>',
    "chevron-up": '<path d="M6 15 l6 -6 6 6"/>',
    "chevron-right": '<path d="M9 6 l6 6 -6 6"/>',
    "at": '<circle cx="12" cy="12" r="3.8"/><path d="M15.8 12 v1.4 a2.6 2.6 0 0 0 5.2 0 V12 a9 9 0 1 0 -3.6 7.2"/>',
    "volume": '<path d="M4 9.5 h3.5 l5 -4.5 v14 l-5 -4.5 H4 Z"/><path d="M16 9 a4.2 4.2 0 0 1 0 6 M18.6 6.4 a8 8 0 0 1 0 11.2"/>',
    "volume-off": '<path d="M4 9.5 h3.5 l5 -4.5 v14 l-5 -4.5 H4 Z"/><path d="M16 9.5 l5 5 M21 9.5 l-5 5"/>',
    "sliders": '<path d="M4 6.5 h9 M17 6.5 h3 M4 12 h3 M11 12 h9 M4 17.5 h11 M19 17.5 h1"/>'
               '<circle cx="15" cy="6.5" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17.5" r="2"/>',
    "grid": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/>'
            '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
    "eye": '<path d="M2.5 12 C5 7 8.3 5 12 5 s7 2 9.5 7 C19 17 15.7 19 12 19 S5 17 2.5 12 Z"/><circle cx="12" cy="12" r="3"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5 V7.5 a4 4 0 0 1 8 0 v3"/>',
    "refresh": '<path d="M19.5 12 a7.5 7.5 0 1 1 -2.2 -5.3 M19.5 4 v4.5 H15"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5 v2 M12 19.5 v2 M2.5 12 h2 M19.5 12 h2 M5.3 5.3 l1.4 1.4 '
           'M17.3 17.3 l1.4 1.4 M5.3 18.7 l1.4 -1.4 M17.3 6.7 l1.4 -1.4"/>',
    "moon": '<path d="M19.5 14.5 A8 8 0 0 1 9.5 4.5 a8 8 0 1 0 10 10 Z"/>',
    "wave": '<path d="M2 12 h2.5 l2 -6 3 12 3 -15 3 15 2.5 -9 1.5 3 H22"/>',
    "hash": '<path d="M9 4 L7 20 M17 4 l-2 16 M4.5 9 h16 M3.5 15 h16"/>',
    "heart": '<path d="M12 20 C5 15.5 3 12.2 3 9 a4.5 4.5 0 0 1 9 -1.2 A4.5 4.5 0 0 1 21 9 c0 3.2 -2 6.5 -9 11 Z"/>',
    "folder": '<path d="M3.5 6.5 A1.5 1.5 0 0 1 5 5 h4.5 l2 2.5 H19 a1.5 1.5 0 0 1 1.5 1.5 v9 A1.5 1.5 0 0 1 19 19.5 H5 '
              'A1.5 1.5 0 0 1 3.5 18 Z"/>',
    "link": '<path d="M10 14 a4 4 0 0 0 5.7 0 l3 -3 a4 4 0 0 0 -5.7 -5.7 l-1 1 M14 10 a4 4 0 0 0 -5.7 0 l-3 3 '
            'a4 4 0 0 0 5.7 5.7 l1 -1"/>',
    "mesh": '<circle cx="12" cy="4.5" r="2"/><circle cx="4.5" cy="10" r="2"/><circle cx="19.5" cy="10" r="2"/>'
            '<circle cx="7.5" cy="19" r="2"/><circle cx="16.5" cy="19" r="2"/>'
            '<path d="M10.4 5.7 L6.1 8.8 M13.6 5.7 l4.3 3.1 M5.3 11.9 l1.4 5.2 M18.7 11.9 l-1.4 5.2 M9.5 19 h5 '
            'M6.3 10.6 l11.4 0 M12 6.5 L8.3 17.1 M12 6.5 l3.7 10.6"/>',
}

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" '
       'stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" color="{c}">{body}</svg>')


def svg_for(name, color="#000000", width=1.8):
    body = ICONS.get(name, ICONS["info"]).replace("currentColor", color)
    return SVG.format(c=color, w=width, body=body)


class IconProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.cache = {}

    def requestImage(self, ident, size, requested):
        name, _, q = ident.partition("?")
        color, width = "#000000", 1.8
        for part in q.split("&"):
            if part.startswith("w="):
                try:
                    width = float(part[2:])
                except ValueError:
                    pass
            elif part:
                c = QColor("#" + part.lstrip("#"))
                if c.isValid():
                    color = c.name(QColor.HexArgb) if c.alpha() < 255 else c.name()
        w = requested.width() if requested.width() > 0 else 48
        h = requested.height() if requested.height() > 0 else w
        key = (name, color, width, w, h)
        img = self.cache.get(key)
        if img is None:
            col = QColor(color)
            svg = svg_for(name, col.name(), width)
            r = QSvgRenderer(QByteArray(svg.encode()))
            img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.setOpacity(col.alphaF())
            r.render(p)
            p.end()
            if len(self.cache) > 600:
                self.cache.clear()
            self.cache[key] = img
        return img
