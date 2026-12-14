import QtQuick

// One settings line: coloured icon tile, label, optional sub-label and a control on the right.
Item {
    id: root
    property string icon: ""
    property color tint: Theme.accent
    property string text: ""
    property string sub: ""
    property string value: ""
    property bool chevron: false
    property bool danger: false
    default property alias control: slot.data
    signal clicked()
    width: parent ? parent.width : 300
    height: Math.max(Style.sp(52), labels.implicitHeight + 16)

    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: -8
        anchors.rightMargin: -8
        radius: 10
        color: ma.containsMouse && (root.chevron || root.danger) ? Style.alpha(Theme.text, 0.05) : "transparent"
    }
    Rectangle {
        id: tile
        visible: root.icon !== ""
        width: Style.px(34); height: width; radius: width * 0.3
        anchors.verticalCenter: parent.verticalCenter
        gradient: Gradient {
            GradientStop { position: 0; color: root.danger ? Theme.danger : root.tint }
            GradientStop { position: 1; color: Style.mix(root.danger ? Theme.danger : root.tint, "#000000", 0.25) }
        }
        Icon { anchors.centerIn: parent; name: root.icon; size: parent.width * 0.58; color: "white" }
    }
    Column {
        id: labels
        anchors.left: tile.visible ? tile.right : parent.left
        anchors.leftMargin: tile.visible ? 14 : 0
        anchors.right: right.left
        anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Label2 { width: parent.width; text: root.text; size: 14.5; color: root.danger ? Theme.danger : Theme.text }
        Label2 { width: parent.width; visible: root.sub !== ""; text: root.sub; size: 12; dim: true; wrapMode: Text.WordWrap; maximumLineCount: 3 }
    }
    Row {
        id: right
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Label2 { visible: root.value !== ""; text: root.value; size: 13.5; dim: true; anchors.verticalCenter: parent.verticalCenter }
        Item { id: slot; width: childrenRect.width; height: childrenRect.height; anchors.verticalCenter: parent.verticalCenter }
        Icon { visible: root.chevron; name: "chevron-right"; size: Style.px(18); color: Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.chevron || root.danger
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.clicked()
    }
}
