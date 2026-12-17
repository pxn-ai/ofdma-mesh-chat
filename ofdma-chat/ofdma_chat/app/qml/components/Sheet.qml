import QtQuick
import QtQuick.Controls.Basic

// Side sheet sliding in from the right, holding a stack of pages.
Item {
    id: root
    anchors.fill: parent
    property bool opened: false
    property real panelWidth: Math.min(width, Style.px(current === "GameHub" || (stack.currentItem && stack.currentItem.wideSheet === true) ? 620 : 440))
    Behavior on panelWidth { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } }
    property alias stack: stack
    property string current: ""   // name of the first page shown (for the nav rail)
    visible: opened || panel.x < width - 1
    z: 50

    function show(url, props) {
        props = props || {}
        props.sheet = root
        current = String(url).split("/").pop().replace(".qml", "")
        stack.clear(StackView.Immediate)
        stack.push(url, props, StackView.Immediate)
        opened = true
        panel.forceActiveFocus()
    }
    function push(url, props) {
        props = props || {}
        props.sheet = root
        stack.push(url, props)
    }
    function back() { if (stack.depth > 1) stack.pop(); else close() }
    function close() { opened = false; current = ""; closeTimer.restart() }
    Timer { id: closeTimer; interval: 400; onTriggered: if (!root.opened) stack.clear(StackView.Immediate) }

    Rectangle {
        anchors.fill: parent
        color: "black"
        opacity: root.opened ? 0.38 : 0
        Behavior on opacity { NumberAnimation { duration: Style.dur(250) } }
        MouseArea { anchors.fill: parent; enabled: root.opened; onClicked: root.close() }
    }
    Rectangle {
        id: panel
        width: root.panelWidth
        height: root.height
        x: root.opened ? root.width - width : root.width + 20
        color: Theme.surface
        Behavior on x { NumberAnimation { duration: Style.dur(300); easing.type: Easing.OutCubic } }
        // it swings in from the right like a door turning on its outer edge
        transform: Rotation {
            origin.x: panel.width; origin.y: panel.height / 2
            axis { x: 0; y: 1; z: 0 }
            angle: root.opened ? 0 : -38
            Behavior on angle { NumberAnimation { duration: Style.dur(420); easing.type: Easing.OutCubic } }
        }
        Rectangle { width: 1; height: parent.height; color: Theme.divider }
        Rectangle { // soft shadow on the left edge
            anchors.right: parent.left
            width: 40; height: parent.height
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 0.6; color: Style.alpha("black", 0.14) }
                GradientStop { position: 1; color: Style.alpha("black", 0.42) }
            }
        }
        Rectangle { // light catching the panel's front edge
            x: 1; width: 1; height: parent.height
            color: Qt.rgba(1, 1, 1, Theme.dark ? 0.08 : 0.6)
        }
        focus: true
        Keys.onEscapePressed: root.back()
        MouseArea { anchors.fill: parent }  // clicks stay in the panel
        StackView {
            id: stack
            anchors.fill: parent
            clip: true
            // pages come forward out of the depth and step back when another covers them
            pushEnter: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "x"; from: stack.width * 0.3; to: 0; duration: Style.dur(300); easing.type: Easing.OutCubic }
                    NumberAnimation { property: "scale"; from: 0.9; to: 1; duration: Style.dur(340); easing.type: Easing.OutBack }
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(200) }
                }
            }
            pushExit: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "scale"; from: 1; to: 0.92; duration: Style.dur(260); easing.type: Easing.OutCubic }
                    NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Style.dur(220) }
                }
            }
            popEnter: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "scale"; from: 0.92; to: 1; duration: Style.dur(300); easing.type: Easing.OutCubic }
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(220) }
                }
            }
            popExit: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "x"; from: 0; to: stack.width * 0.35; duration: Style.dur(240); easing.type: Easing.InCubic }
                    NumberAnimation { property: "scale"; from: 1; to: 0.94; duration: Style.dur(240) }
                    NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Style.dur(200) }
                }
            }
        }
    }
}
