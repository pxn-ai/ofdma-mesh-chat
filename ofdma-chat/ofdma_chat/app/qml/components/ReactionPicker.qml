import QtQuick
import QtQuick.Controls.Basic

// Quick reactions bar; the plus opens the full emoji picker.
Popup {
    id: root
    signal picked(string emoji)
    signal more()
    property var quick: ["👍", "❤️", "😂", "😮", "😢", "🙏", "🔥", "🎉"]
    padding: 6
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle {
        radius: height / 2
        color: Theme.surface2
        border.color: Theme.divider
        Rectangle { anchors.fill: parent; z: -1; radius: parent.radius; color: "black"; opacity: 0.25; anchors.topMargin: 5; anchors.bottomMargin: -5 }
    }
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(140) }
            NumberAnimation { property: "scale"; from: 0.6; to: 1; duration: Style.dur(260); easing.type: Easing.OutBack }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Style.dur(100) } }
    contentItem: Row {
        spacing: 2
        Repeater {
            model: root.quick
            Item {
                width: Style.px(40); height: Style.px(40)
                Text {
                    id: em
                    anchors.centerIn: parent
                    text: modelData
                    font.pixelSize: Style.px(26)
                    scale: rma.containsMouse ? 1.35 : 1
                    Behavior on scale { NumberAnimation { duration: Style.dur(160); easing.type: Easing.OutBack } }
                    // pop in one after another
                    opacity: 0
                    Component.onCompleted: appear.start()
                    SequentialAnimation {
                        id: appear
                        PauseAnimation { duration: Style.dur(index * 25) }
                        NumberAnimation { target: em; property: "opacity"; to: 1; duration: Style.dur(120) }
                    }
                }
                MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.picked(modelData); root.close() } }
            }
        }
        IconButton { icon: "plus"; size: Style.px(40); onClicked: { root.close(); root.more() } }
    }
}
