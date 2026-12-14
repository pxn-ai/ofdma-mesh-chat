import QtQuick

// Unread counter pill that pops when the number changes.
Rectangle {
    id: root
    property int count: 0
    property bool muted: false
    property string label: ""
    height: Style.px(20)
    width: Math.max(height, t.implicitWidth + 12)
    radius: height / 2
    visible: count > 0 || label !== ""
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: root.muted ? Style.alpha(Theme.textDim, 0.55) : Theme.accent }
        GradientStop { position: 1; color: root.muted ? Style.alpha(Theme.textDim, 0.55) : Theme.accent2 }
    }
    Text {
        id: t
        anchors.centerIn: parent
        text: root.label !== "" ? root.label : (root.count > 999 ? "999+" : root.count)
        color: Theme.onAccent
        font.family: Style.family
        font.pixelSize: Style.px(11.5)
        font.bold: true
    }
    onCountChanged: if (count > 0 && Style.lively) bump.restart()
    SequentialAnimation {
        id: bump
        NumberAnimation { target: root; property: "scale"; to: 1.3; duration: 120; easing.type: Easing.OutQuad }
        NumberAnimation { target: root; property: "scale"; to: 1.0; duration: 260; easing.type: Easing.OutBack }
    }
}
