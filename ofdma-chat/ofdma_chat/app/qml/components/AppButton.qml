import QtQuick

// A raised 3D key: a lit face on a darker base that it sinks into when pressed,
// with a soft shadow under it. Kinds: primary (accent gradient), secondary, danger, ghost.
Item {
    id: root
    property string text: ""
    property string icon: ""
    property string kind: "primary"   // primary, secondary, danger, ghost
    property bool busy: false
    property bool enabled2: true
    signal clicked()
    implicitHeight: Style.px(42)
    implicitWidth: row.implicitWidth + 38
    opacity: enabled2 ? 1 : 0.45
    readonly property real radius: (height - lift) / 2
    readonly property bool flat: kind === "ghost"
    readonly property real lift: flat ? 0 : Math.max(3, Math.round(height * 0.09))
    readonly property real sink: ma.pressed ? lift : (ma.containsMouse ? -1 : 0)
    readonly property color fg: kind === "primary" ? Theme.onAccent : kind === "danger" ? "white" : (kind === "ghost" ? Theme.accent : Theme.text)
    readonly property color c1: kind === "primary" ? Theme.accent : kind === "danger" ? Theme.danger : Style.mix(Theme.surface2, Theme.text, 0.06)
    readonly property color c2: kind === "primary" ? Theme.accent2 : kind === "danger" ? Style.mix(Theme.danger, "#000000", 0.15) : Theme.surface2

    Shadow {
        visible: !root.flat
        x: 0; y: root.sink
        width: root.width; height: root.height - root.lift
        radius: root.radius
        depth: Math.max(1, (root.lift - root.sink) * 1.6 + 2)
        strength: Theme.dark ? 0.55 : 0.25
    }
    Rectangle {   // the key's side, seen below its face
        visible: !root.flat
        y: root.lift
        width: root.width; height: root.height - root.lift
        radius: root.radius
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Style.mix(root.c1, "#000000", 0.38) }
            GradientStop { position: 1; color: Style.mix(root.c2, "#000000", 0.42) }
        }
    }
    Rectangle {   // the face
        id: face
        y: Math.max(0, root.sink)
        width: root.width; height: root.height - root.lift
        radius: root.radius
        border.width: root.flat || root.kind === "secondary" ? 1 : 0
        border.color: root.flat ? Style.alpha(Theme.accent, 0.5) : Style.alpha(Theme.text, 0.08)
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: root.flat ? "transparent" : root.c1 }
            GradientStop { position: 1; color: root.flat ? "transparent" : root.c2 }
        }
        Behavior on y { NumberAnimation { duration: Style.dur(90); easing.type: Easing.OutQuad } }
        Rectangle {   // gloss on the upper half
            visible: !root.flat
            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
            anchors.margins: 1
            height: parent.height * 0.52
            radius: root.radius - 1
            bottomLeftRadius: height * 0.35; bottomRightRadius: height * 0.35
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.rgba(1, 1, 1, Theme.dark ? 0.26 : 0.4) }
                GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0.02) }
            }
        }
        Rectangle { anchors.fill: parent; radius: parent.radius; color: "white"; opacity: ma.containsMouse && !ma.pressed ? 0.08 : 0; Behavior on opacity { NumberAnimation { duration: 120 } } }
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon { visible: root.icon !== ""; name: root.icon; size: Style.px(18); color: root.fg; anchors.verticalCenter: parent.verticalCenter }
            Label2 { text: root.text; size: 14; color: root.fg; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter
                     style: root.flat ? Text.Normal : Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.18) }
        }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; enabled: root.enabled2; onClicked: root.clicked() }
}
