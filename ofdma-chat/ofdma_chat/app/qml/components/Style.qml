pragma Singleton
import QtQuick

// Sizes, durations and helpers derived from the theme tokens.
QtObject {
    readonly property real fs: Theme.fontScale > 0 ? Theme.fontScale : 1.0
    readonly property real dn: Theme.density > 0 ? Theme.density : 1.0
    readonly property int anim: Theme.animation === undefined ? 2 : Math.round(Theme.animation)
    readonly property bool lively: anim >= 2
    readonly property string family: Theme.fontFamily ? Theme.fontFamily : Qt.application.font.family
    readonly property real radius: Theme.radius === undefined ? 14 : Theme.radius
    readonly property var palette: [["#6366f1", "#22d3ee"], ["#f43f5e", "#f97316"], ["#10b981", "#06b6d4"],
                                    ["#a855f7", "#ec4899"], ["#f59e0b", "#ef4444"], ["#3b82f6", "#8b5cf6"],
                                    ["#14b8a6", "#84cc16"], ["#e11d48", "#a855f7"], ["#0ea5e9", "#6366f1"],
                                    ["#d946ef", "#f43f5e"]]

    function px(n) { return Math.round(n * fs) }
    function sp(n) { return Math.round(n * dn) }
    function dur(ms) { return anim === 0 ? 0 : (anim === 1 ? Math.round(ms * 0.75) : ms) }
    function alpha(c, a) { var q = Qt.color(c); return Qt.rgba(q.r, q.g, q.b, a) }
    function mix(a, b, t) {
        var p = Qt.color(a), q = Qt.color(b)
        return Qt.rgba(p.r + (q.r - p.r) * t, p.g + (q.g - p.g) * t, p.b + (q.b - p.b) * t, p.a + (q.a - p.a) * t)
    }
    function icon(name, c) { return "image://icon/" + name + "?" + String(Qt.color(c)).replace("#", "") }
    function c1(i) { return palette[Math.max(0, i) % palette.length][0] }
    function c2(i) { return palette[Math.max(0, i) % palette.length][1] }
    // readable text on a colour
    function onColor(c) { var q = Qt.color(c); return (0.299 * q.r + 0.587 * q.g + 0.114 * q.b) > 0.62 ? "#111111" : "#ffffff" }
    function qualityColor(q) { return q >= 4 ? "#22c55e" : q === 3 ? "#84cc16" : q === 2 ? "#f59e0b" : "#ef4444" }
    function sinrQuality(s) { return s === undefined || s <= -99 ? 0 : s >= 20 ? 4 : s >= 12 ? 3 : s >= 6 ? 2 : 1 }
}
