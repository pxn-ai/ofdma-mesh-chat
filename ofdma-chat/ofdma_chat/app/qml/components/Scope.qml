import QtQuick

// A screen sunk into its card (constellation, spectrum): darker inside, a shade
// along the top edge and a light lip along the bottom, like a recessed display.
Rectangle {
    id: root
    default property alias content: inner.data
    property real r: Style.radius - 4
    radius: r
    gradient: Gradient {
        GradientStop { position: 0.0; color: Theme.dark ? Qt.darker(Theme.bg, 1.55) : Qt.darker(Theme.surface2, 1.10) }
        GradientStop { position: 1.0; color: Theme.dark ? Qt.darker(Theme.bg, 1.15) : Qt.darker(Theme.surface2, 1.03) }
    }
    border.color: Style.alpha("#000000", Theme.dark ? 0.45 : 0.12)
    clip: true
    // inner shadow along the top
    Rectangle {
        width: parent.width; height: Math.min(14, parent.height / 4); radius: root.r
        gradient: Gradient {
            GradientStop { position: 0.0; color: Style.alpha("#000000", Theme.dark ? 0.45 : 0.14) }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }
    Item { id: inner; anchors.fill: parent }
    // light lip along the bottom edge
    Rectangle {
        anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width - 2 * root.r; height: 1
        color: Style.alpha("#ffffff", Theme.dark ? 0.08 : 0.6)
    }
}
