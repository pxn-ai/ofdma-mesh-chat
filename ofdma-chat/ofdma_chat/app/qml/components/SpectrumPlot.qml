import QtQuick

// The received band: power per FFT bin (dBFS, 128 bins from -960 to +960 kHz)
// over the five sub-bands, each tinted in its station's colour.
Canvas {
    id: root
    property var psd: []
    property var bands: []
    // one sub-band at -12 dBFS RMS puts about -33 dBFS in each of its bins
    property real lo: -100
    property real hi: -10
    renderStrategy: Canvas.Cooperative
    onPsdChanged: requestPaint()
    onBandsChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var left = 34, top = 20, bottom = 20
        var w = width - left - 6, h = height - top - bottom
        var N = 128
        function X(i) { return left + i * w / N }
        function Y(v) { return top + h - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * h }
        ctx.font = "10px sans-serif"
        // grid
        ctx.lineWidth = 1
        for (var g = lo; g <= hi; g += 10) {
            ctx.strokeStyle = Style.alpha(Theme.text, g % 20 === 0 ? 0.10 : 0.05)
            ctx.beginPath(); ctx.moveTo(left, Y(g)); ctx.lineTo(left + w, Y(g)); ctx.stroke()
            if (g % 20 === 0) {
                ctx.fillStyle = Style.alpha(Theme.text, 0.45)
                ctx.fillText(String(g), 2, Y(g) + 3)
            }
        }
        ctx.fillStyle = Style.alpha(Theme.text, 0.45)
        var ticks = [[-960, "-960 kHz"], [-480, "-480"], [0, "0"], [480, "+480"], [960, "+960 kHz"]]
        for (var t = 0; t < ticks.length; t++) {
            var tx = left + (ticks[t][0] + 960) / 1920 * w
            var lbl = ticks[t][1]
            var tw = ctx.measureText(lbl).width
            ctx.fillText(lbl, Math.max(left, Math.min(left + w - tw, tx - tw / 2)), height - 5)
        }
        // sub-bands
        var b = bands || []
        for (var i = 0; i < b.length; i++) {
            var c = Qt.color(Style.c1(b[i].color))
            var x0 = X(b[i].lo), x1 = X(b[i].hi + 1)
            var gr = ctx.createLinearGradient(0, top, 0, top + h)
            var a = b[i].own ? 0.10 : (b[i].heard ? 0.22 : 0.08)
            gr.addColorStop(0, Qt.rgba(c.r, c.g, c.b, a))
            gr.addColorStop(1, Qt.rgba(c.r, c.g, c.b, a * 0.25))
            ctx.fillStyle = gr
            ctx.fillRect(x0, top, x1 - x0, h)
            ctx.fillStyle = Qt.rgba(c.r, c.g, c.b, b[i].own ? 0.55 : 0.95)
            ctx.fillRect(x0, top - 3, x1 - x0, 2)
            var name = b[i].own ? "You" : b[i].name.split(" ")[0]
            var nw = ctx.measureText(name).width
            ctx.fillStyle = b[i].own ? Style.alpha(Theme.text, 0.55) : Qt.rgba(Math.min(1, c.r + 0.25), Math.min(1, c.g + 0.25), Math.min(1, c.b + 0.25), 1)
            ctx.fillText(name, (x0 + x1) / 2 - nw / 2, top - 7)
        }
        var p = psd || []
        if (p.length !== N) return
        // the spectrum: filled steps
        var ac = Qt.color(Theme.accent)
        var fill = ctx.createLinearGradient(0, top, 0, top + h)
        fill.addColorStop(0, Qt.rgba(ac.r, ac.g, ac.b, 0.45))
        fill.addColorStop(1, Qt.rgba(ac.r, ac.g, ac.b, 0.02))
        ctx.beginPath()
        ctx.moveTo(X(0), top + h)
        for (var k = 0; k < N; k++) { ctx.lineTo(X(k), Y(p[k])); ctx.lineTo(X(k + 1), Y(p[k])) }
        ctx.lineTo(X(N), top + h)
        ctx.closePath()
        ctx.fillStyle = fill
        ctx.fill()
        ctx.beginPath()
        for (var m = 0; m < N; m++) {
            if (m === 0) ctx.moveTo(X(0), Y(p[0])); else ctx.lineTo(X(m), Y(p[m]))
            ctx.lineTo(X(m + 1), Y(p[m]))
        }
        ctx.strokeStyle = Qt.rgba(Math.min(1, ac.r + 0.3), Math.min(1, ac.g + 0.3), Math.min(1, ac.b + 0.3), 0.95)
        ctx.lineWidth = 1.4
        ctx.lineJoin = "round"
        ctx.stroke()
    }
}
