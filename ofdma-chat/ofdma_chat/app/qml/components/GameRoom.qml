import QtQuick
import QtQuick.Controls.Basic
import OfdmaGames 1.0

// The match on screen: its lobby, then the board, with players, viewers and the
// spectator chat beside it. Covers the window while open.
Rectangle {
    id: root
    readonly property var r: Games.room
    readonly property bool shown: !!r.id
    readonly property bool narrow: width < 900
    readonly property var cam: Games.camera
    readonly property var ko: Games.koReplay
    readonly property bool arenaOn: r.game === "arena" && r.state !== "lobby"
    anchors.fill: parent
    color: Theme.bg
    visible: opacity > 0
    opacity: shown ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }
    focus: shown && r.game === "arena"
    onShownChanged: if (shown) forceActiveFocus()

    // arena keys: arrows or WASD to drive, space to fire
    function keyName(k) {
        if (k === Qt.Key_Up || k === Qt.Key_W) return "up"
        if (k === Qt.Key_Down || k === Qt.Key_S) return "down"
        if (k === Qt.Key_Left || k === Qt.Key_A) return "left"
        if (k === Qt.Key_Right || k === Qt.Key_D) return "right"
        if (k === Qt.Key_Space) return "fire"
        return ""
    }
    // watching (or knocked out): keys move the camera instead
    function cameraKey(ev) {
        var k = ev.key
        if (k === Qt.Key_Escape && root.ko.active) { Games.stopKnockout(); return true }
        if (k === Qt.Key_Tab || k === Qt.Key_BracketRight) { Games.followStep(1); return true }
        if (k === Qt.Key_Backtab || k === Qt.Key_BracketLeft) { Games.followStep(-1); return true }
        if (!root.cam.spectating) return false
        if (k >= Qt.Key_1 && k <= Qt.Key_5) { Games.followSeat(k - Qt.Key_1); return true }
        if (k === Qt.Key_0 || k === Qt.Key_Home) { Games.setCamera("arena"); return true }
        if (k === Qt.Key_F) { Games.setCamera("follow"); return true }
        if (k === Qt.Key_Plus || k === Qt.Key_Equal) { Games.zoomBy(1.25); return true }
        if (k === Qt.Key_Minus) { Games.zoomBy(0.8); return true }
        var step = 60
        if (k === Qt.Key_Left || k === Qt.Key_A) { Games.panBy(-step, 0); return true }
        if (k === Qt.Key_Right || k === Qt.Key_D) { Games.panBy(step, 0); return true }
        if (k === Qt.Key_Up || k === Qt.Key_W) { Games.panBy(0, -step); return true }
        if (k === Qt.Key_Down || k === Qt.Key_S) { Games.panBy(0, step); return true }
        return false
    }
    Keys.onPressed: (ev) => {
        if (root.arenaOn && cameraKey(ev)) { ev.accepted = true; return }
        var n = keyName(ev.key); if (n && !ev.isAutoRepeat) { Games.key(n, true); ev.accepted = true } }
    Keys.onReleased: (ev) => { var n = keyName(ev.key); if (n && !ev.isAutoRepeat) { Games.key(n, false); ev.accepted = true } }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton }

    // ---------------------------------------------------------------- top bar
    Rectangle {
        id: bar
        width: parent.width
        height: Style.px(58)
        color: Theme.surface
        z: 3
        Row {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            IconButton { icon: "back"; tip: "Back to chats"; onClicked: Games.close() }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                Label2 { text: root.r.title || ""; size: 16; font.weight: Font.DemiBold }
                Label2 {
                    size: 12; dim: true
                    text: root.r.replay ? "Replay" :
                          root.r.state === "lobby" ? "Lobby · hosted by " + (root.r.hostName || "") :
                          root.r.state === "playing" ? (root.r.watching ? "Watching live" : "Playing") + (root.r.viewers ? " · " + root.r.viewers + " watching" : "") :
                          "Finished"
                }
            }
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Rectangle {
                visible: root.r.state === "playing" && !root.r.replay
                width: liveRow.implicitWidth + 18; height: Style.px(26); radius: height / 2
                color: Style.alpha(Theme.danger, 0.15)
                anchors.verticalCenter: parent.verticalCenter
                Row {
                    id: liveRow; anchors.centerIn: parent; spacing: 6
                    Rectangle { width: 8; height: 8; radius: 4; color: Theme.danger; anchors.verticalCenter: parent.verticalCenter
                        SequentialAnimation on opacity { loops: Animation.Infinite; running: root.shown; NumberAnimation { to: 0.2; duration: 700 } NumberAnimation { to: 1; duration: 700 } } }
                    Label2 { text: "LIVE"; size: 11.5; font.weight: Font.Bold; color: Theme.danger }
                }
            }
            AppButton { visible: root.r.replay; text: "1×"; kind: root.r.speed === 1 ? "primary" : "secondary"; implicitHeight: Style.px(32); onClicked: Games.replaySpeed(1) }
            AppButton { visible: root.r.replay; text: "4×"; kind: root.r.speed === 4 ? "primary" : "secondary"; implicitHeight: Style.px(32); onClicked: Games.replaySpeed(4) }
            AppButton { visible: !!root.r.hasReplay; text: "Share replay"; icon: "upload"; kind: "secondary"; implicitHeight: Style.px(32); onClicked: Games.shareReplay(Backend.current) }
            AppButton { visible: !root.r.replay; text: root.r.host && root.r.state === "lobby" ? "Close lobby" : "Leave"; icon: "leave"; kind: "secondary"; implicitHeight: Style.px(32); onClicked: Games.leave() }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.divider }
    }

    // ---------------------------------------------------------------- side panel
    Rectangle {
        id: side
        visible: !root.narrow
        anchors.top: bar.bottom; anchors.bottom: parent.bottom; anchors.right: parent.right
        width: root.narrow ? 0 : Style.px(300)
        color: Theme.surface
        Rectangle { width: 1; height: parent.height; color: Theme.divider }
        Column {
            id: players
            x: 16; y: 14
            width: parent.width - 32
            spacing: 8
            SectionTitle { text: root.arenaOn ? "Scoreboard" : "Players" }
            Repeater {   // the arena: who is still in, hit points and knockouts; press a row to follow
                model: root.arenaOn ? Games.scoreboard : []
                Rectangle {
                    width: players.width; height: Style.px(34); radius: 8
                    color: modelData.followed ? Style.alpha("#facc15", 0.16) : sbMouse.containsMouse ? Style.alpha(Theme.text, 0.06) : "transparent"
                    Row {
                        x: 6; anchors.verticalCenter: parent.verticalCenter
                        spacing: 8
                        Rectangle { width: Style.px(12); height: width; radius: width / 2; color: modelData.color; opacity: modelData.alive ? 1 : 0.35; anchors.verticalCenter: parent.verticalCenter }
                        Label2 {
                            width: players.width - Style.px(12) - 8 - stat.width - 22
                            text: (modelData.me ? "You" : modelData.name) + (modelData.followed ? "  👁" : "")
                            size: 13.5; elide: Text.ElideRight; dim: !modelData.alive
                            font.weight: modelData.followed ? Font.DemiBold : Font.Normal
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Row {
                            id: stat
                            spacing: 8
                            anchors.verticalCenter: parent.verticalCenter
                            Rectangle {
                                visible: modelData.alive
                                width: Style.px(46); height: Style.px(6); radius: 3; color: Style.alpha(Theme.text, 0.12)
                                anchors.verticalCenter: parent.verticalCenter
                                Rectangle { width: parent.width * modelData.hp / 100; height: parent.height; radius: 3; color: modelData.hp > 40 ? "#22c55e" : "#ef4444" }
                            }
                            Label2 { visible: !modelData.alive; text: modelData.place ? "#" + modelData.place : "out"; size: 12; dim: true; anchors.verticalCenter: parent.verticalCenter }
                            Label2 { text: "⚔ " + modelData.kills; size: 12.5; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                    MouseArea { id: sbMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Games.followSeat(modelData.seat) }
                }
            }
            SectionTitle { text: "Knockouts"; visible: root.arenaOn }
            Label2 { visible: root.arenaOn && Games.knockouts.length === 0; text: "Knockouts show here with a replay."; size: 12.5; dim: true }
            Repeater {   // instant replays of each knockout, newest first
                model: root.arenaOn ? Games.knockouts.slice(0, 4) : []
                Rectangle {
                    width: players.width; height: Style.px(32); radius: 8
                    color: modelData.playing ? Style.alpha(Theme.accent, 0.18) : koMouse.containsMouse ? Style.alpha(Theme.text, 0.06) : "transparent"
                    Row {
                        x: 6; anchors.verticalCenter: parent.verticalCenter
                        spacing: 8
                        Icon { name: "play"; size: Style.px(14); color: Theme.accent; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { width: players.width - Style.px(14) - 60; text: modelData.text; size: 12.5; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { text: modelData.time; size: 11.5; dim: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { id: koMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Games.playKnockout(modelData.i) }
                }
            }
            Chip { visible: root.arenaOn; text: "Replay knockouts by themselves"; checked: !!root.cam.autoReplay; onClicked: Games.setAutoReplay(!root.cam.autoReplay) }
            Repeater {
                model: root.arenaOn ? [] : (root.r.seats || [])
                Row {
                    width: players.width
                    spacing: 10
                    Rectangle { width: Style.px(14); height: width; radius: width / 2; color: modelData.color; anchors.verticalCenter: parent.verticalCenter; opacity: modelData.empty ? 0.35 : 1 }
                    Label2 {
                        width: parent.width - Style.px(14) - 10
                        text: modelData.name + (modelData.colorName ? " · " + modelData.colorName : "")
                        dim: modelData.empty; size: 13.5; elide: Text.ElideRight
                        font.weight: root.r.turnSeat === index ? Font.Bold : Font.Normal
                    }
                }
            }
            Label2 { visible: !!root.r.viewers; text: "👀 " + root.r.viewers + " watching"; size: 12.5; dim: true }
            Row {
                spacing: 4
                Repeater {
                    model: ["👏", "🔥", "😂", "😱", "🎉", "💀"]
                    Rectangle {
                        width: Style.px(36); height: width; radius: width / 2
                        color: em.containsMouse ? Style.alpha(Theme.text, 0.1) : "transparent"
                        Label2 { anchors.centerIn: parent; text: modelData; size: 18 }
                        MouseArea { id: em; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Games.react(modelData) }
                    }
                }
            }
            SectionTitle { text: "Chat" }
        }
        ListView {
            id: talk
            anchors.top: players.bottom; anchors.topMargin: 6
            anchors.bottom: sayField.top; anchors.bottomMargin: 8
            x: 16; width: parent.width - 32
            clip: true
            spacing: 6
            model: Games.sayLines
            onCountChanged: positionViewAtEnd()
            delegate: Label2 {
                width: talk.width
                wrapMode: Text.WordWrap
                size: 13
                textFormat: Text.StyledText
                text: "<b>" + (modelData.me ? "You" : modelData.name) + "</b>  " + modelData.text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
            }
        }
        Field {
            id: sayField
            anchors.bottom: parent.bottom; anchors.bottomMargin: 14
            x: 16; width: parent.width - 32
            placeholderText: root.r.watching ? "Say something to everyone watching" : "Say something"
            enabled: !root.r.replay
            onAccepted: { Games.say(text); text = "" }
        }
    }

    // ---------------------------------------------------------------- the stage
    Item {
        id: stage
        anchors.top: bar.bottom; anchors.bottom: parent.bottom; anchors.left: parent.left
        anchors.right: side.visible ? side.left : parent.right

        // lobby
        Flickable {
            visible: root.r.state === "lobby"
            anchors.fill: parent
            contentHeight: lobby.implicitHeight + 40
            clip: true
            Column {
                id: lobby
                width: Math.min(parent.width - 48, Style.px(640))
                x: (parent.width - width) / 2
                y: 28
                spacing: 18
                // header: game, what to do, start
                Row {
                    width: parent.width
                    spacing: 14
                    Rectangle {
                        width: Style.px(54); height: width; radius: Style.px(16)
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: root.r.game === "arena" ? "#f97316" : "#16a34a" }
                            GradientStop { position: 1; color: root.r.game === "arena" ? "#db2777" : "#2563eb" }
                        }
                        Icon { anchors.centerIn: parent; name: root.r.game === "arena" ? "sword" : "dice"; size: parent.width * 0.5; color: "white" }
                    }
                    Column {
                        width: parent.width - Style.px(54) - 14
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Label2 { text: root.r.game === "arena" ? "Arena battle" : "Ludo"; size: 22; font.weight: Font.Bold; font.letterSpacing: -0.3 }
                        Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 13
                            text: root.r.host ? "Add the computer to empty seats or wait for others to join. Start when everyone in a seat is ready."
                                              : "Take a free seat and press Ready, or just watch." }
                    }
                }

                // seats as tiles
                Flow {
                    width: parent.width
                    spacing: 12
                    Repeater {
                        model: root.r.seats || []
                        Rectangle {
                            id: seatTile
                            readonly property bool me: index === root.r.mySeat
                            width: (lobby.width - 12) / 2
                            height: Style.px(132)
                            radius: Style.radius + 2
                            color: modelData.empty ? "transparent" : Theme.surface2
                            border.width: modelData.empty ? 1.5 : 1
                            border.color: me ? Style.alpha(modelData.color, 0.8) : (modelData.empty ? Style.alpha(Theme.text, 0.14) : Style.alpha(Theme.text, 0.06))
                            // a filled seat stands up off the page: shadow and a coloured side
                            Shadow { z: -2; anchors.fill: parent; radius: parent.radius; visible: !modelData.empty; depth: seatTile.me ? 14 : 10 }
                            Rectangle { z: -1; visible: !modelData.empty; anchors.fill: parent; anchors.topMargin: Style.px(5); anchors.bottomMargin: -Style.px(5)
                                radius: parent.radius; color: Qt.darker(modelData.color, Theme.dark ? 2.6 : 1.5) }
                            // pop in when someone sits down
                            property bool wasEmpty: modelData.empty
                            onWasEmptyChanged: if (!wasEmpty && Style.anim > 0) seatPop.restart()
                            SequentialAnimation {
                                id: seatPop
                                NumberAnimation { target: seatTile; property: "scale"; from: 0.9; to: 1.03; duration: Style.dur(180); easing.type: Easing.OutCubic }
                                NumberAnimation { target: seatTile; property: "scale"; to: 1; duration: Style.dur(260); easing.type: Easing.OutBack }
                            }
                            // light along the top edge
                            Rectangle {
                                visible: !modelData.empty
                                anchors.fill: parent; radius: parent.radius
                                gradient: Gradient {
                                    GradientStop { position: 0; color: Qt.rgba(1, 1, 1, Theme.dark ? 0.07 : 0.5) }
                                    GradientStop { position: 0.5; color: "transparent" }
                                }
                            }
                            // colour wash in the corner
                            Rectangle {
                                visible: !modelData.empty
                                anchors.fill: parent; radius: parent.radius
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0; color: Style.alpha(modelData.color, 0.16) }
                                    GradientStop { position: 0.7; color: "transparent" }
                                }
                            }
                            Rectangle {
                                id: seatAv
                                x: Style.px(16); y: Style.px(16)
                                width: Style.px(44); height: width; radius: width / 2
                                color: modelData.empty ? "transparent" : modelData.color
                                border.width: modelData.empty ? 2 : 0
                                border.color: Style.alpha(modelData.color, 0.7)
                                // a lit ball for a filled seat, a slow breathing ring for an empty one
                                Rectangle { visible: !modelData.empty; anchors.fill: parent; radius: width / 2
                                    gradient: Gradient { GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.35) } GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0) } GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0.25) } } }
                                Rectangle { visible: !modelData.empty; x: parent.width * 0.2; y: parent.height * 0.1; width: parent.width * 0.3; height: width * 0.7; radius: height / 2; color: Qt.rgba(1, 1, 1, 0.45); rotation: -30 }
                                SequentialAnimation on scale {
                                    running: modelData.empty && Style.anim > 0 && seatTile.visible; loops: Animation.Infinite
                                    onStopped: seatAv.scale = 1
                                    NumberAnimation { to: 1.08; duration: 900; easing.type: Easing.InOutSine }
                                    NumberAnimation { to: 1.0; duration: 900; easing.type: Easing.InOutSine }
                                }
                                Icon { anchors.centerIn: parent; name: modelData.empty ? "plus" : (modelData.ai ? "settings" : "user"); size: parent.width * 0.48; color: modelData.empty ? modelData.color : "white" }
                            }
                            Column {
                                anchors.left: seatAv.right; anchors.leftMargin: Style.px(12)
                                anchors.right: parent.right; anchors.rightMargin: Style.px(12)
                                anchors.verticalCenter: seatAv.verticalCenter
                                spacing: 2
                                Label2 { width: parent.width; text: "Seat " + (index + 1) + (modelData.colorName ? " · " + modelData.colorName : ""); size: 11.5; dim: true; elide: Text.ElideRight }
                                Label2 { width: parent.width; text: modelData.name; size: 15; font.weight: Font.DemiBold; elide: Text.ElideRight; opacity: modelData.empty ? 0.7 : 1 }
                            }
                            Row {
                                x: Style.px(16)
                                anchors.bottom: parent.bottom; anchors.bottomMargin: Style.px(14)
                                spacing: 6
                                Rectangle {
                                    visible: !modelData.empty && (modelData.ai || index === 0 || modelData.ready !== undefined)
                                    anchors.verticalCenter: parent.verticalCenter
                                    height: Style.px(24); width: stl.implicitWidth + 18; radius: height / 2
                                    readonly property bool ok: modelData.ai || index === 0 || modelData.ready
                                    color: ok ? Style.alpha("#22c55e", 0.16) : Style.alpha(Theme.text, 0.08)
                                    Label2 { id: stl; anchors.centerIn: parent; size: 12; font.weight: Font.DemiBold
                                        color: parent.ok ? "#4ade80" : Theme.textDim
                                        text: modelData.ai ? "Computer" : (index === 0 ? "Host" : (modelData.ready ? "✓ Ready" : "Not ready")) }
                                }
                                AppButton { visible: modelData.empty && !(root.r.mySeat === 0 && root.r.host); text: "Sit here"; kind: "secondary"; implicitHeight: Style.px(30); onClicked: Games.takeSeat(index) }
                                AppButton { visible: root.r.host && index > 0 && (modelData.empty || modelData.ai); text: modelData.ai ? "Remove" : "Add computer"; icon: modelData.ai ? "" : "plus"; kind: "ghost"; implicitHeight: Style.px(30); onClicked: Games.setAi(index, !modelData.ai) }
                            }
                        }
                    }
                }

                Row {
                    spacing: 10
                    AppButton { visible: root.r.host; text: "Start match"; icon: "play"; implicitHeight: Style.px(44); enabled2: root.r.canStart; onClicked: Games.start() }
                    AppButton {
                        visible: !root.r.host && root.r.mySeat >= 0
                        readonly property bool on: root.r.mySeat >= 0 && root.r.seats && root.r.seats[root.r.mySeat] ? root.r.seats[root.r.mySeat].ready : false
                        text: on ? "Not ready" : "I'm ready"; kind: on ? "secondary" : "primary"; implicitHeight: Style.px(44)
                        onClicked: Games.ready(!on)
                    }
                    AppButton { visible: root.r.host; text: "Invite to this chat"; icon: "chat"; kind: "secondary"; implicitHeight: Style.px(44); enabled2: Backend.current !== ""; onClicked: { Games.invite(Backend.current, root.r.id); Backend.toast("Invite sent") } }
                }

                // house rules: one grouped list with switches and steppers
                SectionTitle { text: "House rules"; visible: (root.r.options || []).length > 0 }
                Rectangle {
                    visible: (root.r.options || []).length > 0
                    width: parent.width
                    height: rules.implicitHeight
                    radius: Style.radius + 2
                    color: Theme.surface2
                    border.color: Style.alpha(Theme.text, 0.06)
                    Column {
                        id: rules
                        width: parent.width
                        Repeater {
                            model: root.r.options || []
                            Item {
                                width: rules.width
                                height: Math.max(Style.px(52), ol.implicitHeight + Style.px(20))
                                Rectangle { visible: index > 0; x: Style.px(16); width: parent.width - Style.px(32); height: 1; color: Theme.divider; opacity: 0.7 }
                                Label2 { id: ol; x: Style.px(16); width: parent.width - ctl.width - Style.px(44); anchors.verticalCenter: parent.verticalCenter; text: modelData.label; size: 13.5; wrapMode: Text.WordWrap }
                                Row {
                                    id: ctl
                                    anchors.right: parent.right; anchors.rightMargin: Style.px(14)
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 6
                                    Toggle {
                                        visible: modelData.kind === "bool"
                                        anchors.verticalCenter: parent.verticalCenter
                                        checked: !!modelData.value
                                        opacity: root.r.host ? 1 : 0.6
                                        enabled: root.r.host
                                        onToggled: (on) => Games.setOption(modelData.key, on ? 1 : 0)
                                    }
                                    IconButton { visible: modelData.kind === "int" && root.r.host; icon: "minus"; size: Style.px(28); background: Style.alpha(Theme.text, 0.06); onClicked: Games.setOption(modelData.key, Math.max(0, modelData.value - (modelData.value > 30 ? 30 : 5))) }
                                    Label2 { visible: modelData.kind === "int"; text: modelData.value; size: 14; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter; width: Style.px(30); horizontalAlignment: Text.AlignHCenter }
                                    IconButton { visible: modelData.kind === "int" && root.r.host; icon: "plus"; size: Style.px(28); background: Style.alpha(Theme.text, 0.06); onClicked: Games.setOption(modelData.key, modelData.value + (modelData.value >= 30 ? 30 : 5)) }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Ludo
        Item {
            visible: root.r.game === "ludo" && root.r.state !== "lobby"
            anchors.fill: parent
            LudoBoard {
                id: ludo
                anchors.top: parent.top; anchors.topMargin: 16
                anchors.bottom: ludoBar.top; anchors.bottomMargin: 12
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - 32
                MouseArea {
                    anchors.fill: parent
                    cursorShape: root.r.myTurn && root.r.phase === "move" ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: (m) => {
                        var t = ludo.tokenAt(m.x, m.y)
                        if (t >= 0) Games.move(t)
                        else if (root.r.myTurn && root.r.phase === "roll") Games.roll()
                    }
                }
            }
            Rectangle {
                id: ludoBar
                anchors.bottom: parent.bottom; anchors.bottomMargin: 14
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width - 32, Style.px(560))
                height: Style.px(70)
                radius: Style.radius
                color: Theme.surface2
                Item {   // the die: a lit cube that tumbles and bounces when it rolls
                    id: die
                    x: 10; anchors.verticalCenter: parent.verticalCenter
                    width: Style.px(58); height: width
                    property real jump: 0
                    Rectangle {   // its shadow on the bar, smaller while it is in the air
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: parent.height * 0.78
                        width: parent.width * (0.62 - die.jump * 0.012); height: width * 0.3; radius: height / 2
                        color: "black"; opacity: 0.32 - die.jump * 0.008
                    }
                    Dice3D {
                        id: cube
                        width: parent.width; height: width
                        y: -die.jump
                        value: Math.max(1, root.r.die || 1)
                        tint: "#fbfbfd"
                        pipColor: root.r.turnColor ? root.r.turnColor : "#0f172a"
                        opacity: root.r.die ? 1 : 0.75
                    }
                    ParallelAnimation {
                        id: roll
                        NumberAnimation { target: cube; property: "rx"; from: 360 + Math.random() * 360; to: 0; duration: Style.dur(760); easing.type: Easing.OutCubic }
                        NumberAnimation { target: cube; property: "ry"; from: -540 + Math.random() * 180; to: 0; duration: Style.dur(760); easing.type: Easing.OutCubic }
                        NumberAnimation { target: cube; property: "rz"; from: 180; to: 0; duration: Style.dur(760); easing.type: Easing.OutQuad }
                        SequentialAnimation {
                            NumberAnimation { target: die; property: "jump"; to: 22; duration: Style.dur(220); easing.type: Easing.OutQuad }
                            NumberAnimation { target: die; property: "jump"; to: 0; duration: Style.dur(320); easing.type: Easing.OutBounce }
                        }
                    }
                    Connections { target: Games; function onRoomChanged() { if (root.r.phase === "move" && root.r.die !== die.lastDie) { die.lastDie = root.r.die; roll.restart() } else if (root.r.phase !== "move") die.lastDie = -1 } }
                    property int lastDie: -1
                }
                Column {
                    anchors.left: die.right; anchors.leftMargin: 12
                    anchors.right: rollBtn.left; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Label2 {
                        width: parent.width; size: 14.5; font.weight: Font.DemiBold; elide: Text.ElideRight
                        text: root.r.state === "ended" ? root.r.result :
                              root.r.myTurn ? (root.r.phase === "roll" ? "Your turn: roll the die" : "Pick a glowing token") :
                              (root.r.turnName ? root.r.turnName + "'s turn" : "")
                    }
                    Label2 { width: parent.width; text: root.r.last || ""; size: 12; dim: true; elide: Text.ElideRight }
                }
                AppButton {
                    id: rollBtn
                    anchors.right: parent.right; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Roll"; icon: "dice"
                    visible: !!root.r.myTurn && root.r.phase === "roll"
                    onClicked: Games.roll()
                }
            }
        }

        // arena
        Item {
            visible: root.r.game === "arena" && root.r.state !== "lobby"
            anchors.fill: parent
            ArenaView {
                id: arenaView
                anchors.fill: parent; anchors.margins: 10
                clip: true
                // drag to look around, wheel to zoom, press a vehicle to follow it
                MouseArea {
                    anchors.fill: parent
                    property real lx: 0
                    property real ly: 0
                    property bool dragged: false
                    cursorShape: pressed && dragged ? Qt.ClosedHandCursor : Qt.ArrowCursor
                    onPressed: (m) => { lx = m.x; ly = m.y; dragged = false; root.forceActiveFocus() }
                    onPositionChanged: (m) => {
                        if (!pressed) return
                        if (!dragged && Math.abs(m.x - lx) + Math.abs(m.y - ly) < 6) return
                        dragged = true
                        Games.panBy(lx - m.x, ly - m.y); lx = m.x; ly = m.y
                    }
                    onClicked: (m) => { if (!dragged) { var s = arenaView.seatAt(m.x, m.y); if (s >= 0) Games.followSeat(s) } }
                    onWheel: (w) => Games.zoomBy(w.angleDelta.y > 0 ? 1.15 : 1 / 1.15)
                }
            }
            Rectangle {   // a frame round the arena while a knockout replay plays
                anchors.fill: arenaView
                color: "transparent"
                border.color: "#f59e0b"; border.width: 3
                visible: !!root.ko.active
            }

            // the camera: whole arena, follow a vehicle, or look around freely
            Rectangle {
                id: camBar
                anchors.top: parent.top; anchors.topMargin: 18; anchors.left: parent.left; anchors.leftMargin: 20
                width: camRow.implicitWidth + 12; height: Style.px(40); radius: height / 2
                color: Style.alpha("#0f172a", 0.78)
                visible: !root.ko.active
                Row {
                    id: camRow
                    anchors.centerIn: parent
                    spacing: 4
                    Repeater {
                        model: [["arena", "Whole arena"], ["follow", "Follow"], ["free", "Free"]]
                        Rectangle {
                            width: camLabel.implicitWidth + 22; height: Style.px(30); radius: height / 2
                            color: root.cam.mode === modelData[0] ? Theme.accent : camMouse.containsMouse ? Style.alpha("#ffffff", 0.12) : "transparent"
                            Label2 { id: camLabel; anchors.centerIn: parent; text: modelData[1]; size: 12.5; color: "white"; font.weight: Font.Medium }
                            MouseArea { id: camMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Games.setCamera(modelData[0]) }
                        }
                    }
                    Rectangle { width: 1; height: Style.px(22); color: Style.alpha("#ffffff", 0.2); anchors.verticalCenter: parent.verticalCenter; visible: root.cam.mode === "follow" }
                    Label2 { visible: root.cam.mode === "follow"; text: "‹"; size: 22; color: "white"; anchors.verticalCenter: parent.verticalCenter
                        MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: Games.followStep(-1) } }
                    Row {
                        visible: root.cam.mode === "follow" && !!root.cam.name
                        spacing: 6
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle { width: Style.px(10); height: width; radius: width / 2; color: root.cam.color || "white"; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { text: root.cam.name || ""; size: 13; color: "white"; font.weight: Font.DemiBold }
                    }
                    Label2 { visible: root.cam.mode === "follow"; text: "›"; size: 22; color: "white"; anchors.verticalCenter: parent.verticalCenter
                        MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: Games.followStep(1) } }
                    Rectangle { width: 1; height: Style.px(22); color: Style.alpha("#ffffff", 0.2); anchors.verticalCenter: parent.verticalCenter }
                    Label2 { text: "−"; size: 20; color: "white"; anchors.verticalCenter: parent.verticalCenter
                        MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: Games.zoomBy(0.8) } }
                    Label2 { text: "+"; size: 20; color: "white"; anchors.verticalCenter: parent.verticalCenter
                        MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: Games.zoomBy(1.25) } }
                    Item { width: 4; height: 1 }
                }
            }

            // knockout replay banner
            Rectangle {
                visible: !!root.ko.active
                anchors.top: parent.top; anchors.topMargin: 18
                anchors.horizontalCenter: parent.horizontalCenter
                width: koRow.implicitWidth + 24; height: Style.px(48); radius: 12
                color: Style.alpha("#0f172a", 0.85)
                border.color: "#f59e0b"
                Row {
                    id: koRow
                    anchors.centerIn: parent
                    spacing: 12
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        Label2 { text: "⏪ Replay · " + (root.ko.text || ""); size: 14; color: "white"; font.weight: Font.DemiBold }
                        Rectangle {
                            width: parent.width; height: 3; radius: 2; color: Style.alpha("#ffffff", 0.2)
                            Rectangle { width: parent.width * (root.ko.progress || 0); height: parent.height; radius: 2; color: "#f59e0b" }
                        }
                    }
                    AppButton { text: "Back to live"; kind: "secondary"; implicitHeight: Style.px(32); anchors.verticalCenter: parent.verticalCenter; onClicked: Games.stopKnockout() }
                }
            }

            // kill list, newest first, under the clock
            Column {
                anchors.top: parent.top; anchors.topMargin: 48; anchors.right: parent.right; anchors.rightMargin: 20
                spacing: 6
                Repeater {
                    model: (Games.killFeed || []).filter(function (k) { return k.ago < 10 }).slice(0, 5)
                    Rectangle {
                        anchors.right: parent.right
                        width: feedRow.implicitWidth + 20; height: Style.px(28); radius: height / 2
                        color: Style.alpha("#0f172a", 0.78)
                        opacity: modelData.ago > 7 ? Math.max(0, 1 - (modelData.ago - 7) / 3) : 1
                        Row {
                            id: feedRow
                            anchors.centerIn: parent
                            spacing: 6
                            Label2 { text: modelData.zone ? "☠ Zone" : modelData.killer; size: 12.5; color: modelData.killerColor; font.weight: Font.DemiBold }
                            Label2 { text: modelData.zone ? "caught" : (modelData.self ? "knocked out" : "⚔"); size: 12.5; color: "white" }
                            Label2 { text: modelData.self ? "themselves" : modelData.victim; size: 12.5; color: modelData.victimColor; font.weight: Font.DemiBold }
                        }
                    }
                }
            }

            // minimap, whenever the camera shows only part of the arena
            Rectangle {
                id: minimapBox
                visible: root.cam.mode !== "arena"
                anchors.bottom: parent.bottom; anchors.bottomMargin: 18; anchors.right: parent.right; anchors.rightMargin: 18
                width: Style.px(200); height: (width - 8) * 0.75 + 8; radius: 10
                color: Style.alpha("#0f172a", 0.8)
                border.color: Style.alpha("#ffffff", 0.25)
                ArenaMinimap {
                    id: minimap
                    anchors.fill: parent; anchors.margins: 4
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: (m) => Games.minimapClicked(m.x / minimap.width, m.y / minimap.height)
                    }
                }
            }

            Label2 {
                anchors.bottom: parent.bottom; anchors.bottomMargin: 16
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.r.state === "playing" && !root.ko.active
                text: root.cam.spectating ? "Tab follows the next vehicle · drag or arrows to look around · wheel zooms"
                                          : "Arrows or WASD drive · Space fires"
                size: 12.5; color: "white"; opacity: 0.7
            }
            Label2 {
                anchors.top: parent.top; anchors.topMargin: 16; anchors.right: parent.right; anchors.rightMargin: 20
                text: root.r.seconds !== undefined ? Math.floor(root.r.seconds / 60) + ":" + ("0" + root.r.seconds % 60).slice(-2) : ""
                size: 16; color: "white"; font.weight: Font.DemiBold
            }
        }

        // result banner
        Rectangle {
            visible: root.r.state === "ended" && !!root.r.result
            anchors.centerIn: parent
            width: resultText.implicitWidth + 60; height: Style.px(64)
            radius: height / 2
            color: Style.alpha(Theme.surface, 0.92)
            border.color: Theme.accent
            Label2 { id: resultText; anchors.centerIn: parent; text: "🏆 " + (root.r.result || ""); size: 20; font.weight: Font.Bold }
        }

        // floating reactions
        Repeater {
            id: floaters
            model: ListModel { id: floatModel }
            Label2 {
                id: fl
                text: model.e
                size: 34
                x: model.x * stage.width
                y: stage.height - 80
                NumberAnimation on y { to: stage.height * 0.25; duration: 2200; easing.type: Easing.OutCubic }
                NumberAnimation on opacity { from: 1; to: 0; duration: 2200 }
            }
        }
        Timer { id: floatClear; interval: 2500; onTriggered: if (floatModel.count) floatModel.remove(0) }
        Connections {
            target: Games
            function onEmoji(who, e) { floatModel.append({ e: e, x: 0.15 + Math.random() * 0.7 }); floatClear.restart() }
        }

        Label2 {
            anchors.centerIn: parent
            visible: root.r.state === "playing" && !root.r.synced
            text: "Catching up with the match…"; dim: true; size: 15
        }
    }
}
