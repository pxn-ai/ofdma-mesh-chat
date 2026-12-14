import QtQuick
import QtQuick.Controls.Basic

// A page inside the side sheet: title bar with back/close and a scrolling body.
Item {
    id: root
    property var sheet: null
    property string title: ""
    property alias headerExtra: extra.data
    default property alias body: col.data
    property alias flick: flick
    property real bodySpacing: Style.sp(14)
    property bool scrollable: true

    Rectangle {
        id: bar
        width: parent.width
        height: Style.sp(60)
        color: Theme.surface
        z: 2
        Row {
            anchors.left: parent.left
            anchors.leftMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            IconButton { icon: root.sheet && root.sheet.stack.depth > 1 ? "back" : "close"; onClicked: root.sheet.back(); tip: "Back" }
            Label2 { text: root.title; size: 18; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        }
        Row { id: extra; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 4 }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.divider; opacity: flick.contentY > 2 ? 1 : 0 }
    }
    Flickable {
        id: flick
        anchors.top: bar.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        contentHeight: col.implicitHeight + Style.sp(40)
        clip: true
        interactive: root.scrollable
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 8 }
        Column {
            id: col
            x: Style.sp(18)
            y: Style.sp(10)
            width: flick.width - 2 * Style.sp(18)
            spacing: root.bodySpacing
        }
    }
}
