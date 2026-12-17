import QtQuick

// SNR of every used subcarrier across the band, one bar each, in the colour of
// the station that sends on it (bands: as SpectrumPlot's, with "snr" when heard).
Canvas {
    id: root
    property var bands: []
    property real hi: 40
    renderStrategy: Canvas.Cooperative
    onBandsChanged: requestPaint()
    onWidthChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var left = 34, top = 6, bottom = 18
        var w = width - left - 6, h = height - top - bottom
        var b = bands || []
        var n = b.length * 12 + (b.length - 1) * 2
        var bw = w / Math.max(1, n)
        function Y(v) { return top + h - Math.max(0, Math.min(hi, v)) / hi * h }
        ctx.font = "10px sans-serif"
        ctx.lineWidth = 1
        for (var g = 0; g <= hi; g += 10) {
            ctx.strokeStyle = Style.alpha(Theme.text, 0.07)
            ctx.beginPath(); ctx.moveTo(left, Y(g)); ctx.lineTo(left + w, Y(g)); ctx.stroke()
            ctx.fillStyle = Style.alpha(Theme.text, 0.45)
            ctx.fillText(g + (g === hi ? " dB" : ""), 2, Y(g) + 3)
        }
        for (var i = 0; i < b.length; i++) {
            var c = Qt.color(Style.c1(b[i].color))
            var x0 = left + i * 14 * bw
            var s = b[i].snr || []
            if (b[i].own || !b[i].heard || s.length === 0) {
                ctx.fillStyle = Style.alpha(Theme.text, 0.05)
                ctx.fillRect(x0, top, 12 * bw, h)
                ctx.fillStyle = Style.alpha(Theme.text, 0.35)
                var t = b[i].own ? "you send here" : "not heard"
                ctx.fillText(t, x0 + 6 * bw - ctx.measureText(t).width / 2, top + h / 2 + 3)
            } else {
                for (var k = 0; k < s.length; k++) {
                    var y = Y(s[k])
                    var gr = ctx.createLinearGradient(0, y, 0, top + h)
                    gr.addColorStop(0, Qt.rgba(Math.min(1, c.r + 0.2), Math.min(1, c.g + 0.2), Math.min(1, c.b + 0.2), 0.95))
                    gr.addColorStop(1, Qt.rgba(c.r, c.g, c.b, 0.35))
                    ctx.fillStyle = gr
                    ctx.fillRect(x0 + k * bw + 0.5, y, Math.max(1, bw - 1.5), top + h - y)
                }
            }
            var name = b[i].own ? "You" : b[i].name.split(" ")[0]
            ctx.fillStyle = b[i].own ? Style.alpha(Theme.text, 0.5) : Qt.rgba(Math.min(1, c.r + 0.25), Math.min(1, c.g + 0.25), Math.min(1, c.b + 0.25), 1)
            ctx.fillText(name, x0 + 6 * bw - ctx.measureText(name).width / 2, height - 4)
        }
    }
}
