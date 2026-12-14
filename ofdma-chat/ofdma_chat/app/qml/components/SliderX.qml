import QtQuick
import QtQuick.Controls.Basic

// Themed slider.
Slider {
    id: root
    implicitHeight: 28
    background: Rectangle {
        x: root.leftPadding
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: root.availableWidth
        height: 5
        radius: 2.5
        color: Style.alpha(Theme.text, 0.15)
        Rectangle {
            width: root.visualPosition * parent.width
            height: parent.height
            radius: 2.5
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.accent }
                GradientStop { position: 1; color: Theme.accent2 }
            }
        }
    }
    handle: Rectangle {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: 18
        height: 18
        radius: 9
        color: "white"
        border.color: Theme.accent
        border.width: 2
        scale: root.pressed ? 1.25 : 1
        Behavior on scale { NumberAnimation { duration: Style.dur(120) } }
    }
}
