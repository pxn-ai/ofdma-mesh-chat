import QtQuick
import QtQuick.Controls.Basic

// Menu entry with an icon.
MenuItem {
    id: root
    property string iconName: ""
    property bool danger: false
    implicitHeight: Style.px(36)
    contentItem: Row {
        spacing: 12
        leftPadding: 4
        Icon { visible: root.iconName !== ""; name: root.iconName; size: Style.px(18); color: root.danger ? Theme.danger : Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
        Label2 { text: root.text; size: 14; color: root.danger ? Theme.danger : Theme.text; anchors.verticalCenter: parent.verticalCenter }
    }
    background: Rectangle {
        radius: 8
        color: root.highlighted ? Style.alpha(Theme.text, 0.08) : "transparent"
    }
}
