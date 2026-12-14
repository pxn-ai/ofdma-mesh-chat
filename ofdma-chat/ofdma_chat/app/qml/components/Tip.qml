import QtQuick
import QtQuick.Controls.Basic

// Themed tooltip.
ToolTip {
    id: tip
    delay: 550
    timeout: 6000
    padding: 0
    contentItem: Text {
        text: tip.text
        color: Theme.text
        font.family: Style.family
        font.pixelSize: Style.px(12)
        leftPadding: 10; rightPadding: 10; topPadding: 6; bottomPadding: 6
    }
    background: Rectangle {
        color: Theme.surface2
        radius: 8
        border.color: Theme.divider
    }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(120) } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Style.dur(100) } }
}
