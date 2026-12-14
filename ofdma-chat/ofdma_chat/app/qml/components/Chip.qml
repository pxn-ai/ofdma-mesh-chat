import QtQuick

// Filter chip / pill toggle.
Rectangle {
    id: root
    property string text: ""
    property string icon: ""
    property bool checked: false
    property int count: 0
    signal clicked()
    height: Style.px(30)
    width: row.implicitWidth + 24
    radius: height / 2
    color: checked ? Style.alpha(Theme.accent, 0.2) : (ma.containsMouse ? Style.alpha(Theme.text, 0.08) : Style.alpha(Theme.text, 0.04))
    border.width: 1
    border.color: checked ? Style.alpha(Theme.accent, 0.7) : Style.alpha(Theme.text, 0.08)
    Behavior on color { ColorAnimation { duration: Style.dur(150) } }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6
        Icon { visible: root.icon !== ""; name: root.icon; size: Style.px(15); color: root.checked ? Theme.accent : Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
        Label2 { text: root.text; size: 13; color: root.checked ? Theme.accent : Theme.text; font.weight: root.checked ? Font.DemiBold : Font.Normal; anchors.verticalCenter: parent.verticalCenter }
        Rectangle {
            visible: root.count > 0
            anchors.verticalCenter: parent.verticalCenter
            height: Style.px(17); width: Math.max(height, c.implicitWidth + 8); radius: height / 2
            color: Theme.accent
            Label2 { id: c; anchors.centerIn: parent; text: root.count; size: 10.5; color: Theme.onAccent; font.bold: true }
        }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
}
