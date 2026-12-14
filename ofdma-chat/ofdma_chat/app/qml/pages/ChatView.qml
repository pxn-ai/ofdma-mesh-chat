import QtQuick
import QtQuick.Controls.Basic
import "../components"

// Right side: the open chat.
Item {
    id: root
    property bool narrow: false
    readonly property var h: Backend.header
    readonly property bool open: Backend.current !== ""
    signal back()
    signal openInfo()
    signal openContact(string iid)
    signal openImage(string url, string title, string sub, string key)

    function jumpTo(key) { list.jumpTo(key) }
    function ui(what) {
        if (what === "menuLast" || what === "reactLast") {
            var it = list.itemAtIndex(0)
            if (!it) return
            if (what === "menuLast") list.openMenu(it, it.width * 0.6, 20)
            else list.pickReaction(it, it.width * 0.6, 10)
        } else if (what.indexOf("type:") === 0) composer.setText(what.substring(5))
        else if (what === "search") { searchBar.shown = true; sfield.forceActiveFocus() }
        else composer.openPanel(what)
    }
    function focusComposer() { composer.focusInput() }

    Wallpaper { anchors.fill: parent }

    // ---------------------------------------------------------------- nothing open
    Item {
        anchors.fill: parent
        visible: !root.open
        Column {
            anchors.centerIn: parent
            spacing: Style.sp(14)
            MeshGraph {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Style.px(380)
                height: Style.px(300)
            }
            Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "OFDMA Chat"; size: 26; font.weight: Font.Bold }
            Label2 {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Style.px(420)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: "Pick a chat on the left, or tap someone nearby to start one. Everything travels over your own 2.45 GHz mesh."
                dim: true
            }
        }
    }

    // ---------------------------------------------------------------- header
    Rectangle {
        id: header
        visible: root.open
        width: parent.width
        height: Style.sp(64)
        z: 5
        color: Theme.glass ? Style.alpha(Theme.surface, 0.86) : Theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.divider }
        IconButton {
            id: backBtn
            visible: root.narrow
            x: 6
            anchors.verticalCenter: parent.verticalCenter
            icon: "back"
            onClicked: root.back()
        }
        Avatar {
            id: hav
            x: root.narrow ? backBtn.x + backBtn.width + 2 : Style.sp(16)
            anchors.verticalCenter: parent.verticalCenter
            size: Style.px(42)
            initials: root.h.initials || "?"
            colorIndex: root.h.color || 0
            source: root.h.avatar || ""
            online: !!root.h.online
            showOnline: root.h.kind === "direct"
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.openInfo() }
        }
        Column {
            anchors.left: hav.right
            anchors.leftMargin: Style.sp(12)
            anchors.right: hbtns.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Label2 { width: parent.width; text: root.h.title || ""; size: 16; font.weight: Font.DemiBold }
            Row {
                spacing: 6
                width: parent.width
                TypingDots { visible: !!root.h.typing; dot: Style.px(5); anchors.verticalCenter: parent.verticalCenter }
                Label2 {
                    text: root.h.subtitle || ""
                    size: 12.5
                    color: root.h.typing || root.h.subtitle === "online" ? Theme.accent : Theme.textDim
                    anchors.verticalCenter: parent.verticalCenter
                }
                Rectangle {
                    visible: !!(Prefs.linkBadges && root.h.link && root.h.link.mcs !== undefined && root.h.link.mcs !== null && root.h.link.mcs >= 0 && !root.h.typing)
                    height: Style.px(20)
                    width: linkRow.implicitWidth + 12
                    radius: height / 2
                    color: Style.alpha(Theme.text, 0.07)
                    anchors.verticalCenter: parent.verticalCenter
                    Row {
                        id: linkRow
                        anchors.centerIn: parent
                        spacing: 5
                        SignalBars { size: Style.px(11); quality: Style.sinrQuality(root.h.link ? root.h.link.sinr : -100); anchors.verticalCenter: parent.verticalCenter }
                        Label2 { text: root.h.link ? (root.h.link.text + " · " + Math.round(root.h.link.sinr) + " dB") : ""; size: 11; dim: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }
        MouseArea {   // clicking the title opens the info page
            anchors.left: hav.right
            anchors.right: hbtns.left
            height: parent.height
            cursorShape: Qt.PointingHandCursor
            onClicked: root.openInfo()
        }
        Row {
            id: hbtns
            anchors.right: parent.right
            anchors.rightMargin: Style.sp(8)
            anchors.verticalCenter: parent.verticalCenter
            IconButton { icon: "phone"; visible: root.h.kind === "direct"; tip: "Voice call"; enabled2: !!root.h.online; onClicked: Backend.startCall(Backend.current) }
            IconButton { icon: "search"; tip: "Search in chat"; checked: searchBar.shown; onClicked: { searchBar.shown = !searchBar.shown; if (searchBar.shown) sfield.forceActiveFocus() } }
            IconButton { icon: root.h.muted ? "bell-off" : "bell"; tip: root.h.muted ? "Unmute" : "Mute"; onClicked: Backend.chatSetting(Backend.current, "muted", !root.h.muted) }
            IconButton { icon: "info"; tip: "Details"; onClicked: root.openInfo() }
        }
    }

    // ---------------------------------------------------------------- pinned message
    Rectangle {
        id: pinnedBar
        visible: root.open
        anchors.top: header.bottom
        width: parent.width
        height: Backend.pinned.key ? Style.px(50) : 0
        clip: true
        z: 4
        color: Theme.glass ? Style.alpha(Theme.surface, 0.82) : Theme.surface
        Behavior on height { NumberAnimation { duration: Style.dur(200); easing.type: Easing.OutCubic } }
        property int which: 0
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.divider }
        Rectangle { x: Style.sp(16); width: 3; height: parent.height - 16; y: 8; radius: 2; color: Theme.accent }
        Icon { id: pic; x: Style.sp(28); anchors.verticalCenter: parent.verticalCenter; name: "pin"; size: Style.px(18); color: Theme.accent; rotation: 30 }
        Column {
            anchors.left: pic.right; anchors.leftMargin: 10
            anchors.right: parent.right; anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            Label2 { text: Backend.pinned.count > 1 ? "Pinned message " + (pinnedBar.which % Backend.pinned.count + 1) + " of " + Backend.pinned.count : "Pinned message"; size: 12; color: Theme.accent; font.weight: Font.DemiBold }
            Label2 { width: parent.width; text: Backend.pinned.text || ""; size: 13 }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                var keys = Backend.pinned.keys || []
                if (keys.length === 0) return
                list.jumpTo(keys[pinnedBar.which % keys.length])
                pinnedBar.which++
            }
        }
    }

    // ---------------------------------------------------------------- search in chat
    Rectangle {
        id: searchBar
        property bool shown: false
        property var hits: []
        property int at: 0
        visible: root.open
        anchors.top: pinnedBar.bottom
        width: parent.width
        height: shown ? Style.px(54) : 0
        clip: true
        z: 4
        color: Theme.surface
        Behavior on height { NumberAnimation { duration: Style.dur(180) } }
        onShownChanged: if (!shown) { sfield.text = ""; hits = [] }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.divider }
        Field {
            id: sfield
            x: Style.sp(12)
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - sctl.width - 16
            icon: "search"
            placeholderText: "Search this chat"
            onTextChanged: { searchBar.hits = Backend.searchChat(text); searchBar.at = 0; if (searchBar.hits.length > 0) list.jumpTo(searchBar.hits[0]) }
            onAccepted: sdown.clicked()
            Keys.onEscapePressed: searchBar.shown = false
        }
        Row {
            id: sctl
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            Label2 { text: searchBar.hits.length ? (searchBar.at + 1) + " of " + searchBar.hits.length : (sfield.text.length > 1 ? "No results" : ""); dim: true; size: 12.5; anchors.verticalCenter: parent.verticalCenter; rightPadding: 6 }
            IconButton { icon: "chevron-up"; size: 34; tip: "Older"; onClicked: if (searchBar.hits.length) { searchBar.at = Math.min(searchBar.hits.length - 1, searchBar.at + 1); list.jumpTo(searchBar.hits[searchBar.at]) } }
            IconButton { id: sdown; icon: "chevron-down"; size: 34; tip: "Newer"; onClicked: if (searchBar.hits.length) { searchBar.at = Math.max(0, searchBar.at - 1); list.jumpTo(searchBar.hits[searchBar.at]) } }
            IconButton { icon: "close"; size: 34; onClicked: searchBar.shown = false }
        }
    }

    // ---------------------------------------------------------------- messages
    ListView {
        id: list
        visible: root.open
        anchors.top: searchBar.bottom
        anchors.bottom: composer.top
        width: parent.width
        clip: true
        verticalLayoutDirection: ListView.BottomToTop
        model: Backend.messageModel
        cacheBuffer: 1500
        spacing: 0
        boundsBehavior: Flickable.StopAtBounds
        readonly property bool isGroup: root.h.kind === "group" || root.h.kind === "all"
        property int newBelow: 0
        // stay on the newest message unless the user scrolled up
        property bool stick: true
        property bool autoPos: false
        onContentYChanged: if (!autoPos && !scrollAnim.running) stick = atYEnd
        onContentHeightChanged: if (stick && !scrollAnim.running) { autoPos = true; positionViewAtBeginning(); autoPos = false }
        onHeightChanged: if (stick) { autoPos = true; positionViewAtBeginning(); autoPos = false }
        ScrollBar.vertical: ScrollBar { width: 8; policy: ScrollBar.AsNeeded }
        delegate: MessageDelegate {}

        function replyTo(key) {
            var i = Backend.indexOf(key)
            if (i < 0) return
            var m = Backend.messageModel
            composer.startReply(key, m.get(i, "senderName"), Backend.messageText(key) || m.get(i, "kind"))
        }
        function jumpTo(key) {
            var i = Backend.indexOf(key)
            if (i < 0) { Backend.toast("That message is not here any more"); return }
            stick = false
            autoPos = true
            positionViewAtIndex(i, ListView.Center)
            autoPos = false
            stick = atYEnd
            Backend.highlight(key)
        }
        function openMenu(row, x, y) {
            msgMenu.row = row
            msgMenu.popup(row, x, y)
        }
        function pickReaction(row, x, y) {
            reactions.row = row
            var p = row.mapToItem(root, x, y)
            reactions.x = Math.max(8, Math.min(root.width - reactions.width - 8, p.x - reactions.width / 2))
            reactions.y = Math.max(header.height + 4, p.y - reactions.height - 8)
            reactions.open()
        }
        function openImage(url, title, sub, key) { root.openImage(url, title, sub, key) }
        function openContactOf(key) { root.openContact(key.split(":")[0]) }
        function toBottom() {
            newBelow = 0
            autoPos = true
            var from = contentY
            positionViewAtBeginning()
            var to = contentY
            contentY = from
            autoPos = false
            stick = true
            scrollAnim.to = to
            scrollAnim.restart()
        }
        NumberAnimation {
            id: scrollAnim; target: list; property: "contentY"; duration: Style.dur(350); easing.type: Easing.OutCubic
            onStopped: { list.stick = true; list.autoPos = true; list.positionViewAtBeginning(); list.autoPos = false }
        }

        onAtYBeginningChanged: if (atYBeginning && count > 0) olderTimer.restart()
        Timer { id: olderTimer; interval: 50; onTriggered: if (list.atYBeginning) Backend.loadOlder() }
        onAtYEndChanged: if (atYEnd) newBelow = 0
        Connections {
            target: Backend.messageModel
            function onRowsInserted(parent, first, last) {
                if (first === 0 && !list.atYEnd) list.newBelow += last - first + 1
            }
            function onModelReset() { list.newBelow = 0; list.stick = true; list.autoPos = true; list.positionViewAtBeginning(); list.autoPos = false }
        }
        Connections { target: composer; function onSent() { if (!list.stick) list.toBottom() } }

        // the typing bubble sits at the bottom (header of a bottom-to-top list)
        header: Item {
            width: list.width
            height: Backend.header.typing && Backend.header.kind !== undefined ? Style.px(44) : Style.sp(8)
            Behavior on height { NumberAnimation { duration: Style.dur(180) } }
            Rectangle {
                visible: !!Backend.header.typing
                x: Style.sp(14) + (list.isGroup ? Style.px(42) : 0)
                y: 6
                height: Style.px(34)
                width: Style.px(62)
                radius: height / 2
                color: Theme.bubbleIn
                TypingDots { anchors.centerIn: parent; dot: Style.px(6); color: Theme.textDim }
                scale: visible ? 1 : 0.5
                Behavior on scale { NumberAnimation { duration: Style.dur(200); easing.type: Easing.OutBack } }
            }
        }
        footer: Item {
            width: list.width
            height: Style.px(36)
            Label2 {
                anchors.centerIn: parent
                visible: list.count > 0
                text: "🔒 Messages stay on the radios of this mesh"
                size: 11.5
                dim: true
            }
        }
    }

    // jump to newest
    Rectangle {
        id: fab
        visible: root.open
        anchors.right: parent.right
        anchors.rightMargin: Style.sp(18)
        anchors.bottom: composer.top
        anchors.bottomMargin: Style.sp(12)
        width: Style.px(44); height: width; radius: width / 2
        color: Theme.surface2
        border.color: Theme.divider
        opacity: list.stick ? 0 : 1
        scale: list.stick ? 0.5 : 1
        Behavior on opacity { NumberAnimation { duration: Style.dur(180) } }
        Behavior on scale { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutBack } }
        Icon { anchors.centerIn: parent; name: "chevron-down"; size: Style.px(22); color: Theme.text }
        Badge { anchors.right: parent.right; anchors.top: parent.top; anchors.margins: -4; count: list.newBelow }
        MouseArea { anchors.fill: parent; enabled: fab.opacity > 0.5; cursorShape: Qt.PointingHandCursor; onClicked: list.toBottom() }
    }

    // ---------------------------------------------------------------- composer
    Rectangle {
        id: composerBg
        visible: root.open
        anchors.fill: composer
        color: Theme.glass ? Style.alpha(Theme.surface, 0.88) : Theme.surface
        Rectangle { width: parent.width; height: 1; color: Theme.divider }
    }
    Composer {
        id: composer
        visible: root.open
        anchors.bottom: parent.bottom
        width: parent.width
    }

    // ---------------------------------------------------------------- drop files
    DropArea {
        anchors.fill: parent
        enabled: root.open && root.h.canSend !== false
        onDropped: (drop) => { for (var i = 0; i < drop.urls.length; i++) Backend.sendFileUrl(String(drop.urls[i]), ""); drop.accept() }
        Rectangle {
            anchors.fill: parent
            anchors.margins: 12
            visible: parent.containsDrag
            radius: Style.radius + 6
            color: Style.alpha(Theme.accent, 0.14)
            border.width: 2
            border.color: Theme.accent
            Column {
                anchors.centerIn: parent
                spacing: 10
                Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "upload"; size: 56; color: Theme.accent }
                Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "Drop to send"; size: 20; font.weight: Font.DemiBold; color: Theme.accent }
            }
        }
    }

    // ---------------------------------------------------------------- message menu
    AppMenu {
        id: msgMenu
        property var row: null
        readonly property bool ok: row !== null && !row.deleted
        Item {
            width: parent ? parent.width : 220
            height: Style.px(46)
            visible: msgMenu.ok
            Row {
                anchors.centerIn: parent
                spacing: 2
                Repeater {
                    model: ["👍", "❤️", "😂", "😮", "😢", "🔥"]
                    Item {
                        width: Style.px(34); height: Style.px(38)
                        Text { anchors.centerIn: parent; text: modelData; font.pixelSize: Style.px(22); scale: qma.containsMouse ? 1.3 : 1; Behavior on scale { NumberAnimation { duration: 120 } } }
                        MouseArea { id: qma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { Backend.toggleReaction(msgMenu.row.key, modelData); msgMenu.close() } }
                    }
                }
            }
        }
        MenuSeparator { visible: msgMenu.ok; contentItem: Rectangle { implicitHeight: 1; color: Theme.divider } }
        AppMenuItem { text: "Reply"; iconName: "reply"; enabled: msgMenu.ok; onTriggered: list.replyTo(msgMenu.row.key) }
        AppMenuItem { text: "Copy text"; iconName: "copy"; enabled: msgMenu.ok && msgMenu.row.text !== ""; onTriggered: Backend.copyText(msgMenu.row.text) }
        AppMenuItem { text: "Edit"; iconName: "edit"; enabled: msgMenu.ok && msgMenu.row.mine && msgMenu.row.kind === "text"; onTriggered: composer.startEdit(msgMenu.row.key) }
        AppMenuItem { text: msgMenu.row && msgMenu.row.pinned ? "Unpin" : "Pin"; iconName: "pin"; enabled: msgMenu.ok; onTriggered: Backend.pinMessage(msgMenu.row.key, !msgMenu.row.pinned) }
        AppMenuItem { text: "Forward"; iconName: "forward"; enabled: msgMenu.ok && msgMenu.row.kind !== "poll"; onTriggered: { forward.key = msgMenu.row.key; forward.open() } }
        AppMenuItem { text: "Save to Downloads"; iconName: "download"; enabled: !!(msgMenu.ok && msgMenu.row.att && msgMenu.row.att.complete); onTriggered: { if (Backend.exportFile(msgMenu.row.key)) Backend.toast("Saved to Downloads/OFDMA Chat") } }
        AppMenuItem { text: "Message info"; iconName: "info"; enabled: msgMenu.ok && msgMenu.row.mine; onTriggered: { info.receipts = Backend.receipts(msgMenu.row.key); info.open() } }
        AppMenuItem { text: "Delete for everyone"; iconName: "trash"; danger: true; enabled: msgMenu.ok && msgMenu.row.mine; onTriggered: { confirmDelete.key = msgMenu.row.key; confirmDelete.open() } }
    }
    ReactionPicker {
        id: reactions
        property var row: null
        onPicked: (e) => Backend.toggleReaction(row.key, e)
        onMore: { bigPicker.x = reactions.x; bigPicker.y = Math.max(header.height, reactions.y - 200); bigPicker.open() }
    }
    EmojiPicker {
        id: bigPicker
        onPicked: (e) => { Backend.toggleReaction(reactions.row.key, e); close() }
    }

    Modal {
        id: confirmDelete
        property string key: ""
        title: "Delete this message?"
        parent: Overlay.overlay
        Label2 { width: parent.width; wrapMode: Text.WordWrap; text: "It disappears for everyone in this chat, on every station."; dim: true }
        footer: [
            AppButton { kind: "secondary"; text: "Cancel"; onClicked: confirmDelete.close() },
            AppButton { kind: "danger"; text: "Delete"; icon: "trash"; onClicked: { Backend.deleteMessage(confirmDelete.key); confirmDelete.close() } }
        ]
    }
    Modal {
        id: info
        property var receipts: []
        title: "Message info"
        parent: Overlay.overlay
        Repeater {
            model: info.receipts
            Row {
                spacing: 12
                height: Style.px(44)
                Avatar { size: Style.px(34); initials: modelData.initials; colorIndex: modelData.color; source: modelData.avatar; anchors.verticalCenter: parent.verticalCenter }
                Label2 { text: modelData.name; width: Style.px(200); anchors.verticalCenter: parent.verticalCenter }
                Ticks { status: modelData.state === "read" ? "read" : modelData.state === "delivered" ? "delivered" : "sent"; size: Style.px(18); anchors.verticalCenter: parent.verticalCenter }
                Label2 { text: modelData.state === "-" ? "not yet" : modelData.state; dim: true; size: 12.5; anchors.verticalCenter: parent.verticalCenter }
            }
        }
        footer: [ AppButton { text: "Close"; onClicked: info.close() } ]
    }
    Modal {
        id: forward
        property string key: ""
        title: "Forward to…"
        parent: Overlay.overlay
        ListView {
            width: parent.width
            height: Math.min(Style.px(360), count * Style.px(56))
            clip: true
            model: Backend.chatModel
            delegate: Item {
                id: fd
                required property string cid
                required property string title
                required property string initials
                required property int color
                required property string avatar
                width: ListView.view.width
                height: Style.px(56)
                Rectangle { anchors.fill: parent; radius: 10; color: fma.containsMouse ? Style.alpha(Theme.text, 0.06) : "transparent" }
                Row {
                    x: 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 12
                    Avatar { size: Style.px(38); initials: fd.initials; colorIndex: fd.color; source: fd.avatar }
                    Label2 { text: fd.title; anchors.verticalCenter: parent.verticalCenter; size: 14.5 }
                }
                MouseArea { id: fma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { Backend.forward(forward.key, fd.cid); forward.close() } }
            }
        }
        footer: [ AppButton { kind: "secondary"; text: "Cancel"; onClicked: forward.close() } ]
    }
}
