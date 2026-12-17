import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window
import "components"
import "pages"

ApplicationWindow {
    id: win
    width: StartSize.w
    height: StartSize.h
    minimumWidth: 420
    minimumHeight: 560
    visible: true
    color: Theme.bg
    title: "OFDMA Chat" + (Backend.totalUnread > 0 ? " (" + Backend.totalUnread + ")" : "")
    font.family: Style.family
    readonly property bool narrow: width < 820

    onActiveChanged: Backend.setWindowActive(active)

    function page(name) { return Qt.resolvedUrl("pages/" + name + ".qml") }
    function openInfo() {
        var h = Backend.header
        if (h.kind === "group") sheet.show(page("GroupInfo"), { cid: Backend.current })
        else if (h.kind === "direct") sheet.show(page("ContactInfo"), { iid: h.other })
        else sheet.show(page("Network"))
    }

    NavRail {
        id: rail
        visible: !win.narrow
        height: parent.height
        section: sheet.opened && sheet.current !== "" ? sheet.current : "chats"
        onChats: { sheet.close(); if (Backend.current === "") side.focusSearch() }
        onGames: sheet.show(win.page("GameHub"))
        onNetwork: sheet.show(win.page("Network"))
        onNewGroup: sheet.show(win.page("NewGroup"))
        onSettings: sheet.show(win.page("Settings"))
        onProfile: sheet.show(win.page("Profile"))
    }

    Item {
        id: layout
        anchors.fill: parent
        anchors.leftMargin: rail.visible ? rail.width : 0
        ChatList {
            id: side
            railShown: rail.visible
            width: win.narrow ? parent.width : Math.max(Style.px(290), Math.min(parent.width * 0.48, Prefs.sidebarWidth))
            height: parent.height
            onOpenSettings: sheet.show(win.page("Settings"))
            onOpenNewGroup: sheet.show(win.page("NewGroup"))
            onOpenNetwork: sheet.show(win.page("Network"))
            onOpenGames: sheet.show(win.page("GameHub"))
            onOpenProfile: sheet.show(win.page("Profile"))
            onOpenContact: (iid) => sheet.show(win.page("ContactInfo"), { iid: iid })
            onJumpRequested: (key) => jumpLater.go(key)
        }
        Timer { id: jumpLater; property string key: ""; interval: 120; function go(k) { key = k; restart() } onTriggered: chatView.jumpTo(key) }
        MouseArea {   // drag to resize the sidebar
            visible: !win.narrow
            x: side.width - 3
            width: 6
            height: parent.height
            cursorShape: Qt.SplitHCursor
            property real startX: 0
            onPressed: (m) => startX = m.x
            onPositionChanged: (m) => { if (pressed) Prefs.sidebarWidth = Math.round(Math.max(280, Math.min(win.width * 0.48, side.width + m.x - startX))) }
        }
        ChatView {
            id: chatView
            narrow: win.narrow
            x: win.narrow ? (Backend.current !== "" ? 0 : parent.width) : side.width
            width: win.narrow ? parent.width : parent.width - side.width
            height: parent.height
            Behavior on x { enabled: win.narrow; NumberAnimation { duration: Style.dur(280); easing.type: Easing.OutCubic } }
            onBack: Backend.closeChat()
            onOpenInfo: win.openInfo()
            onOpenContact: (iid) => sheet.show(win.page("ContactInfo"), { iid: iid })
            onOpenImage: (u, t, s, k) => viewer.show(u, t, s, k)
        }
    }

    Effects { id: effects; z: 60 }
    Sheet { id: sheet }
    ImageViewer { id: viewer }
    CallScreen { id: callScreen; leftInset: win.narrow ? 0 : side.width + rail.width }
    GameRoom { id: gameRoom; z: 50 }

    // ---------------------------------------------------------------- banners
    ListModel { id: bannerModel }
    Column {
        id: banners
        z: 70
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 14
        anchors.topMargin: Style.sp(64) + 10   // below the chat header and its buttons
        // keep clear of an open side panel when there is room beside it
        anchors.rightMargin: (sheet.opened && sheet.panelWidth < win.width - Style.px(360)) ? sheet.panelWidth + 14 : 14
        Behavior on anchors.rightMargin { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } }
        spacing: 8
        width: Math.min(Style.px(340), win.width - 28)
        move: Transition { NumberAnimation { properties: "y"; duration: Style.dur(220); easing.type: Easing.OutCubic } }
        Repeater {
            model: bannerModel
            Rectangle {
                id: card
                width: banners.width
                height: Style.px(66)
                radius: Style.radius
                color: Theme.surface2
                border.color: Theme.divider
                x: banners.width + 30
                Component.onCompleted: { slideIn.start(); life.start() }
                NumberAnimation { id: slideIn; target: card; property: "x"; from: banners.width + 30; to: 0; duration: Style.dur(320); easing.type: Easing.OutBack }
                Timer { id: life; interval: 4500; onTriggered: bannerModel.remove(index) }
                Rectangle { anchors.fill: parent; z: -1; radius: parent.radius; color: "black"; opacity: 0.25; anchors.topMargin: 5; anchors.bottomMargin: -5 }
                Avatar { id: bav; x: 12; anchors.verticalCenter: parent.verticalCenter; size: Style.px(42); initials: model.initials; colorIndex: model.color; source: model.avatar }
                Column {
                    anchors.left: bav.right; anchors.leftMargin: 12
                    anchors.right: parent.right; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Label2 { width: parent.width; text: model.title; font.weight: Font.DemiBold; size: 14 }
                    Label2 { width: parent.width; text: Prefs.notifyPreview ? model.body : "New message"; dim: true; size: 13 }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { Backend.openChat(model.cid); bannerModel.remove(index) } }
            }
        }
    }

    // ---------------------------------------------------------------- toast
    Rectangle {
        id: toast
        z: 90
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height - height - Style.px(96)
        height: Style.px(38)
        width: tt.implicitWidth + 32
        radius: height / 2
        color: Theme.dark ? "#f1f5f9" : "#111827"
        opacity: 0
        visible: opacity > 0
        Label2 { id: tt; anchors.centerIn: parent; color: Theme.dark ? "#111827" : "#f9fafb"; size: 13.5; font.weight: Font.Medium }
        function show(t) { tt.text = t; toastAnim.restart() }
        SequentialAnimation {
            id: toastAnim
            NumberAnimation { target: toast; property: "opacity"; to: 1; duration: Style.dur(150) }
            PauseAnimation { duration: 2200 }
            NumberAnimation { target: toast; property: "opacity"; to: 0; duration: Style.dur(300) }
        }
    }

    Connections {
        target: Backend
        function onEffect(kind) { effects.play(kind) }
        function onToast(text) { toast.show(text) }
        function onIncoming(cid, title, body, color, initials, avatar) {
            if (!Prefs.banners) return
            if (bannerModel.count >= 3) bannerModel.remove(0)
            bannerModel.append({ cid: cid, title: title, body: body, color: color, initials: initials, avatar: avatar })
        }
    }

    // first start: who am I?
    Loader {
        anchors.fill: parent
        z: 95
        active: !!Backend.me.needsSetup
        source: "pages/Onboarding.qml"
    }

    // ---------------------------------------------------------------- keys
    // Ctrl/Cmd+F searches inside the open chat; Ctrl/Cmd+Shift+F (or no chat open) searches all chats
    Shortcut { sequences: [StandardKey.Find]; onActivated: { if (Backend.current !== "") chatView.ui("search"); else side.focusSearch() } }
    Shortcut { sequence: "Ctrl+Shift+F"; onActivated: { if (win.narrow && Backend.current) Backend.closeChat(); side.focusSearch() } }
    Shortcut { sequence: "Ctrl+,"; onActivated: sheet.show(win.page("Settings")) }
    Shortcut { sequence: "Ctrl+N"; onActivated: sheet.show(win.page("NewGroup")) }
    Shortcut { sequence: "Ctrl+I"; enabled: Backend.current !== ""; onActivated: win.openInfo() }
    Shortcut { sequence: "Ctrl+G"; onActivated: sheet.show(win.page("GameHub")) }
    Shortcut { sequence: "Esc"; enabled: !gameRoom.shown && !sheet.opened && !viewer.shown && Backend.current !== "" && !(callScreen.live && !callScreen.minimised) && !Backend.recording; onActivated: Backend.closeChat() }

    Component.onCompleted: {
        if (Prefs.lastChat) Backend.openChat(Prefs.lastChat)
    }
    Connections { target: Backend; function onCurrentChanged() { Prefs.lastChat = Backend.current } }

    // scripted UI steps for screenshots and tests (see main.py --script)
    function automate(action, arg) {
        if (action === "open") Backend.openChat(String(arg))
        else if (action === "openIndex") Backend.openChat(Backend.chatModel.get(Number(arg), "cid"))
        else if (action === "openGroup") {
            for (var i = 0; i < Backend.chatModel.count; i++)
                if (Backend.chatModel.get(i, "kind") === "group") { Backend.openChat(Backend.chatModel.get(i, "cid")); break }
        }
        else if (action === "openDirectIndex") {
            var k = 0
            for (var j = 0; j < Backend.chatModel.count; j++)
                if (Backend.chatModel.get(j, "kind") === "direct") { if (k++ === Number(arg)) { Backend.openChat(Backend.chatModel.get(j, "cid")); break } }
        }
        else if (action === "close") Backend.closeChat()
        else if (action === "sheet") sheet.show(win.page(String(arg)))
        else if (action === "info") win.openInfo()
        else if (action === "push") sheet.push(win.page(String(arg)))
        else if (action === "closeSheet") sheet.close()
        else if (action === "effect") effects.play(String(arg))
        else if (action === "theme") Themes.apply(String(arg))
        else if (action === "send") Backend.sendText(String(arg), "", [])
        else if (action === "resize") { var p = String(arg).split("x"); win.width = Number(p[0]); win.height = Number(p[1]) }
        else if (action === "toast") toast.show(String(arg))
        else if (action === "ui") chatView.ui(String(arg))
        else if (action === "scroll") sheet.stack.currentItem.flick.contentY = Number(arg)
        else if (action === "pushSet") { var ps = String(arg).split("|"); sheet.push(win.page(ps[0]), JSON.parse(ps[1])) }
        else if (action === "pageSet") { var kv = String(arg).split("="); sheet.stack.currentItem[kv[0]] = JSON.parse(kv[1]) }
        else if (action === "game") Games.newMatch(String(arg), Backend.current)
        else if (action === "gameAi") { var n = Number(arg); for (var s = 1; s <= n; s++) Games.setAi(s, true) }
        else if (action === "gameStart") Games.start()
        else if (action === "gameKey") { var kd = String(arg).split("="); Games.key(kd[0], kd[1] === "1") }
        else if (action === "gameClose") Games.close()
        else if (action === "viewer") viewer.show(String(arg), "Mira Chen", "Today at 16:54", "")
    }
}
