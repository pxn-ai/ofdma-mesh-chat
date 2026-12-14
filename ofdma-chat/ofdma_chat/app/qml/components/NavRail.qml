import QtQuick

// Slim bar on the far left of wide windows: the app's main places, with an
// unread count on Chats, a live dot on Games and the radio state on Network.
Rectangle {
    id: root
    property string section: "chats"
    signal chats()
    signal games()
    signal network()
    signal newGroup()
    signal settings()
    signal profile()
    width: Style.px(72)
    color: Theme.dark ? Style.mix(Theme.bg, "#000000", 0.25) : Style.mix(Theme.bg, Theme.text, 0.04)

    readonly property bool gamesLive: {
        var m = Games.matches || []
        for (var i = 0; i < m.length; i++) if (m[i].state === "playing") return true
        return false
    }
    readonly property color netColor: !Backend.network.connected ? Theme.danger
        : (Backend.network.peers && Backend.network.peers.length > 0 ? Theme.online : "#f59e0b")

    component RailButton: Item {
        id: rb
        property string icon: ""
        property string label: ""
        property bool active: false
        property int badge: 0
        property color dot: "transparent"
        signal clicked()
        width: root.width
        height: Style.px(58)
        // active marker on the left edge
        Rectangle {
            x: 0
            anchors.verticalCenter: pill.verticalCenter
            width: 4
            height: rb.active ? Style.px(22) : (ma.containsMouse ? Style.px(10) : 0)
            radius: 2
            color: Theme.accent
            Behavior on height { NumberAnimation { duration: Style.dur(200); easing.type: Easing.OutCubic } }
        }
        Shadow {
            anchors.fill: pill
            radius: pill.radius
            depth: 6
            strength: Theme.dark ? 0.7 : 0.3
            opacity: rb.active ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }
        }
        Rectangle {   // the pill's side, under its face, for depth
            anchors.fill: pill
            anchors.topMargin: 3; anchors.bottomMargin: -3
            radius: pill.radius
            color: Style.mix(Theme.accent, "#000000", 0.45)
            opacity: rb.active ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }
        }
        Rectangle {
            id: pill
            anchors.horizontalCenter: parent.horizontalCenter
            y: Style.px(4) + (ma.pressed ? 2 : 0)
            width: Style.px(44)
            height: Style.px(32)
            radius: height / 2
            color: ma.containsMouse && !rb.active ? Style.alpha(Theme.text, 0.07) : "transparent"
            Behavior on color { ColorAnimation { duration: Style.dur(160) } }
            Behavior on y { NumberAnimation { duration: Style.dur(90) } }
            Rectangle {   // lit accent face when active
                anchors.fill: parent
                radius: parent.radius
                opacity: rb.active ? 1 : 0
                scale: rb.active ? 1 : 0.6
                Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }
                Behavior on scale { NumberAnimation { duration: Style.dur(320); easing.type: Easing.OutBack } }
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Theme.accent }
                    GradientStop { position: 1; color: Theme.accent2 }
                }
                Rectangle {
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                    anchors.margins: 1
                    height: parent.height * 0.5
                    radius: parent.radius
                    bottomLeftRadius: 4; bottomRightRadius: 4
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.3) }
                        GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0.02) }
                    }
                }
            }
            Icon {
                anchors.centerIn: parent
                name: rb.icon
                size: Style.px(21)
                color: rb.active ? Theme.onAccent : (ma.containsMouse ? Theme.text : Theme.textDim)
                scale: ma.pressed ? 0.85 : 1
                Behavior on scale { NumberAnimation { duration: Style.dur(120); easing.type: Easing.OutBack } }
            }
            Rectangle {
                visible: rb.badge > 0
                x: parent.width - width / 2 - 4
                y: -3
                height: Style.px(17)
                width: Math.max(height, bt.implicitWidth + 8)
                radius: height / 2
                color: Theme.accent
                border.width: 2
                border.color: root.color
                Label2 { id: bt; anchors.centerIn: parent; text: rb.badge > 99 ? "99+" : rb.badge; size: 10; color: Theme.onAccent; font.bold: true }
            }
            Rectangle {
                visible: rb.badge === 0 && rb.dot.a > 0
                x: parent.width - width - 6
                y: 3
                width: Style.px(9); height: width; radius: width / 2
                color: rb.dot
                border.width: 2
                border.color: root.color
            }
        }
        Label2 {
            anchors.horizontalCenter: parent.horizontalCenter
            y: pill.y + pill.height + Style.px(3)
            text: rb.label
            size: 10.5
            font.weight: rb.active ? Font.DemiBold : Font.Medium
            color: rb.active ? Theme.text : Theme.textDim
        }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: rb.clicked() }
    }

    // logo
    Rectangle {
        id: logo
        anchors.horizontalCenter: parent.horizontalCenter
        y: Style.px(14)
        width: Style.px(40); height: width
        radius: Style.px(13)
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.accent }
            GradientStop { position: 1; color: Theme.accent2 }
        }
        Icon { anchors.centerIn: parent; name: "wave"; size: Style.px(22); color: "white" }
    }

    Column {
        anchors.top: logo.bottom
        anchors.topMargin: Style.px(18)
        width: parent.width
        spacing: Style.px(2)
        RailButton { icon: "chat"; label: "Chats"; active: root.section === "chats"; badge: Backend.totalUnread; onClicked: root.chats() }
        RailButton { icon: "game"; label: "Games"; active: root.section === "GameHub"; dot: root.gamesLive ? "#ef4444" : "transparent"; onClicked: root.games() }
        RailButton { icon: "mesh"; label: "Network"; active: root.section === "Network"; dot: root.netColor; onClicked: root.network() }
    }

    Column {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Style.px(14)
        width: parent.width
        spacing: Style.px(2)
        RailButton { icon: "chat-plus"; label: "New"; active: root.section === "NewGroup"; onClicked: root.newGroup() }
        RailButton { icon: "settings"; label: "Settings"; active: root.section === "Settings"; onClicked: root.settings() }
        Item {
            width: root.width
            height: Style.px(52)
            Avatar {
                anchors.centerIn: parent
                size: Style.px(36)
                initials: Backend.me.initials || "?"
                colorIndex: Backend.me.color || 0
                source: Backend.me.avatar || ""
                showOnline: true
                online: Backend.network.connected
                dotBorder: root.color
                ring: root.section === "Profile"
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.profile() }
            }
        }
    }
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.divider; opacity: 0.7 }
}
