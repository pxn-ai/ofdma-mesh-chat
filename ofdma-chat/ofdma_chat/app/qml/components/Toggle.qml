import QtQuick

// Animated on/off switch.
Item {
    id: root
    property bool checked: false
    signal toggled(bool on)
    width: Style.px(46)
    height: Style.px(26)
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: root.checked ? Theme.accent : Style.alpha(Theme.text, 0.18)
        Behavior on color { ColorAnimation { duration: Style.dur(180) } }
        Rectangle {
            id: knob
            width: parent.height - 6
            height: width
            radius: width / 2
            y: 3
            x: root.checked ? parent.width - width - 3 : 3
            color: "white"
            Behavior on x { NumberAnimation { duration: Style.dur(200); easing.type: Easing.OutBack } }
            Rectangle { anchors.fill: parent; anchors.margins: -1; z: -1; radius: width / 2; color: "#000000"; opacity: 0.15; y: 1 }
        }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.checked = !root.checked; root.toggled(root.checked) } }
}
