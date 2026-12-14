import QtQuick
import QtQuick.Controls.Basic

// Themed single-line text field with optional leading icon and clear button.
TextField {
    id: root
    property string icon: ""
    property bool clearable: false
    color: Theme.text
    placeholderTextColor: Theme.textDim
    selectionColor: Style.alpha(Theme.accent, 0.45)
    selectedTextColor: Theme.text
    font.family: Style.family
    font.pixelSize: Style.px(14)
    leftPadding: icon !== "" ? 38 : 14
    rightPadding: clearable && text !== "" ? 34 : 14
    topPadding: 10
    bottomPadding: 10
    background: Rectangle {
        radius: Math.min(Style.radius, height / 2)
        color: Style.alpha(Theme.text, root.activeFocus ? 0.07 : 0.05)
        border.width: root.activeFocus ? 1.5 : 1
        border.color: root.activeFocus ? Theme.accent : Style.alpha(Theme.text, 0.08)
        Behavior on border.color { ColorAnimation { duration: Style.dur(150) } }
        Icon { visible: root.icon !== ""; name: root.icon; size: Style.px(18); color: root.activeFocus ? Theme.accent : Theme.textDim; anchors.verticalCenter: parent.verticalCenter; x: 12 }
    }
    IconButton {
        visible: root.clearable && root.text !== ""
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        size: 26
        icon: "close"
        onClicked: { root.clear(); root.forceActiveFocus() }
    }
}
