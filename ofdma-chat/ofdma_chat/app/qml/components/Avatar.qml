import QtQuick

// Gradient circle with initials or emoji, or a picture; optional online dot and ring.
Item {
    id: root
    property real size: 44
    property string initials: "?"
    property int colorIndex: 0
    property string source: ""
    property bool online: false
    property bool showOnline: false
    property bool ring: false
    property color dotBorder: Theme.surface
    width: size
    height: size

    readonly property bool emoji: initials.length > 0 && initials.charCodeAt(0) > 0x2000 && !/^[A-Za-z0-9]/.test(initials)

    Rectangle {
        id: ringRect
        visible: root.ring
        anchors.centerIn: parent
        width: root.size + 6
        height: width
        radius: width / 2
        color: "transparent"
        border.width: 2
        border.color: Theme.accent
        opacity: 0.9
        SequentialAnimation on opacity {
            running: root.ring && Style.lively
            loops: Animation.Infinite
            NumberAnimation { to: 0.35; duration: 1200; easing.type: Easing.InOutSine }
            NumberAnimation { to: 0.95; duration: 1200; easing.type: Easing.InOutSine }
        }
    }
    Shadow {
        anchors.fill: parent
        radius: width / 2
        depth: Math.max(2, root.size * 0.07)
        strength: Theme.dark ? 0.45 : 0.18
    }
    Rectangle {
        id: disc
        anchors.fill: parent
        radius: width / 2
        visible: pic.status !== Image.Ready
        gradient: Gradient {
            GradientStop { position: 0.0; color: Style.c1(root.colorIndex) }
            GradientStop { position: 1.0; color: Style.c2(root.colorIndex) }
        }
        Text {
            anchors.centerIn: parent
            text: root.initials
            color: "white"
            font.family: Style.family
            font.pixelSize: root.emoji ? root.size * 0.5 : root.size * 0.38
            font.weight: Font.DemiBold
        }
    }
    RoundImage {
        id: pic
        anchors.fill: parent
        radius: width / 2
        source: root.source
        visible: root.source !== ""
        sourceSize: Qt.size(root.size * 2, root.size * 2)
    }
    // light from the top left: the disc reads as a sphere
    Rectangle {
        anchors.fill: parent
        radius: width / 2
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.30) }
            GradientStop { position: 0.42; color: Qt.rgba(1, 1, 1, 0.0) }
            GradientStop { position: 0.72; color: Qt.rgba(0, 0, 0, 0.0) }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.30) }
        }
    }
    Rectangle {
        x: root.size * 0.17; y: root.size * 0.1
        width: root.size * 0.34; height: width * 0.55
        radius: height / 2
        rotation: -32
        color: "white"
        opacity: 0.26
    }
    Rectangle {
        id: dot
        visible: root.showOnline
        width: Math.max(9, root.size * 0.27)
        height: width
        radius: width / 2
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: root.size * 0.01
        anchors.bottomMargin: root.size * 0.01
        color: Theme.online
        border.width: Math.max(2, root.size * 0.045)
        border.color: root.dotBorder
        scale: root.online ? 1 : 0
        Behavior on scale { NumberAnimation { duration: Style.dur(300); easing.type: Easing.OutBack } }
    }
}
