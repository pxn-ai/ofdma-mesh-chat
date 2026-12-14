import QtQuick

// Four bars showing link quality (0..4).
Item {
    id: root
    property int quality: 0
    property real size: 14
    property color off: Style.alpha(Theme.textDim, 0.35)
    width: size
    height: size
    Row {
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: root.size * 0.08
        Repeater {
            model: 4
            Rectangle {
                width: root.size * 0.18
                height: root.size * (0.3 + 0.7 * (index + 1) / 4)
                anchors.bottom: parent.bottom
                radius: width / 3
                color: index < root.quality ? Style.qualityColor(root.quality) : root.off
                Behavior on color { ColorAnimation { duration: Style.dur(300) } }
            }
        }
    }
}
