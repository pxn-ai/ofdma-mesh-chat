import QtQuick

// The mesh as a picture: stations on a pentagon, my links coloured by SINR,
// packets flowing faster on faster links; the coordinator wears a crown.
Item {
    id: root
    property var net: Backend.network
    property var me: Backend.me
    property real phase: 0
    readonly property real cx: width / 2
    readonly property real cy: height / 2 + 6
    readonly property real rr: Math.min(width, height) / 2 - Style.px(46)

    function pos(st) {
        var a = (-90 + 72 * ((st % 5 + 5) % 5)) * Math.PI / 180
        return { x: cx + rr * Math.cos(a), y: cy + rr * Math.sin(a) }
    }
    readonly property var nodes: {
        var out = []
        var myst = net && net.station !== undefined ? net.station : -1
        if (myst >= 0) out.push({ station: myst, name: me.name || "Me", color: me.color, initials: me.initials, avatar: me.avatar, me: true, up: true, sinr: 99, mcs: -1, mcsText: "" })
        var peers = net && net.peers ? net.peers : []
        for (var i = 0; i < peers.length; i++) {
            var p = peers[i]
            out.push({ station: p.station, name: p.name, color: p.color, initials: (p.name || "?").split(" ").map(function (x) { return x[0] }).join("").substring(0, 2).toUpperCase(), avatar: "", me: false, up: p.up, sinr: p.sinr, mcs: p.mcs, mcsText: p.mcsText })
        }
        return out
    }
    onNodesChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    onHeightChanged: cv.requestPaint()

    NumberAnimation on phase { from: 0; to: 1; duration: 1600; loops: Animation.Infinite; running: root.visible && Style.anim > 0 }
    onPhaseChanged: cv.requestPaint()

    Canvas {
        id: cv
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var ns = root.nodes
            if (ns.length === 0) return
            var meNode = ns[0].me ? ns[0] : null
            // faint mesh between everyone that is up
            ctx.lineWidth = 1
            ctx.setLineDash([3, 5])
            ctx.strokeStyle = Style.alpha(Theme.textDim, 0.25)
            for (var i = 1; i < ns.length; i++)
                for (var j = i + 1; j < ns.length; j++) {
                    if (!ns[i].up || !ns[j].up) continue
                    var a = root.pos(ns[i].station), b = root.pos(ns[j].station)
                    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke()
                }
            ctx.setLineDash([])
            if (!meNode) return
            var m = root.pos(meNode.station)
            for (var k = 1; k < ns.length; k++) {
                var p = ns[k], q = root.pos(p.station)
                var qual = Style.sinrQuality(p.sinr)
                var col = p.up ? Style.qualityColor(qual) : Style.alpha(Theme.textDim, 0.5)
                ctx.strokeStyle = col
                ctx.lineWidth = p.up ? 1.5 + Math.max(0, p.mcs) / 6 : 1.5
                if (!p.up) ctx.setLineDash([6, 6])
                ctx.beginPath(); ctx.moveTo(m.x, m.y); ctx.lineTo(q.x, q.y); ctx.stroke()
                ctx.setLineDash([])
                if (p.up) {
                    // packets both ways
                    var speed = 0.6 + Math.max(0, p.mcs) / 14
                    for (var d = 0; d < 2; d++) {
                        var t = (root.phase * speed + d * 0.5) % 1
                        var x0 = d ? q.x : m.x, y0 = d ? q.y : m.y, x1 = d ? m.x : q.x, y1 = d ? m.y : q.y
                        ctx.fillStyle = d ? Theme.accent2 : Theme.accent
                        ctx.beginPath(); ctx.arc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 3.2, 0, 2 * Math.PI); ctx.fill()
                    }
                    // label a bit past the middle, away from my own name under my node
                    var mx = m.x + (q.x - m.x) * 0.6, my = m.y + (q.y - m.y) * 0.6
                    var label = Math.round(p.sinr) + " dB"
                    ctx.font = "600 " + Style.px(11) + "px sans-serif"
                    var tw = ctx.measureText(label).width + 12
                    ctx.fillStyle = Theme.surface2
                    ctx.strokeStyle = col
                    ctx.lineWidth = 1
                    ctx.beginPath()
                    if (ctx.roundedRect) ctx.roundedRect(mx - tw / 2, my - 10, tw, 20, 10, 10); else ctx.rect(mx - tw / 2, my - 10, tw, 20)
                    ctx.fill(); ctx.stroke()
                    ctx.fillStyle = Theme.text
                    ctx.textAlign = "center"
                    ctx.textBaseline = "middle"
                    ctx.fillText(label, mx, my + 0.5)
                }
            }
        }
    }
    Repeater {
        model: root.nodes
        Item {
            readonly property var p: root.pos(modelData.station)
            x: p.x - width / 2
            y: p.y - Style.px(26)
            width: Style.px(110)
            height: Style.px(90)
            opacity: modelData.up ? 1 : 0.45
            Behavior on x { NumberAnimation { duration: 400; easing.type: Easing.OutCubic } }
            Avatar {
                id: av
                anchors.horizontalCenter: parent.horizontalCenter
                size: modelData.me ? Style.px(52) : Style.px(44)
                y: modelData.me ? -Style.px(4) : 0
                initials: modelData.initials
                colorIndex: modelData.color
                source: modelData.avatar || ""
                ring: modelData.me
            }
            Icon {
                visible: root.net && root.net.coordinator === modelData.station
                name: "crown"
                color: "#fbbf24"
                size: Style.px(18)
                anchors.horizontalCenter: av.horizontalCenter
                anchors.bottom: av.top
                anchors.bottomMargin: -2
            }
            // the name sits on a soft plate so the links drawn under it do not cross the text
            Rectangle {
                anchors.centerIn: names
                width: names.width + Style.px(10)
                height: names.height + Style.px(2)
                radius: Style.px(7)
                color: Style.alpha(Theme.surface2, 0.88)
            }
            Column {
                id: names
                anchors.top: av.bottom
                anchors.topMargin: 3
                anchors.horizontalCenter: parent.horizontalCenter
                Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: modelData.me ? "You" : modelData.name.split(" ")[0]; size: 12; font.weight: Font.DemiBold; width: Math.min(implicitWidth, Style.px(100)) }
                Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "Station " + modelData.station; size: 10.5; dim: true }
            }
        }
    }
}
