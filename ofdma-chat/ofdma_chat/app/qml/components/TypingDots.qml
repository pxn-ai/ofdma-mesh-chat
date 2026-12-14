import QtQuick

// Three bouncing dots.
Row {
    id: root
    property color color: Theme.accent
    property real dot: 6
    spacing: dot * 0.6
    height: dot * 2
    Repeater {
        model: 3
        Rectangle {
            id: d
            width: root.dot
            height: root.dot
            radius: root.dot / 2
            color: root.color
            y: root.dot * 0.6
            opacity: 0.5
            SequentialAnimation {
                running: root.visible
                loops: Animation.Infinite
                PauseAnimation { duration: index * 150 }
                ParallelAnimation {
                    NumberAnimation { target: d; property: "y"; to: 0; duration: 260; easing.type: Easing.OutQuad }
                    NumberAnimation { target: d; property: "opacity"; to: 1; duration: 260 }
                }
                ParallelAnimation {
                    NumberAnimation { target: d; property: "y"; to: root.dot * 0.6; duration: 260; easing.type: Easing.InQuad }
                    NumberAnimation { target: d; property: "opacity"; to: 0.5; duration: 260 }
                }
                PauseAnimation { duration: (2 - index) * 150 + 200 }
            }
        }
    }
}
