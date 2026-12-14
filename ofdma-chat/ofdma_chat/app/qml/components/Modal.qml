import QtQuick
import QtQuick.Controls.Basic

// Centered dialog card with a dimmed backdrop.
Popup {
    id: root
    property string title: ""
    default property alias content: col.data
    property alias footer: foot.data
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(Style.px(440), (parent ? parent.width : 500) - 40)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    Overlay.modal: Rectangle { color: Style.alpha("black", 0.45) }
    background: Rectangle {
        color: Theme.surface
        radius: Style.radius + 4
        border.color: Theme.divider
        Rectangle { anchors.fill: parent; z: -1; radius: parent.radius; color: "black"; opacity: 0.3; anchors.topMargin: 10; anchors.bottomMargin: -10 }
    }
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(160) }
            NumberAnimation { property: "scale"; from: 0.9; to: 1; duration: Style.dur(240); easing.type: Easing.OutBack }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Style.dur(120) } }
    contentItem: Column {
        padding: Style.sp(20)
        spacing: Style.sp(14)
        Label2 { visible: root.title !== ""; text: root.title; size: 18; font.weight: Font.DemiBold; width: root.width - 40 }
        Column { id: col; width: root.width - 40; spacing: Style.sp(10) }
        Row { id: foot; anchors.right: parent.right; anchors.rightMargin: Style.sp(20); spacing: 10 }
    }
}
