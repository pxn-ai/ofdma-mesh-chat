import QtQuick

// One station's sub-band: SNR per subcarrier (bars, left scale) and the channel's
// gain per subcarrier relative to its mean (line, right scale, +-8 dB).
Canvas {
    id: root
    property var snr: []
    property var chan: []
    property color color: Theme.accent
    property real hi: 40
    renderStrategy: Canvas.Cooperative
    onSnrChanged: requestPaint()
    onChanChanged: requestPaint()
    onWidthChanged: requestPaint()
    onColorChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var left = 26, right = 30, top = 6, bottom = 6
        var w = width - left - right, h = height - top - bottom
        function Y(v) { return top + h - Math.max(0, Math.min(hi, v)) / hi * h }
        function YC(v) { return top + h / 2 - Math.max(-8, Math.min(8, v)) / 8 * (h / 2) }
        ctx.font = "9px sans-serif"
        ctx.lineWidth = 1
        for (var g = 0; g <= hi; g += 20) {
            ctx.strokeStyle = Style.alpha(Theme.text, 0.07)
            ctx.beginPath(); ctx.moveTo(left, Y(g)); ctx.lineTo(left + w, Y(g)); ctx.stroke()
            ctx.fillStyle = Style.alpha(Theme.text, 0.45)
            ctx.fillText(String(g), 2, Y(g) + 3)
        }
        ctx.fillStyle = Style.alpha(Theme.text, 0.45)
        ctx.fillText("+8", left + w + 6, YC(8) + 7)
        ctx.fillText("0", left + w + 6, YC(0) + 3)
        ctx.fillText("-8", left + w + 6, YC(-8) - 1)
        var s = snr || [], n = s.length
        if (!n) return
        var c = Qt.color(color)
        var bw = w / n
        for (var k = 0; k < n; k++) {
            var y = Y(s[k])
            var gr = ctx.createLinearGradient(0, y, 0, top + h)
            gr.addColorStop(0, Qt.rgba(Math.min(1, c.r + 0.2), Math.min(1, c.g + 0.2), Math.min(1, c.b + 0.2), 0.9))
            gr.addColorStop(1, Qt.rgba(c.r, c.g, c.b, 0.25))
            ctx.fillStyle = gr
            ctx.fillRect(left + k * bw + 2, y, bw - 4, top + h - y)
            // a lit top edge, so the bars read as blocks
            ctx.fillStyle = Qt.rgba(1, 1, 1, 0.35)
            ctx.fillRect(left + k * bw + 2, y, bw - 4, 1.5)
        }
        var ch = chan || []
        if (ch.length === n) {
            ctx.beginPath()
            for (var m = 0; m < n; m++) {
                var x = left + (m + 0.5) * bw
                if (m === 0) ctx.moveTo(x, YC(ch[m])); else ctx.lineTo(x, YC(ch[m]))
            }
            ctx.strokeStyle = Style.alpha(Theme.text, 0.85)
            ctx.lineWidth = 1.6
            ctx.stroke()
            ctx.fillStyle = Theme.text
            for (var j = 0; j < n; j++) {
                ctx.beginPath(); ctx.arc(left + (j + 0.5) * bw, YC(ch[j]), 2, 0, 2 * Math.PI); ctx.fill()
            }
        }
    }
}
