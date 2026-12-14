import QtQuick
import QtQuick.Controls.Basic

// Round icon button with hover glow, press bounce and optional tooltip / badge.
Item {
    id: root
    property string icon: "info"
    property real size: 40
    property real iconSize: size * 0.55
    property color color: Theme.textDim
    property color hoverColor: Theme.text
    property color background: "transparent"
    property color hoverBackground: Style.alpha(Theme.text, 0.08)
    property string tip: ""
    property bool checked: false
    property int badge: 0
    property real iconRotation: 0
    property bool enabled2: true
    signal clicked()
    signal pressAndHold()
    width: size
    height: size
    opacity: enabled2 ? 1 : 0.4

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: width / 2
        color: root.checked ? Style.alpha(Theme.accent, 0.18) : (area.containsMouse ? root.hoverBackground : root.background)
        Behavior on color { ColorAnimation { duration: Style.dur(120) } }
    }
    Icon {
        id: ic
        anchors.centerIn: parent
        size: root.iconSize
        name: root.icon
        color: root.checked ? Theme.accent : (area.containsMouse ? root.hoverColor : root.color)
        rotation: root.iconRotation
        scale: area.pressed ? 0.82 : 1.0
        Behavior on scale { NumberAnimation { duration: Style.dur(120); easing.type: Easing.OutBack } }
        Behavior on rotation { NumberAnimation { duration: Style.dur(260); easing.type: Easing.OutCubic } }
    }
    Rectangle {
        visible: root.badge > 0
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.rightMargin: -2
        anchors.topMargin: -2
        height: Style.px(17)
        width: Math.max(height, badgeText.implicitWidth + 8)
        radius: height / 2
        color: Theme.danger
        Label2 { id: badgeText; anchors.centerIn: parent; text: root.badge > 99 ? "99+" : root.badge; size: 10; color: "white"; font.bold: true }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        enabled: root.enabled2
        onClicked: root.clicked()
        onPressAndHold: root.pressAndHold()
    }
    Tip { text: root.tip; visible: root.tip !== "" && area.containsMouse }
}
