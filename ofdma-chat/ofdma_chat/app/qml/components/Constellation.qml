import QtQuick

// Equalised constellation points of one station (flat [i0, q0, i1, q1, ...]) over
// the ideal QAM grid (levels: amplitudes of one axis).
Canvas {
    id: root
    property var points: []
    property var levels: []
    property color color: Theme.accent
    property real range: 1.45
    property bool live: true
    renderStrategy: Canvas.Cooperative
    onPointsChanged: requestPaint()
    onLevelsChanged: requestPaint()
    onWidthChanged: requestPaint()
    onColorChanged: requestPaint()
    onLiveChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var w = width, h = height, s = Math.min(w, h) / 2 / range
        var cx = w / 2, cy = h / 2
        function X(v) { return cx + v * s }
        function Y(v) { return cy - v * s }
        // axes and a grid of decision boundaries
        ctx.lineWidth = 1
        ctx.strokeStyle = Style.alpha(Theme.text, 0.07)
        var lv = levels || []
        for (var i = 0; i + 1 < lv.length; i++) {
            var b = (lv[i] + lv[i + 1]) / 2
            ctx.beginPath(); ctx.moveTo(X(b), 0); ctx.lineTo(X(b), h); ctx.stroke()
            ctx.beginPath(); ctx.moveTo(0, Y(b)); ctx.lineTo(w, Y(b)); ctx.stroke()
        }
        ctx.strokeStyle = Style.alpha(Theme.text, 0.22)
        ctx.beginPath(); ctx.moveTo(cx, 0); ctx.lineTo(cx, h); ctx.stroke()
        ctx.beginPath(); ctx.moveTo(0, cy); ctx.lineTo(w, cy); ctx.stroke()
        // ideal points
        ctx.strokeStyle = Style.alpha(Theme.text, lv.length > 8 ? 0.22 : 0.35)
        var rr = lv.length > 8 ? 1.6 : 3.5
        for (var a = 0; a < lv.length; a++)
            for (var q = 0; q < lv.length; q++) {
                ctx.beginPath(); ctx.arc(X(lv[a]), Y(lv[q]), rr, 0, 2 * Math.PI); ctx.stroke()
            }
        // received points: a soft halo, then a bright core (newest drawn last)
        var p = points || [], n = Math.floor(p.length / 2)
        if (!n) return
        var c = Qt.color(color)
        var dot = Math.max(1.6, Math.min(3.0, w / 110))
        for (var k = 0; k < n; k++) {
            var x = X(p[2 * k]), y = Y(p[2 * k + 1])
            if (x < -4 || x > w + 4 || y < -4 || y > h + 4) continue
            var age = 0.35 + 0.65 * k / n
            ctx.fillStyle = Qt.rgba(c.r, c.g, c.b, (live ? 0.16 : 0.06) * age)
            ctx.beginPath(); ctx.arc(x, y, dot * 2.4, 0, 2 * Math.PI); ctx.fill()
        }
        for (var m = 0; m < n; m++) {
            var x2 = X(p[2 * m]), y2 = Y(p[2 * m + 1])
            if (x2 < -4 || x2 > w + 4 || y2 < -4 || y2 > h + 4) continue
            var age2 = 0.35 + 0.65 * m / n
            ctx.fillStyle = Qt.rgba(Math.min(1, c.r * 0.6 + 0.4), Math.min(1, c.g * 0.6 + 0.4), Math.min(1, c.b * 0.6 + 0.4), (live ? 0.95 : 0.35) * age2)
            ctx.beginPath(); ctx.arc(x2, y2, dot, 0, 2 * Math.PI); ctx.fill()
        }
    }
}
