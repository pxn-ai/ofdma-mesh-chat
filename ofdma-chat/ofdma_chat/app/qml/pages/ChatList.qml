import QtQuick
import QtQuick.Controls.Basic
import "../components"

// Left side: me, network state, search, filters, people nearby, chats.
Rectangle {
    id: root
    color: Theme.surface
    signal openSettings()
    signal openNewGroup()
    signal openNetwork()
    signal openGames()
    signal openProfile()
    signal openContact(string iid)
    property string filter: "all"
    property bool railShown: false   // the nav rail has Games, Network and Settings
    function focusSearch() { search.forceActiveFocus(); search.selectAll() }

    // ---------------------------------------------------------------- top bar
    Item {
        id: top
        width: parent.width
        height: Style.sp(64)
        Avatar {
            id: meAv
            x: Style.sp(16)
            anchors.verticalCenter: parent.verticalCenter
            visible: !root.railShown   // the rail shows me at the bottom
            size: root.railShown ? 0 : Style.px(40)
            initials: Backend.me.initials || "?"
            colorIndex: Backend.me.color || 0
            source: Backend.me.avatar || ""
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.openProfile() }
        }
        Column {
            anchors.left: meAv.right
            anchors.leftMargin: root.railShown ? Style.sp(4) : Style.sp(12)
            anchors.right: topBtns.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Label2 { text: "Chats"; size: 22; font.weight: Font.Bold; font.letterSpacing: -0.3 }
            Row {
                spacing: 6
                Rectangle {
                    id: netDot
                    width: 8; height: 8; radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    color: !Backend.network.connected ? Theme.danger : (Backend.network.peers && Backend.network.peers.length > 0 ? Theme.online : "#f59e0b")
                    SequentialAnimation on opacity {
                        running: !Backend.network.connected && Style.anim > 0
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.3; duration: 600 }
                        NumberAnimation { to: 1; duration: 600 }
                    }
                }
                Label2 {
                    size: 12
                    dim: true
                    width: Math.min(implicitWidth, top.width - meAv.width - topBtns.width - Style.sp(40) - 14)
                    text: {
                        var n = Backend.network
                        if (!n.connected) return n.demo ? "Starting demo…" : "Looking for the radio…"
                        var up = 0
                        for (var i = 0; i < (n.peers || []).length; i++) if (n.peers[i].up) up++
                        return (n.demo ? "Demo · " : "") + "Station " + n.station + " · " + (up === 0 ? "nobody in range" : up + " in range") + (n.halfDuplex ? " · half duplex" : "")
                    }
                }
            }
        }
        Row {
            id: topBtns
            anchors.right: parent.right
            anchors.rightMargin: Style.sp(8)
            anchors.verticalCenter: parent.verticalCenter
            IconButton { visible: !root.railShown; icon: "game"; tip: "Game Hub"; onClicked: root.openGames() }
            IconButton { visible: !root.railShown; icon: "mesh"; tip: "Network"; onClicked: root.openNetwork() }
            IconButton { visible: !root.railShown; icon: "chat-plus"; tip: "New group"; onClicked: root.openNewGroup() }
            IconButton { visible: !root.railShown; icon: "settings"; tip: "Settings"; onClicked: root.openSettings() }
        }
    }

    // ---------------------------------------------------------------- search + filters
    Field {
        id: search
        anchors.top: top.bottom
        x: Style.sp(14)
        width: parent.width - 2 * Style.sp(14)
        icon: "search"
        clearable: true
        placeholderText: "Search chats and messages"
        onTextChanged: { Backend.setFilter(text); root.found = text.trim().length >= 2 ? Backend.search(text) : [] }
        Keys.onEscapePressed: clear()
    }
    Row {
        id: chips
        anchors.top: search.bottom
        anchors.topMargin: Style.sp(10)
        x: Style.sp(14)
        spacing: 6
        Repeater {
            model: [{ k: "all", t: "All" }, { k: "unread", t: "Unread" }, { k: "groups", t: "Groups" }, { k: "direct", t: "Direct" }]
            Chip {
                text: modelData.t
                checked: root.filter === modelData.k
                count: modelData.k === "unread" ? Backend.totalUnread : 0
                onClicked: { root.filter = modelData.k; Backend.setListFilter(modelData.k) }
            }
        }
    }

    // ---------------------------------------------------------------- nearby strip
    Item {
        id: nearby
        anchors.top: chips.bottom
        anchors.topMargin: Style.sp(10)
        width: parent.width
        height: Backend.nearbyModel.count > 0 && search.text === "" ? Style.px(96) : 0
        clip: true
        Behavior on height { NumberAnimation { duration: Style.dur(250); easing.type: Easing.OutCubic } }
        Label2 { x: Style.sp(18); text: "Nearby · " + Backend.nearbyModel.count; size: 11.5; color: Theme.textDim; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase; font.letterSpacing: 0.6 }
        ListView {
            id: nearList
            y: Style.px(20)
            x: Style.sp(10)
            width: parent.width - Style.sp(10)
            height: Style.px(76)
            orientation: ListView.Horizontal
            spacing: 2
            clip: true
            model: Backend.nearbyModel
            add: Transition { NumberAnimation { properties: "scale,opacity"; from: 0; to: 1; duration: Style.dur(300); easing.type: Easing.OutBack } }
            remove: Transition { NumberAnimation { properties: "scale,opacity"; to: 0; duration: Style.dur(200) } }
            displaced: Transition {
                NumberAnimation { properties: "x"; duration: Style.dur(250); easing.type: Easing.OutCubic }
                NumberAnimation { properties: "scale,opacity"; to: 1; duration: Style.dur(150) }  // finish an interrupted add
            }
            delegate: Item {
                required property string iid
                required property string name
                required property string initials
                required property int color
                required property string avatar
                required property int quality
                width: Style.px(66)
                height: Style.px(76)
                Avatar {
                    id: nav
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 4
                    size: Style.px(46)
                    initials: parent.initials
                    colorIndex: parent.color
                    source: parent.avatar
                    online: true
                    showOnline: true
                    ring: true
                }
                SignalBars {
                    visible: Prefs.linkBadges
                    anchors.left: nav.right
                    anchors.leftMargin: -8
                    anchors.top: nav.top
                    size: Style.px(12)
                    quality: parent.quality
                }
                Label2 {
                    anchors.top: nav.bottom
                    anchors.topMargin: 5
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(implicitWidth, parent.width - 4)
                    text: parent.name.split(" ")[0]
                    size: 11.5
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: (m) => { if (m.button === Qt.RightButton) root.openContact(parent.iid); else Backend.openDirect(parent.iid) }
                }
            }
        }
    }

    // ---------------------------------------------------------------- chats
    ListView {
        id: list
        anchors.top: nearby.bottom
        anchors.topMargin: Style.sp(4)
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        model: Backend.chatModel
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { width: 8; policy: ScrollBar.AsNeeded }
        delegate: ChatRow { onMenu: (r, mx, my) => { chatMenu.target = r; chatMenu.popup() } }
        add: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(250) }
                NumberAnimation { property: "x"; from: -40; to: 0; duration: Style.dur(300); easing.type: Easing.OutCubic }
            }
        }
        remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Style.dur(180) } }
        move: Transition {
            NumberAnimation { property: "y"; duration: Style.dur(320); easing.type: Easing.OutCubic }
            NumberAnimation { properties: "opacity,x"; to: 1; duration: 0 }
        }
        displaced: Transition {
            NumberAnimation { property: "y"; duration: Style.dur(320); easing.type: Easing.OutCubic }
            NumberAnimation { property: "opacity"; to: 1; duration: Style.dur(150) }
            NumberAnimation { property: "x"; to: 0; duration: Style.dur(150) }
        }
        footer: Column {
            width: list.width
            visible: root.found.length > 0
            Label2 { x: Style.sp(18); topPadding: 14; bottomPadding: 6; text: "Messages"; size: 11.5; color: Theme.textDim; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase }
            Repeater {
                model: root.found
                Rectangle {
                    width: list.width
                    height: Style.sp(62)
                    color: rma.containsMouse ? Style.alpha(Theme.text, 0.05) : "transparent"
                    Column {
                        x: Style.sp(18)
                        width: parent.width - 2 * Style.sp(18)
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Item {
                            width: parent.width; height: rt.implicitHeight
                            Label2 { id: rt; text: modelData.title; size: 14; font.weight: Font.DemiBold; width: parent.width - rtime.width - 8 }
                            Label2 { id: rtime; anchors.right: parent.right; text: modelData.time; size: 12; dim: true }
                        }
                        Label2 { width: parent.width; text: modelData.who + ": " + modelData.text; size: 13; dim: true }
                    }
                    MouseArea {
                        id: rma
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { Backend.openChat(modelData.chat); root.jumpRequested(modelData.key) }
                    }
                }
            }
        }
        // empty state
        Column {
            anchors.centerIn: parent
            visible: list.count === 0
            spacing: 8
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: search.text !== "" ? "search" : "chat"; size: 44; color: Theme.textDim; opacity: 0.6 }
            Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: search.text !== "" ? "Nothing found" : (root.filter === "unread" ? "All caught up ✨" : "No chats yet"); dim: true }
        }
    }
    signal jumpRequested(string key)
    property var found: []

    AppMenu {
        id: chatMenu
        property var target: null
        AppMenuItem { text: chatMenu.target && chatMenu.target.pinned ? "Unpin" : "Pin to top"; iconName: "pin"; onTriggered: Backend.chatSetting(chatMenu.target.cid, "pinned", !chatMenu.target.pinned) }
        AppMenuItem { text: chatMenu.target && chatMenu.target.muted ? "Unmute" : "Mute"; iconName: chatMenu.target && chatMenu.target.muted ? "bell" : "bell-off"; onTriggered: Backend.chatSetting(chatMenu.target.cid, "muted", !chatMenu.target.muted) }
        AppMenuItem { text: "Mark as read"; iconName: "check2"; visible: chatMenu.target && chatMenu.target.unread > 0; height: visible ? implicitHeight : 0; onTriggered: Backend.markRead(chatMenu.target.cid) }
        AppMenuItem { text: "Hide chat"; iconName: "eye"; visible: chatMenu.target && chatMenu.target.kind === "direct"; height: visible ? implicitHeight : 0; onTriggered: Backend.chatSetting(chatMenu.target.cid, "hidden", true) }
    }

    // right edge line
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.divider }
}
