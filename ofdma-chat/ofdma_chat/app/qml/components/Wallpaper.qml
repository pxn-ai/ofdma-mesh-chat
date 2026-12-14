import QtQuick

// Chat background: gradient plus a drawn pattern; lively themes add slow motion.
Item {
    id: root
    property string kind: Theme.wallpaper || "none"
    property color c1: Theme.wallColor1 || Theme.bg
    property color c2: Theme.wallColor2 || Theme.bg
    property color pat: Theme.wallPattern || Theme.accent
    property real strength: Theme.wallOpacity === undefined ? 0.5 : Theme.wallOpacity
    clip: true

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: root.kind === "none" ? Theme.bg : root.c1 }
            GradientStop { position: 1.0; color: root.kind === "none" ? Theme.bg : root.c2 }
        }
    }
    Canvas {
        id: cv
        x: drift
        width: parent.width + 80
        height: parent.height
        visible: root.kind !== "none" && root.kind !== "gradient"
        property real drift: -40
        property var deps: [root.kind, String(root.pat), root.strength, Math.round(width / 40), Math.round(height / 40)]
        onDepsChanged: repaintTimer.restart()
        Timer { id: repaintTimer; interval: 60; onTriggered: cv.requestPaint() }
        SequentialAnimation on drift {
            running: Style.lively && (root.kind === "waves" || root.kind === "circuit" || root.kind === "grid")
            loops: Animation.Infinite
            NumberAnimation { from: -40; to: 0; duration: 14000; easing.type: Easing.InOutSine }
            NumberAnimation { from: 0; to: -40; duration: 14000; easing.type: Easing.InOutSine }
        }
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var w = width, h = height, s = root.strength
            var c = Qt.color(root.pat)
            function col(a) { return Qt.rgba(c.r, c.g, c.b, Math.max(0, Math.min(1, a * s))) }
            var seed = 7
            function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646 }
            ctx.lineCap = "round"
            if (root.kind === "waves") {
                ctx.lineWidth = 1.4
                for (var y = -30, k = 0; y < h + 30; y += 34, k++) {
                    ctx.strokeStyle = col(k % 3 === 0 ? 0.30 : 0.16)
                    ctx.beginPath()
                    for (var x = 0; x <= w; x += 8) {
                        var yy = y + 9 * Math.sin((x + k * 37) / 70) + 4 * Math.sin((x + k * 11) / 23)
                        if (x === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy)
                    }
                    ctx.stroke()
                }
            } else if (root.kind === "dots") {
                ctx.fillStyle = col(0.38)
                for (var yd = 10, r = 0; yd < h; yd += 22, r++)
                    for (var xd = (r % 2) * 11 + 6; xd < w; xd += 22) {
                        ctx.beginPath(); ctx.arc(xd, yd, 1.6, 0, 2 * Math.PI); ctx.fill()
                    }
            } else if (root.kind === "grid") {
                var step = 28
                for (var gx = 0, i = 0; gx < w; gx += step, i++) {
                    ctx.strokeStyle = col(i % 4 === 0 ? 0.26 : 0.12); ctx.lineWidth = 1
                    ctx.beginPath(); ctx.moveTo(gx + 0.5, 0); ctx.lineTo(gx + 0.5, h); ctx.stroke()
                }
                for (var gy = 0, j = 0; gy < h; gy += step, j++) {
                    ctx.strokeStyle = col(j % 4 === 0 ? 0.26 : 0.12)
                    ctx.beginPath(); ctx.moveTo(0, gy + 0.5); ctx.lineTo(w, gy + 0.5); ctx.stroke()
                }
            } else if (root.kind === "circuit") {
                var g = 24, n = Math.round(w * h / 9000)
                ctx.lineWidth = 1.5
                for (var t = 0; t < n; t++) {
                    var px = Math.round(rnd() * w / g) * g, py = Math.round(rnd() * h / g) * g
                    ctx.strokeStyle = col(0.30)
                    ctx.beginPath(); ctx.moveTo(px, py)
                    var segs = 2 + Math.floor(rnd() * 4), dir = Math.floor(rnd() * 4)
                    for (var sgi = 0; sgi < segs; sgi++) {
                        var len = g * (1 + Math.floor(rnd() * 3))
                        if (dir === 0) px += len; else if (dir === 1) py += len; else if (dir === 2) { px += len; py += len } else { px += len; py -= len }
                        ctx.lineTo(px, py)
                        dir = (dir + 1 + Math.floor(rnd() * 2)) % 4
                    }
                    ctx.stroke()
                    ctx.fillStyle = col(0.45)
                    ctx.beginPath(); ctx.arc(px, py, 3, 0, 2 * Math.PI); ctx.fill()
                }
            } else if (root.kind === "bubbles") {
                var nb = Math.round(w * h / 16000)
                for (var b = 0; b < nb; b++) {
                    var bx = rnd() * w, by = rnd() * h, br = 6 + Math.pow(rnd(), 2.2) * 70
                    ctx.fillStyle = col(0.10); ctx.strokeStyle = col(0.22); ctx.lineWidth = 1.2
                    ctx.beginPath(); ctx.arc(bx, by, br, 0, 2 * Math.PI); ctx.fill(); ctx.stroke()
                }
            } else if (root.kind === "stars") {
                var ns = Math.round(w * h / 2600)
                for (var st = 0; st < ns; st++) {
                    var sx = rnd() * w, sy = rnd() * h, sr = 0.4 + Math.pow(rnd(), 3) * 1.8
                    ctx.fillStyle = col(0.35 + 0.5 * rnd())
                    ctx.beginPath(); ctx.arc(sx, sy, sr, 0, 2 * Math.PI); ctx.fill()
                }
                for (var sp = 0; sp < ns / 25; sp++) {
                    var qx = rnd() * w, qy = rnd() * h, ql = 4 + rnd() * 6
                    ctx.strokeStyle = col(0.6); ctx.lineWidth = 1
                    ctx.beginPath(); ctx.moveTo(qx - ql, qy); ctx.lineTo(qx + ql, qy); ctx.moveTo(qx, qy - ql); ctx.lineTo(qx, qy + ql); ctx.stroke()
                }
            }
        }
    }
    // gentle life: twinkles and rising bubbles
    Repeater {
        model: Style.lively && (root.kind === "stars" || root.kind === "bubbles") ? 10 : 0
        Rectangle {
            id: m
            property real r: root.kind === "stars" ? 1.5 + Math.random() * 2 : 6 + Math.random() * 18
            width: 2 * r; height: 2 * r; radius: r
            x: Math.random() * root.width
            y: Math.random() * root.height
            color: root.kind === "stars" ? root.pat : Style.alpha(root.pat, 0.12 * root.strength * 2)
            border.width: root.kind === "bubbles" ? 1 : 0
            border.color: Style.alpha(root.pat, 0.3 * root.strength * 2)
            opacity: 0
            SequentialAnimation {
                running: true
                loops: Animation.Infinite
                PauseAnimation { duration: Math.random() * 6000 }
                ScriptAction { script: { m.x = Math.random() * root.width; m.y = root.kind === "stars" ? Math.random() * root.height : root.height + 20 } }
                ParallelAnimation {
                    SequentialAnimation {
                        NumberAnimation { target: m; property: "opacity"; to: root.kind === "stars" ? 0.9 : 1; duration: 1500 }
                        NumberAnimation { target: m; property: "opacity"; to: 0; duration: 2500 }
                    }
                    NumberAnimation { target: m; property: "y"; to: root.kind === "stars" ? m.y : m.y - root.height * 0.5; duration: 4000; easing.type: Easing.OutSine }
                }
            }
        }
    }
}
