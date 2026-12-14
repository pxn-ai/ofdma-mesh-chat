import QtQuick
import QtQuick.Controls.Basic

// Themed popup menu.
Menu {
    id: root
    padding: 6
    implicitWidth: 230
    background: Rectangle {
        implicitWidth: 230
        color: Theme.surface2
        radius: 12
        border.color: Theme.divider
        Rectangle { anchors.fill: parent; anchors.margins: -1; z: -1; radius: 13; color: "black"; opacity: 0.25; y: 4 }
    }
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(140) }
            NumberAnimation { property: "scale"; from: 0.92; to: 1; duration: Style.dur(180); easing.type: Easing.OutBack }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Style.dur(100) } }
}
