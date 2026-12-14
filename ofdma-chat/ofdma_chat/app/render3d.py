#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Small 3D helpers for the game screens, all drawn with QPainter.

- Dice3D: a real cube (rotations, light, pips) that QML spins while it rolls.
- LudoCamera: projects the Ludo board plane (in cells) onto the screen with a tilted
  perspective camera, so the board can be drawn as a slab and the tokens as upright pawns.
- draw_pawn: a shaded Ludo pawn standing at a screen point.
"""

import math

from PySide6.QtCore import Property, QPointF, Signal, Qt
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QRadialGradient)
from PySide6.QtQuick import QQuickPaintedItem


# ---------------------------------------------------------------------- 3x3 maths
def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return ((1, 0, 0), (0, c, -s), (0, s, c))


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, 0, s), (0, 1, 0), (-s, 0, c))


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _app(m, v):
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


def _add(*vs):
    return tuple(sum(c) for c in zip(*vs))


def _scale(v, k):
    return (v[0] * k, v[1] * k, v[2] * k)


# ---------------------------------------------------------------------- the die
# number, outward normal, and the face's own u / v axes (y is up)
_FACES = [
    (1, (0, 0, 1), (1, 0, 0), (0, 1, 0)),
    (6, (0, 0, -1), (-1, 0, 0), (0, 1, 0)),
    (3, (1, 0, 0), (0, 0, -1), (0, 1, 0)),
    (4, (-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    (2, (0, 1, 0), (1, 0, 0), (0, 0, -1)),
    (5, (0, -1, 0), (1, 0, 0), (0, 0, 1)),
]
_PIPS = {
    1: [(0, 0)],
    2: [(-0.5, 0.5), (0.5, -0.5)],
    3: [(-0.5, 0.5), (0, 0), (0.5, -0.5)],
    4: [(-0.5, 0.5), (0.5, 0.5), (-0.5, -0.5), (0.5, -0.5)],
    5: [(-0.5, 0.5), (0.5, 0.5), (0, 0), (-0.5, -0.5), (0.5, -0.5)],
    6: [(-0.5, 0.5), (0.5, 0.5), (-0.5, 0), (0.5, 0), (-0.5, -0.5), (0.5, -0.5)],
}
# turns that bring each number's face towards the viewer
_FACE_UP = {1: _rx(0), 6: _ry(math.pi), 3: _ry(-math.pi / 2), 4: _ry(math.pi / 2),
            2: _rx(math.pi / 2), 5: _rx(-math.pi / 2)}
_POSE = _mul(_rx(math.radians(24)), _ry(math.radians(-32)))  # shows the front, top and right faces
_LIGHT = (-0.38, 0.72, 0.58)


def _prop(kind, name, default):
    """A notifying Qt property that repaints."""
    sig = Signal()
    attr = "_" + name

    def get(self):
        return getattr(self, attr, default)

    def set_(self, v):
        if getattr(self, attr, default) != v:
            setattr(self, attr, v)
            getattr(self, name + "Changed").emit()
            self.update()
    return sig, Property(kind, get, set_, notify=sig)


class Dice3D(QQuickPaintedItem):
    """A die drawn as a lit cube. value is the number facing the viewer; rx, ry, rz
    (degrees) are an extra spin that QML animates down to 0 while it rolls."""
    valueChanged, value = _prop(int, "value", 1)
    rxChanged, rx = _prop(float, "rx", 0.0)
    ryChanged, ry = _prop(float, "ry", 0.0)
    rzChanged, rz = _prop(float, "rz", 0.0)
    tintChanged, tint = _prop(QColor, "tint", QColor("#ffffff"))
    pipColorChanged, pipColor = _prop(QColor, "pipColor", QColor("#0f172a"))
    edgeColorChanged, edgeColor = _prop(QColor, "edgeColor", QColor(0, 0, 0, 0))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)

    def paint(self, p):
        w, h = self.width(), self.height()
        s = min(w, h) * 0.27
        cx, cy = w / 2, h / 2
        val = min(6, max(1, int(self.value)))
        spin = _mul(_rx(math.radians(self.rx)), _mul(_ry(math.radians(self.ry)), _rz(math.radians(self.rz))))
        m = _mul(_POSE, _mul(spin, _FACE_UP[val]))
        f = 7.0

        def proj(v):
            x, y, z = _app(m, v)
            k = f / (f - z)
            return QPointF(cx + x * s * k, cy - y * s * k), z

        p.setRenderHint(QPainter.Antialiasing)
        tint = QColor(self.tint)
        faces = []
        for num, n, u, v in _FACES:
            nn = _app(m, n)
            if nn[2] <= 0.015:
                continue
            corners = [_add(n, _scale(u, a), _scale(v, b)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            pts = [proj(c)[0] for c in corners]
            depth = sum(_app(m, c)[2] for c in corners) / 4
            lam = max(0.0, nn[0] * _LIGHT[0] + nn[1] * _LIGHT[1] + nn[2] * _LIGHT[2])
            faces.append((depth, num, n, u, v, pts, lam, nn))
        faces.sort(key=lambda t: t[0])
        rr = s * 0.2  # rounding of the cube's edges
        for depth, num, n, u, v, pts, lam, nn in faces:
            shade = 0.8 + 0.26 * lam
            col = QColor.fromRgbF(min(1, tint.redF() * shade), min(1, tint.greenF() * shade),
                                  min(1, tint.blueF() * shade), 1)
            poly = QPolygonF(pts)
            p.setPen(QPen(col, rr, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            g = QLinearGradient(pts[3], pts[1])
            g.setColorAt(0, col.lighter(108))
            g.setColorAt(1, col.darker(106))
            p.setBrush(g)
            p.drawPolygon(poly)
            # pips: little dents, darker at the top edge
            pip = QColor(self.pipColor)
            for a, b in _PIPS[num]:
                c3 = _add(n, _scale(u, a), _scale(v, b))
                c0 = proj(c3)[0]
                au = proj(_add(c3, _scale(u, 0.19)))[0] - c0
                av = proj(_add(c3, _scale(v, 0.19)))[0] - c0
                ring = QPolygonF([c0 + au * math.cos(t * math.pi / 10) + av * math.sin(t * math.pi / 10)
                                  for t in range(20)])
                p.setPen(Qt.NoPen)
                p.setBrush(pip)
                p.drawPolygon(ring)
                hi = QPolygonF([c0 + (au * math.cos(t * math.pi / 10) + av * math.sin(t * math.pi / 10)) * 0.55
                                - av * 0.25 for t in range(20)])
                p.setBrush(QColor(255, 255, 255, 40))
                p.drawPolygon(hi)
        # a soft gloss on the face that looks at the light most
        if faces:
            top = max(faces, key=lambda t: t[6])
            pts = top[5]
            c = QPointF(sum(q.x() for q in pts) / 4, sum(q.y() for q in pts) / 4)
            g = QRadialGradient(c - QPointF(s * 0.25, s * 0.3), s * 1.1)
            g.setColorAt(0, QColor(255, 255, 255, 70))
            g.setColorAt(1, QColor(255, 255, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawPolygon(QPolygonF(pts))


# ---------------------------------------------------------------------- the Ludo camera
class LudoCamera:
    """Board cells (u, v in 0..15, h up) to screen points, through a tilted perspective camera."""
    TILT = math.radians(33)
    DIST = 27.0
    FRAME = 0.45   # wooden frame around the 15x15 board, in cells
    THICK = 0.75   # slab thickness

    def __init__(self, w, h):
        self.c, self.s = math.cos(self.TILT), math.sin(self.TILT)
        self.k, self.ox, self.oy = 1.0, 0.0, 0.0
        lo, hi = -self.FRAME, 15 + self.FRAME
        pts = [self._raw(u, v, hh) for u in (lo, hi) for v in (lo, hi) for hh in (-self.THICK - 0.4, 0, 1.4)]
        x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
        y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
        k = min(w / (x1 - x0), h / (y1 - y0))
        self.k = k
        self.ox = (w - (x0 + x1) * k) / 2
        self.oy = (h - (y0 + y1) * k) / 2

    def _raw(self, u, v, hh):
        x, y = u - 7.5, v - 7.5
        d = self.DIST - (y * self.s + hh * self.c)
        f = self.DIST / d
        return x * f, (y * self.c - hh * self.s) * f

    def pt(self, u, v, hh=0.0):
        x, y = self._raw(u, v, hh)
        return QPointF(self.ox + x * self.k, self.oy + y * self.k)

    def unit(self, u, v):
        """Screen pixels per board cell near (u, v)."""
        y = v - 7.5
        return self.k * self.DIST / (self.DIST - y * self.s)

    def quad(self, u0, v0, u1, v1, hh=0.0):
        return QPolygonF([self.pt(u0, v0, hh), self.pt(u1, v0, hh), self.pt(u1, v1, hh), self.pt(u0, v1, hh)])

    def circle(self, u, v, r, hh=0.0, n=28):
        return QPolygonF([self.pt(u + r * math.cos(2 * math.pi * i / n), v + r * math.sin(2 * math.pi * i / n), hh)
                          for i in range(n)])


# ---------------------------------------------------------------------- the pawn
def draw_pawn(p, base, k, color, lift=0.0, squash=0.38, glow=0.0):
    """A pawn standing on `base` (screen point on the board), k pixels per cell, raised `lift` pixels."""
    col = QColor(color)
    dark, light = col.darker(185), col.lighter(150)
    # shadow on the board, smaller and fainter while it is in the air
    sh = max(0.35, 1.0 - lift / (k * 2.2))
    p.setPen(Qt.NoPen)
    for i, a in enumerate((26, 34, 46)):
        r = (0.36 - i * 0.05) * k * sh
        p.setBrush(QColor(0, 0, 0, int(a * sh)))
        p.drawEllipse(base + QPointF(k * 0.06, k * 0.03), r, r * squash)
    b = base - QPointF(0, lift)
    if glow > 0:
        g = QRadialGradient(b - QPointF(0, k * 0.4), k * 0.75)
        g.setColorAt(0, QColor(255, 255, 255, int(110 * glow)))
        g.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(g)
        p.drawEllipse(b - QPointF(0, k * 0.4), k * 0.75, k * 0.75)
    side = QLinearGradient(b - QPointF(k * 0.3, 0), b + QPointF(k * 0.3, 0))
    side.setColorAt(0.0, light)
    side.setColorAt(0.35, col)
    side.setColorAt(1.0, dark)
    edge = QPen(col.darker(240), max(1.0, k * 0.022))
    # base disc: rim then top
    br, bh = 0.31 * k, 0.31 * k * squash
    p.setPen(edge)
    p.setBrush(side)
    rim = QPainterPath()
    rim.moveTo(b + QPointF(-br, -k * 0.07))
    rim.lineTo(b + QPointF(-br, 0))
    rim.arcTo(b.x() - br, b.y() - bh, 2 * br, 2 * bh, 180, 180)
    rim.lineTo(b + QPointF(br, -k * 0.07))
    rim.closeSubpath()
    p.drawPath(rim)
    p.drawEllipse(b - QPointF(0, k * 0.07), br, bh)
    # body: a flared cone up to the neck
    y0, y1 = b.y() - k * 0.08, b.y() - k * 0.6
    w0, w1 = 0.24 * k, 0.085 * k
    body = QPainterPath()
    body.moveTo(b.x() - w0, y0)
    body.cubicTo(b.x() - w0 * 0.55, y0 - k * 0.12, b.x() - w1, y1 + k * 0.22, b.x() - w1, y1)
    body.lineTo(b.x() + w1, y1)
    body.cubicTo(b.x() + w1, y1 + k * 0.22, b.x() + w0 * 0.55, y0 - k * 0.12, b.x() + w0, y0)
    body.arcTo(b.x() - w0, y0 - w0 * squash, 2 * w0, 2 * w0 * squash, 0, -180)
    body.closeSubpath()
    p.drawPath(body)
    # collar
    p.drawEllipse(QPointF(b.x(), y1), k * 0.16, k * 0.16 * squash)
    # head: a lit sphere
    hc = QPointF(b.x(), y1 - k * 0.17)
    hr = k * 0.19
    g = QRadialGradient(hc - QPointF(hr * 0.38, hr * 0.42), hr * 1.35)
    g.setColorAt(0.0, QColor(255, 255, 255, 235))
    g.setColorAt(0.18, light)
    g.setColorAt(0.6, col)
    g.setColorAt(1.0, dark)
    p.setBrush(g)
    p.drawEllipse(hc, hr, hr)
    # a thin highlight down the body
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 70))
    hl = QPainterPath()
    hl.moveTo(b.x() - w0 * 0.55, y0 - k * 0.04)
    hl.cubicTo(b.x() - w0 * 0.4, y0 - k * 0.14, b.x() - w1 * 0.7, y1 + k * 0.2, b.x() - w1 * 0.55, y1 + k * 0.04)
    hl.lineTo(b.x() - w1 * 0.2, y1 + k * 0.06)
    hl.cubicTo(b.x() - w1 * 0.3, y1 + k * 0.22, b.x() - w0 * 0.2, y0 - k * 0.14, b.x() - w0 * 0.25, y0 - k * 0.02)
    hl.closeSubpath()
    p.drawPath(hl)
    return hc
