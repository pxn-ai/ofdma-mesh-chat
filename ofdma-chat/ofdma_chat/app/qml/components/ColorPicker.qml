import QtQuick
import QtQuick.Controls.Basic

// Hue / saturation / value picker with hex entry and quick swatches.
Popup {
    id: root
    property color color: "#6d7dff"
    property real h: 0.6
    property real s: 0.6
    property real v: 0.9
    signal picked(color c)
    width: Style.px(300)
    padding: 14
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    function load(c) {
        var q = Qt.color(c)
        root.h = q.hsvHue < 0 ? 0 : q.hsvHue; root.s = q.hsvSaturation; root.v = q.hsvValue
        root.color = q
        hex.text = String(q).substring(0, 7)
    }
    function update() {
        root.color = Qt.hsva(h, s, v, 1)
        hex.text = String(root.color).substring(0, 7)
        root.picked(root.color)
    }
    background: Rectangle {
        color: Theme.surface2; radius: 14; border.color: Theme.divider
        Rectangle { anchors.fill: parent; z: -1; radius: 14; color: "black"; opacity: 0.25; anchors.topMargin: 6; anchors.bottomMargin: -6 }
    }
    contentItem: Column {
        spacing: 10
        Rectangle {
            id: sv
            width: root.width - 28; height: width * 0.62; radius: 8
            color: Qt.hsva(root.h, 1, 1, 1)
            Rectangle { anchors.fill: parent; radius: 8; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: "white" } GradientStop { position: 1; color: "transparent" } } }
            Rectangle { anchors.fill: parent; radius: 8; gradient: Gradient { GradientStop { position: 0; color: "transparent" } GradientStop { position: 1; color: "black" } } }
            Rectangle {
                x: root.s * sv.width - width / 2; y: (1 - root.v) * sv.height - height / 2
                width: 16; height: 16; radius: 8; color: root.color; border.color: "white"; border.width: 2
            }
            MouseArea {
                anchors.fill: parent
                function at(m) { root.s = Math.max(0, Math.min(1, m.x / width)); root.v = Math.max(0, Math.min(1, 1 - m.y / height)); root.update() }
                onPressed: (m) => at(m)
                onPositionChanged: (m) => at(m)
            }
        }
        Rectangle {
            id: hue
            width: sv.width; height: 14; radius: 7
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#ff0000" }
                GradientStop { position: 0.17; color: "#ffff00" }
                GradientStop { position: 0.33; color: "#00ff00" }
                GradientStop { position: 0.5; color: "#00ffff" }
                GradientStop { position: 0.67; color: "#0000ff" }
                GradientStop { position: 0.83; color: "#ff00ff" }
                GradientStop { position: 1.0; color: "#ff0000" }
            }
            Rectangle { x: root.h * hue.width - 8; y: -2; width: 16; height: 18; radius: 5; color: "transparent"; border.color: "white"; border.width: 2 }
            MouseArea {
                anchors.fill: parent
                function at(m) { root.h = Math.max(0, Math.min(0.999, m.x / width)); root.update() }
                onPressed: (m) => at(m)
                onPositionChanged: (m) => at(m)
            }
        }
        Flow {
            width: sv.width
            spacing: 6
            Repeater {
                model: ["#ef4444", "#f97316", "#f59e0b", "#eab308", "#84cc16", "#22c55e", "#10b981", "#14b8a6", "#06b6d4", "#0ea5e9", "#3b82f6", "#6366f1", "#8b5cf6", "#a855f7", "#d946ef", "#ec4899", "#f43f5e", "#ffffff", "#9ca3af", "#111827"]
                Rectangle {
                    width: (sv.width - 9 * 6) / 10; height: width; radius: width / 2; color: modelData
                    border.color: Theme.divider
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.load(modelData); root.picked(root.color) } }
                }
            }
        }
        Row {
            spacing: 8
            Rectangle { width: 36; height: 36; radius: 8; color: root.color; border.color: Theme.divider }
            Field {
                id: hex
                width: sv.width - 44
                font.family: "monospace"
                onAccepted: {
                    var t = text.trim().replace("#", "")
                    if (/^[0-9a-fA-F]{6}$/.test(t)) { root.load("#" + t); root.picked(root.color) }
                }
            }
        }
    }
}
