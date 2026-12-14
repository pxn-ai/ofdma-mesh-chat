import QtQuick

// SINR history line with a soft fill (values <= -99 are gaps).
Canvas {
    id: root
    property var values: []
    property color color: Theme.accent
    property real lo: 0
    property real hi: 30
    onValuesChanged: requestPaint()
    onWidthChanged: requestPaint()
    onColorChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var v = values || [], n = v.length
        if (n < 2) return
        var w = width, h = height
        function X(i) { return i * w / Math.max(1, n - 1) }
        function Y(s) { return h - 2 - (Math.max(lo, Math.min(hi, s)) - lo) / (hi - lo) * (h - 4) }
        var c = Qt.color(color)
        var grad = ctx.createLinearGradient(0, 0, 0, h)
        grad.addColorStop(0, Qt.rgba(c.r, c.g, c.b, 0.35))
        grad.addColorStop(1, Qt.rgba(c.r, c.g, c.b, 0.0))
        var started = false
        ctx.beginPath()
        for (var i = 0; i < n; i++) {
            if (v[i] <= -99) { if (started) { ctx.lineTo(X(i - 1), h); started = false } continue }
            if (!started) { ctx.moveTo(X(i), h); ctx.lineTo(X(i), Y(v[i])); started = true }
            else ctx.lineTo(X(i), Y(v[i]))
        }
        if (started) ctx.lineTo(X(n - 1), h)
        ctx.fillStyle = grad
        ctx.fill()
        ctx.beginPath()
        started = false
        for (var j = 0; j < n; j++) {
            if (v[j] <= -99) { started = false; continue }
            if (!started) { ctx.moveTo(X(j), Y(v[j])); started = true } else ctx.lineTo(X(j), Y(v[j]))
        }
        ctx.strokeStyle = color
        ctx.lineWidth = 2
        ctx.lineJoin = "round"
        ctx.stroke()
    }
}
