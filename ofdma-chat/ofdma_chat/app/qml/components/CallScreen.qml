import QtQuick
import QtQuick.Shapes

// Voice call: full screen while it rings or runs, a pill at the top when it is put
// aside (keep chatting during a call). Rings around the avatar pulse while it rings
// and follow the other person's voice while you talk.
Item {
    id: root
    objectName: "callScreen"
    anchors.fill: parent
    readonly property var c: Backend.call
    readonly property string st: c.state || "idle"
    readonly property bool live: st !== "idle"
    property bool minimised: false
    property real voice: 0          // smoothed level of the other person's voice
    property real leftInset: 0      // the chat list's width: the pill centres over the chat
    visible: live
    z: 80

    onStChanged: if (st === "incoming" || st === "calling" || st === "idle" || st === "ended") minimised = false
    Timer {
        interval: 50; repeat: true; running: root.st === "active"
        onTriggered: root.voice += ((root.c.levelIn || 0) - root.voice) * 0.45
    }

    // ---------------------------------------------------------------- full screen
    Rectangle {
        id: full
        anchors.fill: parent
        visible: opacity > 0
        opacity: root.live && !root.minimised ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Style.dur(240); easing.type: Easing.OutCubic } }
        color: "#0a0f1e"
        clip: true
        MouseArea { anchors.fill: parent; hoverEnabled: true }  // the app behind does not get clicks

        property real phase: 0
        NumberAnimation on phase { from: 0; to: Math.PI * 2; duration: 14000; loops: Animation.Infinite; running: full.visible && Style.lively }
        Glow {
            size: Math.max(full.width, full.height) * 1.1
            x: -size * 0.32 + Math.sin(full.phase) * 60; y: -size * 0.42 + Math.cos(full.phase) * 40
            tint: Style.c1(root.c.color || 0); strength: 0.55
        }
        Glow {
            size: Math.max(full.width, full.height) * 1.0
            x: full.width - size * 0.62 + Math.cos(full.phase) * 70; y: full.height - size * 0.55 + Math.sin(full.phase) * 50
            tint: Style.c2(root.c.color || 0); strength: 0.45
        }
        Glow {   // behind the avatar, breathing with the other voice
            size: Style.px(520) * (1 + 0.35 * root.voice)
            x: (full.width - size) / 2; y: mid.y + stage.height / 2 - size / 2
            tint: Style.c1(root.c.color || 0); strength: root.st === "active" ? 0.35 : 0.22
        }

        IconButton {
            anchors.left: parent.left; anchors.top: parent.top; anchors.margins: Style.sp(14)
            visible: root.st === "active" || root.st === "calling" || root.st === "ringing"
            icon: "chevron-down"; size: Style.px(44); tip: "Back to the chats (the call goes on)"
            color: "white"; hoverColor: "white"; hoverBackground: Style.alpha("white", 0.12)
            onClicked: root.minimised = true
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top; anchors.topMargin: Style.sp(22)
            spacing: 8
            Icon { name: "lock"; size: Style.px(14); color: Style.alpha("white", 0.6); anchors.verticalCenter: parent.verticalCenter }
            Label2 { text: "Voice call over the mesh"; color: Style.alpha("white", 0.6); size: 12.5 }
        }

        Column {
            id: mid
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -Style.px(40)
            spacing: Style.px(12)
            Item {
                id: stage
                width: Style.px(300); height: Style.px(250)
                anchors.horizontalCenter: parent.horizontalCenter
                Repeater {
                    model: 3
                    Rectangle {
                        id: ring
                        anchors.centerIn: parent
                        width: av.size; height: width; radius: width / 2
                        color: "transparent"
                        border.width: 2
                        border.color: Style.alpha("white", 0.75)
                        readonly property bool ringing: root.st === "incoming" || root.st === "ringing" || root.st === "calling"
                        property real grow: 0
                        scale: ringing ? 1 + 0.9 * grow : 1 + (0.12 + 0.16 * index) * (0.4 + 2.2 * root.voice)
                        opacity: ringing ? 0.6 * (1 - grow) : (root.st === "active" ? 0.42 - 0.11 * index : 0)
                        Behavior on scale { enabled: !ring.ringing; NumberAnimation { duration: 90 } }
                        SequentialAnimation on grow {
                            running: ring.ringing && full.visible
                            loops: Animation.Infinite
                            PauseAnimation { duration: index * 650 }
                            NumberAnimation { from: 0; to: 1; duration: 1950; easing.type: Easing.OutCubic }
                        }
                    }
                }
                Avatar {
                    id: av
                    anchors.centerIn: parent
                    size: Style.px(136)
                    initials: root.c.initials || "?"
                    colorIndex: root.c.color || 0
                    source: root.c.avatar || ""
                    SequentialAnimation on scale {
                        running: root.st === "incoming" && Style.lively
                        loops: Animation.Infinite
                        NumberAnimation { to: 1.05; duration: 500; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0; duration: 500; easing.type: Easing.InOutSine }
                    }
                }
            }
            Label2 {
                anchors.horizontalCenter: parent.horizontalCenter
                text: root.c.name || ""
                color: "white"
                size: 30
                font.weight: Font.DemiBold
            }
            Label2 {
                anchors.horizontalCenter: parent.horizontalCenter
                text: root.c.status || ""
                color: root.st === "ended" ? "#fca5a5" : Style.alpha("white", 0.78)
                size: 16
            }
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.st === "active"
                height: Style.px(30); radius: height / 2
                width: qrow.implicitWidth + 24
                color: Style.alpha("white", 0.1)
                Row {
                    id: qrow
                    anchors.centerIn: parent
                    spacing: 8
                    SignalBars { quality: root.c.bars || 0; size: Style.px(14); off: Style.alpha("white", 0.25); anchors.verticalCenter: parent.verticalCenter }
                    Label2 { text: root.c.quality || ""; color: Style.alpha("white", 0.8); size: 12.5; anchors.verticalCenter: parent.verticalCenter }
                    Label2 {
                        visible: (root.c.loss || 0) >= 2
                        text: "· " + Math.round(root.c.loss) + "% lost"
                        color: "#fcd34d"; size: 12.5; anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }

        // buttons
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Style.px(54)
            spacing: Style.px(40)
            CallButton {
                visible: root.st === "incoming"
                icon: "phone-off"; label: "Decline"; fill: "#ef4444"
                onClicked: Backend.declineCall()
            }
            CallButton {
                visible: root.st === "incoming"
                icon: "phone"; label: "Accept"; fill: "#22c55e"; wiggle: true
                onClicked: Backend.acceptCall()
            }
            CallButton {
                visible: root.st === "active" || root.st === "calling" || root.st === "ringing"
                icon: "mic"; crossed: !!root.c.muted
                label: root.c.muted ? "Unmute" : "Mute"
                fill: root.c.muted ? "white" : Style.alpha("white", 0.16)
                iconColor: root.c.muted ? "#0a0f1e" : "white"
                onClicked: Backend.muteCall(!root.c.muted)
            }
            CallButton {
                visible: root.st === "active" || root.st === "calling" || root.st === "ringing"
                icon: "phone-off"; label: root.st === "active" ? "End" : "Cancel"; fill: "#ef4444"
                onClicked: Backend.endCall()
            }
        }
        Shortcut { sequence: "Esc"; enabled: full.visible && root.st === "active"; onActivated: root.minimised = true }
    }

    // ---------------------------------------------------------------- put aside
    Rectangle {
        id: pill
        x: root.leftInset + (root.width - root.leftInset - width) / 2
        y: root.live && root.minimised ? Style.px(8) : -height - 10
        Behavior on y { NumberAnimation { duration: Style.dur(260); easing.type: Easing.OutBack } }
        height: Style.px(36)
        width: prow.implicitWidth + 28
        radius: height / 2
        color: "#16a34a"
        visible: root.live
        Rectangle { anchors.fill: parent; z: -1; radius: parent.radius; color: "black"; opacity: 0.25; anchors.topMargin: 4; anchors.bottomMargin: -4 }
        Row {
            id: prow
            anchors.centerIn: parent
            spacing: 8
            Rectangle {
                width: Style.px(8); height: width; radius: width / 2; color: "white"
                anchors.verticalCenter: parent.verticalCenter
                SequentialAnimation on opacity {
                    running: pill.visible && root.minimised
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.3; duration: 700 }
                    NumberAnimation { to: 1; duration: 700 }
                }
            }
            Icon { name: "phone"; size: Style.px(15); color: "white"; anchors.verticalCenter: parent.verticalCenter }
            Label2 {
                text: (root.c.first || "") + " · " + (root.c.status || "")
                color: "white"; size: 13; font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.minimised = false }
    }

    // a soft round glow (radial gradient fading out)
    component Glow: Shape {
        id: g
        property real size: 400
        property color tint: "white"
        property real strength: 0.5
        width: size; height: size
        ShapePath {
            strokeWidth: -1
            strokeColor: "transparent"
            fillGradient: RadialGradient {
                centerX: g.size / 2; centerY: g.size / 2; centerRadius: g.size / 2
                focalX: g.size / 2; focalY: g.size / 2
                GradientStop { position: 0.0; color: Style.alpha(g.tint, g.strength) }
                GradientStop { position: 0.45; color: Style.alpha(g.tint, g.strength * 0.35) }
                GradientStop { position: 1.0; color: Style.alpha(g.tint, 0) }
            }
            startX: 0; startY: 0
            PathLine { x: g.size; y: 0 }
            PathLine { x: g.size; y: g.size }
            PathLine { x: 0; y: g.size }
            PathLine { x: 0; y: 0 }
        }
    }

    component CallButton: Column {
        id: cb
        property string icon: "phone"
        property string label: ""
        property color fill: "#22c55e"
        property color iconColor: "white"
        property bool crossed: false
        property bool wiggle: false
        signal clicked()
        spacing: 8
        Rectangle {
            id: disc
            anchors.horizontalCenter: parent.horizontalCenter
            width: Style.px(66); height: width; radius: width / 2
            color: cb.fill
            scale: ma.pressed ? 0.9 : (ma.containsMouse ? 1.07 : 1)
            Behavior on scale { NumberAnimation { duration: Style.dur(140); easing.type: Easing.OutBack } }
            Icon {
                anchors.centerIn: parent
                name: cb.icon; size: Style.px(28); color: cb.iconColor
                SequentialAnimation on rotation {
                    running: cb.wiggle && cb.visible && Style.lively
                    loops: Animation.Infinite
                    NumberAnimation { to: -14; duration: 90 }
                    NumberAnimation { to: 14; duration: 180 }
                    NumberAnimation { to: -10; duration: 160 }
                    NumberAnimation { to: 0; duration: 90 }
                    PauseAnimation { duration: 900 }
                }
            }
            Rectangle {   // the slash of a muted microphone
                visible: cb.crossed
                anchors.centerIn: parent
                width: Style.px(34); height: 3; radius: 1.5
                rotation: -45
                color: cb.iconColor
            }
            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cb.clicked() }
        }
        Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: cb.label; color: Style.alpha("white", 0.85); size: 13 }
    }
}
