import QtQuick

// A row of choices with a sliding highlight.
Rectangle {
    id: root
    property var options: []      // labels
    property int current: 0
    signal picked(int index)
    height: Style.px(34)
    radius: height / 2
    color: Style.alpha(Theme.text, 0.06)
    implicitWidth: 300
    Rectangle {
        id: hl
        y: 3
        height: parent.height - 6
        width: (root.width - 6) / Math.max(1, root.options.length)
        x: 3 + root.current * width
        radius: height / 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.accent }
            GradientStop { position: 1; color: Theme.accent2 }
        }
        Behavior on x { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } }
    }
    Row {
        anchors.fill: parent
        anchors.margins: 3
        Repeater {
            model: root.options
            Item {
                width: (root.width - 6) / Math.max(1, root.options.length)
                height: parent.height
                Label2 {
                    anchors.centerIn: parent
                    text: modelData
                    size: 13
                    color: index === root.current ? Theme.onAccent : Theme.text
                    font.weight: index === root.current ? Font.DemiBold : Font.Normal
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.current = index; root.picked(index) } }
            }
        }
    }
}
