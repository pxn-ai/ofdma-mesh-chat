import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs

// Message input: reply / edit strip, @mentions, emoji, attachments, send.
Item {
    id: root
    property string replyKey: ""
    property string replyName: ""
    property string replyText: ""
    property string editKey: ""
    property var mentions: []
    property bool restoring: false
    readonly property bool canSend: Backend.header.canSend !== false
    readonly property bool hasText: input.text.trim().length > 0
    readonly property bool recording: Backend.recording
    property bool holdRec: false     // recording while the mic button is held down
    property real dragX: 0           // how far the held mic button was dragged left
    readonly property bool cancelling: holdRec && dragX < -Style.px(110)
    signal sent()
    height: col.height

    function focusInput() { input.forceActiveFocus() }
    function openPanel(name) {
        if (name === "emoji") emoji.open()
        else if (name === "attach") attach.open()
        else if (name === "stickers") stickers.open()
        else if (name === "poll") pollDialog.open()
    }
    function setText(t) { input.text = t; input.cursorPosition = t.length; input.forceActiveFocus() }
    function startReply(key, name, text) {
        editKey = ""
        replyKey = key; replyName = name; replyText = text
        input.forceActiveFocus()
    }
    function startEdit(key) {
        replyKey = ""
        editKey = key
        restoring = true
        input.text = Backend.messageText(key)
        restoring = false
        input.cursorPosition = input.length
        input.forceActiveFocus()
    }
    function cancel() {
        if (editKey !== "") { restoring = true; input.text = ""; restoring = false }
        replyKey = ""; editKey = ""
    }
    function insertText(t) {
        var p = input.cursorPosition
        input.insert(p, t)
        input.cursorPosition = p + t.length
        input.forceActiveFocus()
    }
    function send() {
        var t = input.text
        if (editKey !== "") {
            Backend.editMessage(editKey, t)
            editKey = ""
            restoring = true; input.text = ""; restoring = false
            return
        }
        if (t.trim() === "") return
        Backend.sendText(t, replyKey, mentions)
        restoring = true; input.text = ""; restoring = false
        replyKey = ""; mentions = []
        root.sent()
    }
    function loadDraft() {
        restoring = true
        input.text = Backend.current ? Backend.draft(Backend.current) : ""
        restoring = false
        replyKey = ""; editKey = ""; mentions = []
    }
    Connections { target: Backend; function onCurrentChanged() { root.loadDraft() } }
    Shortcut { sequence: "Escape"; enabled: root.recording; onActivated: { root.holdRec = false; Backend.stopRecording(false) } }

    Column {
        id: col
        width: parent.width

        // reply / edit strip
        Item {
            id: strip
            width: parent.width
            height: root.replyKey !== "" || root.editKey !== "" ? Style.px(54) : 0
            clip: true
            Behavior on height { NumberAnimation { duration: Style.dur(180); easing.type: Easing.OutCubic } }
            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: Style.sp(12); anchors.rightMargin: Style.sp(12)
                anchors.topMargin: 6
                radius: 12
                color: Style.alpha(Theme.accent, 0.1)
                Rectangle { width: 3; height: parent.height - 12; y: 6; x: 8; radius: 2; color: Theme.accent }
                Icon { id: sic; x: 20; anchors.verticalCenter: parent.verticalCenter; name: root.editKey !== "" ? "edit" : "reply"; color: Theme.accent; size: Style.px(20) }
                Column {
                    anchors.left: sic.right; anchors.leftMargin: 10
                    anchors.right: sclose.left; anchors.rightMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 { width: parent.width; text: root.editKey !== "" ? "Editing message" : "Replying to " + root.replyName; color: Theme.accent; size: 13; font.weight: Font.DemiBold }
                    Label2 { width: parent.width; text: root.editKey !== "" ? Backend.messageText(root.editKey) : root.replyText; dim: true; size: 12.5 }
                }
                IconButton { id: sclose; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; icon: "close"; size: 32; onClicked: root.cancel() }
            }
        }

        // not a member any more
        Rectangle {
            visible: !root.canSend
            width: parent.width
            height: visible ? Style.px(56) : 0
            color: "transparent"
            Label2 {
                anchors.centerIn: parent
                text: "You can't send messages here because you're no longer a member."
                dim: true
                size: 13
            }
        }

        // input row
        Item {
            visible: root.canSend
            width: parent.width
            height: Math.max(Style.px(62), field.height + Style.px(16))
            Row {
                id: leftBtns
                anchors.left: parent.left
                anchors.leftMargin: Style.sp(8)
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.px(11)
                spacing: 0
                opacity: root.recording ? 0 : 1
                enabled: !root.recording
                Behavior on opacity { NumberAnimation { duration: Style.dur(150) } }
                IconButton { id: emojiBtn; icon: "smile"; size: Style.px(40); tip: "Emoji"; checked: emoji.opened; onClicked: emoji.opened ? emoji.close() : emoji.open() }
                IconButton { id: attachBtn; icon: "attach"; size: Style.px(40); tip: "Attach"; iconRotation: attach.opened ? 45 : 0; checked: attach.opened; onClicked: attach.opened ? attach.close() : attach.open() }
            }
            Rectangle {
                id: field
                anchors.left: leftBtns.right
                anchors.leftMargin: Style.sp(6)
                anchors.right: sendBtn.left
                anchors.rightMargin: Style.sp(8)
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.px(9)
                height: Math.min(Style.px(160), Math.max(Style.px(44), input.implicitHeight + 4))
                radius: Math.min(Style.px(22), Style.radius + 8)
                opacity: root.recording ? 0 : 1
                enabled: !root.recording
                Behavior on opacity { NumberAnimation { duration: Style.dur(150) } }
                color: Style.alpha(Theme.text, input.activeFocus ? 0.075 : 0.055)
                border.width: 1
                border.color: input.activeFocus ? Style.alpha(Theme.accent, 0.6) : Style.alpha(Theme.text, 0.07)
                Behavior on border.color { ColorAnimation { duration: Style.dur(150) } }
                Behavior on height { NumberAnimation { duration: Style.dur(100) } }
                Rectangle {   // sunk into the bar: a shade along the top inside edge
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                    anchors.margins: 1
                    height: Math.min(parent.height * 0.6, Style.px(18))
                    radius: parent.radius
                    bottomLeftRadius: 0; bottomRightRadius: 0
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.rgba(0, 0, 0, Theme.dark ? 0.3 : 0.08) }
                        GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0) }
                    }
                }
                Flickable {
                    id: fl
                    anchors.fill: parent
                    anchors.leftMargin: 4; anchors.rightMargin: 4
                    contentHeight: input.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    function ensureVisible(r) {
                        if (contentY >= r.y) contentY = r.y
                        else if (contentY + height <= r.y + r.height) contentY = r.y + r.height - height
                    }
                    TextArea.flickable: TextArea {
                        id: input
                        placeholderText: root.editKey !== "" ? "Edit message" : "Message"
                        placeholderTextColor: Theme.textDim
                        color: Theme.text
                        selectionColor: Style.alpha(Theme.accent, 0.45)
                        selectedTextColor: Theme.text
                        wrapMode: TextArea.Wrap
                        font.family: Style.family
                        font.pixelSize: Style.px(14.5)
                        topPadding: 12; bottomPadding: 12; leftPadding: 12; rightPadding: 12
                        background: null
                        onCursorRectangleChanged: fl.ensureVisible(cursorRectangle)
                        onTextChanged: {
                            if (root.restoring) return
                            Backend.setTyping(text)
                            mentionPopup.check()
                        }
                        Keys.onPressed: (ev) => {
                            if (mentionPopup.visible && (ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter || ev.key === Qt.Key_Tab)) {
                                mentionPopup.choose(mentionPopup.current); ev.accepted = true; return
                            }
                            if (mentionPopup.visible && ev.key === Qt.Key_Down) { mentionPopup.current = Math.min(mentionPopup.items.length - 1, mentionPopup.current + 1); ev.accepted = true; return }
                            if (mentionPopup.visible && ev.key === Qt.Key_Up) { mentionPopup.current = Math.max(0, mentionPopup.current - 1); ev.accepted = true; return }
                            if ((ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter)) {
                                var newline = ev.modifiers & Qt.ShiftModifier
                                if (Prefs.enterSends ? !newline : (ev.modifiers & Qt.ControlModifier)) { root.send(); ev.accepted = true }
                                return
                            }
                            if (ev.key === Qt.Key_Escape && (root.replyKey !== "" || root.editKey !== "")) { root.cancel(); ev.accepted = true; return }
                            if (ev.key === Qt.Key_Up && input.text === "") {
                                var k = Backend.lastMineKey()
                                if (k !== "") { root.startEdit(k); ev.accepted = true }
                                return
                            }
                            if (ev.matches(StandardKey.Paste) && Backend.pasteImage()) ev.accepted = true
                        }
                    }
                }
            }
            // voice note being recorded: cancel, red dot, time, live waveform
            Rectangle {
                id: recStrip
                anchors.left: parent.left
                anchors.leftMargin: Style.sp(8)
                anchors.right: sendBtn.left
                anchors.rightMargin: Style.sp(8)
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.px(9)
                height: Style.px(44)
                radius: height / 2
                visible: opacity > 0
                opacity: root.recording ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Style.dur(160) } }
                transform: Translate { x: root.recording ? 0 : Style.px(40); Behavior on x { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } } }
                color: root.cancelling ? Style.alpha("#ff4d6d", 0.16) : Style.alpha(Theme.text, 0.055)
                Behavior on color { ColorAnimation { duration: Style.dur(150) } }
                border.width: 1
                border.color: Style.alpha("#ff4d6d", root.cancelling ? 0.7 : 0.25)
                IconButton {
                    id: recTrash
                    anchors.left: parent.left; anchors.leftMargin: 2
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !root.holdRec
                    icon: "trash"; size: Style.px(40); tip: "Discard (Esc)"
                    onClicked: Backend.stopRecording(false)
                }
                Rectangle {
                    id: recDot
                    anchors.left: parent.left; anchors.leftMargin: Style.px(46)
                    anchors.verticalCenter: parent.verticalCenter
                    width: Style.px(10); height: width; radius: width / 2
                    color: "#ff4d6d"
                    SequentialAnimation on opacity {
                        running: root.recording
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.25; duration: 600; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1; duration: 600; easing.type: Easing.InOutSine }
                    }
                }
                Label2 {
                    id: recTime
                    anchors.left: recDot.right; anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: Math.floor(Backend.recSeconds / 60) + ":" + ("0" + Math.floor(Backend.recSeconds) % 60).slice(-2)
                    size: 14
                }
                Label2 {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.horizontalCenterOffset: root.dragX * 0.5
                    anchors.verticalCenter: parent.verticalCenter
                    visible: root.holdRec
                    text: root.cancelling ? "Release to discard" : "‹  Slide to cancel"
                    color: root.cancelling ? "#ff4d6d" : Theme.textDim
                    size: 13
                }
                // live waveform: newest bar on the right
                Item {
                    id: recWave
                    visible: !root.holdRec
                    anchors.left: recTime.right; anchors.leftMargin: Style.px(12)
                    anchors.right: parent.right; anchors.rightMargin: Style.px(14)
                    anchors.verticalCenter: parent.verticalCenter
                    height: Style.px(30)
                    clip: true
                    Row {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        layoutDirection: Qt.LeftToRight
                        Repeater {
                            model: Backend.recLevels
                            Rectangle {
                                width: 3; radius: 1.5
                                height: Math.max(3, modelData * recWave.height)
                                anchors.verticalCenter: parent.verticalCenter
                                color: Theme.accent
                                opacity: 0.45 + 0.55 * modelData
                            }
                        }
                    }
                }
            }
            // send / voice button
            Rectangle {
                id: recHalo
                anchors.centerIn: sendBtn
                width: sendBtn.width; height: width; radius: width / 2
                color: Style.alpha("#ff4d6d", 0.28)
                visible: root.recording
                scale: 1 + 0.9 * Backend.recLevel
                Behavior on scale { NumberAnimation { duration: 90 } }
            }
            Shadow {   // the send button floats: shadow and a darker side under it
                anchors.fill: sendBtn
                radius: width / 2
                depth: sma.pressed ? 2 : 7
                strength: Theme.dark ? 0.6 : 0.25
                scale: sendBtn.scale
            }
            Rectangle {
                anchors.fill: sendBtn
                anchors.topMargin: 3; anchors.bottomMargin: -3
                radius: width / 2
                color: Style.mix(Theme.accent2, "#000000", 0.42)
                scale: sendBtn.scale
            }
            Rectangle {
                id: sendBtn
                anchors.right: parent.right
                anchors.rightMargin: Style.sp(12)
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.px(9)
                width: Style.px(44); height: width; radius: width / 2
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.accent }
                    GradientStop { position: 1; color: Theme.accent2 }
                }
                scale: root.holdRec ? 1.3 : sma.pressed ? 0.88 : (sma.containsMouse ? 1.06 : 1)
                Behavior on scale { NumberAnimation { duration: Style.dur(140); easing.type: Easing.OutBack } }
                Icon {
                    id: sendIcon
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: root.hasText || root.editKey !== "" ? 1 : 0
                    name: root.holdRec ? "mic" : root.recording ? "send-fill" : root.editKey !== "" ? "check" : (root.hasText ? "send-fill" : "mic")
                    color: Theme.onAccent
                    size: Style.px(21)
                    rotation: root.hasText || (root.recording && !root.holdRec) ? 0 : -20
                    Behavior on rotation { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutBack } }
                }
                Rectangle {   // gloss
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 2
                    width: parent.width * 0.72; height: parent.height * 0.42
                    radius: height / 2
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.38) }
                        GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0) }
                    }
                }
                MouseArea {
                    // tap the mic: record until send or discard; hold it: record while held,
                    // release to send, slide left to discard
                    id: sma
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    preventStealing: true
                    property bool micMode: false
                    property bool holdTried: false
                    property real pressX: 0
                    Timer {
                        id: holdTimer
                        interval: 280
                        onTriggered: {
                            sma.holdTried = true
                            if (sma.pressed && Backend.startRecording()) root.holdRec = true
                        }
                    }
                    onPressed: (m) => {
                        micMode = !(root.hasText || root.editKey !== "") && !root.recording && root.canSend
                        holdTried = false
                        pressX = m.x
                        root.dragX = 0
                        if (micMode) holdTimer.restart()
                    }
                    onPositionChanged: (m) => { if (root.holdRec) root.dragX = Math.min(0, m.x - pressX) }
                    onReleased: {
                        holdTimer.stop()
                        if (root.holdRec) {
                            var discard = root.cancelling
                            root.holdRec = false
                            root.dragX = 0
                            Backend.stopRecording(!discard)
                            if (!discard) flyAnim.restart()
                            return
                        }
                        if (root.recording) { Backend.stopRecording(true); flyAnim.restart(); return }
                        if (micMode) { if (!holdTried) Backend.startRecording(); return }
                        if (root.hasText || root.editKey !== "") { root.send(); flyAnim.restart() }
                    }
                    onCanceled: {
                        holdTimer.stop()
                        if (root.holdRec) { root.holdRec = false; root.dragX = 0; Backend.stopRecording(false) }
                    }
                }
                SequentialAnimation {
                    id: flyAnim
                    NumberAnimation { target: sendIcon; property: "anchors.horizontalCenterOffset"; to: 14; duration: 120; easing.type: Easing.InQuad }
                    PropertyAction { target: sendIcon; property: "opacity"; value: 0 }
                    PropertyAction { target: sendIcon; property: "anchors.horizontalCenterOffset"; value: -12 }
                    PropertyAction { target: sendIcon; property: "opacity"; value: 1 }
                    NumberAnimation { target: sendIcon; property: "anchors.horizontalCenterOffset"; to: 0; duration: 160; easing.type: Easing.OutBack }
                }
            }
        }
    }

    // @mention suggestions
    Popup {
        id: mentionPopup
        property var items: []
        property int current: 0
        property int at: -1
        x: field.x + 10
        y: -height - 4
        width: Style.px(260)
        padding: 6
        visible: false
        closePolicy: Popup.CloseOnEscape
        function check() {
            var upto = input.text.substring(0, input.cursorPosition)
            var m = upto.match(/(^|\s)@([^\s@]*)$/)
            if (!m || Backend.header.kind === "direct" || Backend.header.kind === undefined) { close(); return }
            items = Backend.mentionList(m[2])
            at = upto.length - m[2].length - 1
            current = 0
            if (items.length > 0) open(); else close()
        }
        function choose(i) {
            if (i < 0 || i >= items.length) return
            var it = items[i]
            var first = it.name.split(" ")[0]
            var before = input.text.substring(0, at), after = input.text.substring(input.cursorPosition)
            root.restoring = true
            input.text = before + "@" + first + " " + after
            root.restoring = false
            input.cursorPosition = (before + "@" + first + " ").length
            var ms = root.mentions.slice(); if (ms.indexOf(it.iid) < 0) ms.push(it.iid); root.mentions = ms
            close()
        }
        background: Rectangle { color: Theme.surface2; radius: 12; border.color: Theme.divider }
        contentItem: Column {
            Repeater {
                model: mentionPopup.items
                Rectangle {
                    width: mentionPopup.width - 12
                    height: Style.px(42)
                    radius: 8
                    color: index === mentionPopup.current ? Style.alpha(Theme.accent, 0.18) : "transparent"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 8
                        spacing: 10
                        Avatar { size: Style.px(30); initials: modelData.initials; colorIndex: modelData.color; source: modelData.avatar }
                        Label2 { text: modelData.name; anchors.verticalCenter: parent.verticalCenter; size: 14 }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: mentionPopup.choose(index); hoverEnabled: true; onEntered: mentionPopup.current = index }
                }
            }
        }
    }

    EmojiPicker {
        id: emoji
        x: Style.sp(8)
        y: -height - 6
        onPicked: (e) => root.insertText(e)
    }
    StickerPicker {
        id: stickers
        x: Style.sp(8)
        y: -height - 6
        onPicked: (p, s) => Backend.sendSticker(p, s)
    }
    PollDialog {
        id: pollDialog
        parent: Overlay.overlay
        onCreate: (q, opts, multi) => Backend.sendPoll(q, opts, multi)
    }
    FileDialog {
        id: photoDialog
        title: "Send a picture"
        nameFilters: ["Pictures (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.heic)", "All files (*)"]
        onAccepted: Backend.sendFileUrl(String(selectedFile), "")
    }
    FileDialog {
        id: fileDialog
        title: "Send a file"
        onAccepted: Backend.sendFileUrl(String(selectedFile), "")
    }
    Popup {
        id: attach
        x: Style.sp(40)
        y: -height - 6
        padding: 10
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            color: Theme.surface2; radius: 16; border.color: Theme.divider
            Rectangle { anchors.fill: parent; z: -1; radius: 16; color: "black"; opacity: 0.25; anchors.topMargin: 6; anchors.bottomMargin: -6 }
        }
        enter: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(140) }
                NumberAnimation { property: "scale"; from: 0.85; to: 1; duration: Style.dur(220); easing.type: Easing.OutBack }
            }
        }
        contentItem: Column {
            spacing: 2
            Repeater {
                model: [
                    { icon: "image", text: "Photo", c1: "#8b5cf6", c2: "#6366f1", act: "photo" },
                    { icon: "file", text: "File", c1: "#3b82f6", c2: "#06b6d4", act: "file" },
                    { icon: "poll", text: "Poll", c1: "#f59e0b", c2: "#ef4444", act: "poll" },
                    { icon: "dice", text: "Play Ludo", c1: "#22c55e", c2: "#3b82f6", act: "ludo" },
                    { icon: "sword", text: "Arena battle", c1: "#f97316", c2: "#ef4444", act: "arena" },
                    { icon: "sticker", text: "Sticker", c1: "#ec4899", c2: "#f43f5e", act: "sticker" }
                ]
                Rectangle {
                    width: Style.px(190); height: Style.px(46); radius: 10
                    color: ama.containsMouse ? Style.alpha(Theme.text, 0.07) : "transparent"
                    Row {
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 12
                        Rectangle {
                            width: Style.px(32); height: width; radius: width / 2
                            gradient: Gradient { GradientStop { position: 0; color: modelData.c1 } GradientStop { position: 1; color: modelData.c2 } }
                            Icon { anchors.centerIn: parent; name: modelData.icon; size: parent.width * 0.55; color: "white" }
                        }
                        Label2 { text: modelData.text; anchors.verticalCenter: parent.verticalCenter; size: 14 }
                    }
                    MouseArea {
                        id: ama
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            attach.close()
                            if (modelData.act === "photo") photoDialog.open()
                            else if (modelData.act === "file") fileDialog.open()
                            else if (modelData.act === "poll") pollDialog.open()
                            else if (modelData.act === "sticker") stickers.open()
                            else if (modelData.act === "ludo" || modelData.act === "arena") Games.newMatch(modelData.act, Backend.current)
                        }
                    }
                }
            }
        }
    }
}
