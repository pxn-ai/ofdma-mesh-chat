import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Shapes
import "fmt.js" as Fmt

// One message (or group event) of the open chat.
Item {
    id: row
    required property int index
    required property string key
    required property bool mine
    required property string kind
    required property string text
    required property real ts
    required property string timeText
    required property bool deleted
    required property bool edited
    required property bool pinned
    required property string senderName
    required property int senderColor
    required property string senderInitials
    required property string senderAvatar
    required property string replyKey
    required property string replyName
    required property string replyText
    required property string fwdName
    required property var reactions
    required property string status
    required property var att
    required property var poll
    required property string sysText
    required property var sticker
    required property bool mentionMe
    required property bool fresh
    required property bool showDate
    required property string dateText
    required property bool firstOfGroup
    required property bool lastOfGroup
    required property bool emojiOnly
    required property bool highlight

    readonly property var view: ListView.view
    readonly property bool isGroup: view ? view.isGroup : false
    readonly property bool isSys: kind === "sys"
    readonly property bool bare: !deleted && (kind === "sticker" || (kind === "text" && emojiOnly && replyKey === "" && fwdName === ""))
    readonly property real maxW: Math.min(Style.px(560), width * (width < 600 ? 0.86 : 0.7))
    readonly property real gutter: isGroup && !mine ? Style.px(42) : 0
    readonly property color fg: mine ? Theme.bubbleOutText : Theme.bubbleInText
    readonly property color fgDim: Style.alpha(fg, 0.66)
    readonly property bool hasAtt: att !== null && att !== undefined && !deleted
    property real swipe: 0

    width: view ? view.width : 400
    height: col.height + (lastOfGroup ? Style.sp(8) : Style.sp(2))

    // flash when jumped to
    Rectangle {
        id: flash
        anchors.fill: parent
        color: Style.alpha(Theme.accent, 0.22)
        opacity: 0
    }
    onHighlightChanged: if (highlight) flashAnim.restart()
    SequentialAnimation {
        id: flashAnim
        NumberAnimation { target: flash; property: "opacity"; to: 1; duration: 180 }
        PauseAnimation { duration: 500 }
        NumberAnimation { target: flash; property: "opacity"; to: 0; duration: 700 }
    }

    Column {
        id: col
        x: Style.sp(14)
        width: row.width - 2 * Style.sp(14)
        spacing: Style.sp(4)

        // day chip
        Item {
            visible: row.showDate
            width: parent.width
            height: visible ? Style.px(40) : 0
            Rectangle {
                anchors.centerIn: parent
                height: Style.px(26)
                width: dl.implicitWidth + 24
                radius: height / 2
                color: Style.alpha(Theme.surface, 0.88)
                border.color: Style.alpha(Theme.text, 0.06)
                Label2 { id: dl; anchors.centerIn: parent; text: row.dateText; size: 12; font.weight: Font.Medium; color: Theme.textDim }
            }
        }

        // group event line
        Item {
            visible: row.isSys
            width: parent.width
            height: visible ? sysPill.height + Style.sp(6) : 0
            Rectangle {
                id: sysPill
                anchors.horizontalCenter: parent.horizontalCenter
                y: Style.sp(3)
                width: Math.min(parent.width * 0.86, sysLabel.implicitWidth + 28)
                height: sysLabel.height + 12
                radius: Math.min(14, height / 2)
                color: Style.alpha(Theme.surface, 0.85)
                border.color: Style.alpha(Theme.accent, 0.25)
                Label2 {
                    id: sysLabel
                    anchors.centerIn: parent
                    width: Math.min(implicitWidth, parent.parent.width * 0.86 - 28)
                    text: row.sysText
                    size: 12.5
                    color: Theme.textDim
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }

        // the message
        Item {
            id: line
            visible: !row.isSys
            width: parent.width
            height: visible ? bubble.height + (reacts.visible ? reacts.height - Style.px(6) : 0) + (row.isGroup && !row.mine && row.firstOfGroup ? 0 : 0) : 0

            HoverHandler { id: hover }
            WheelHandler {   // two-finger swipe sideways to reply
                orientation: Qt.Horizontal
                onWheel: (ev) => {
                    var d = ev.pixelDelta.x !== 0 ? ev.pixelDelta.x : ev.angleDelta.x / 3
                    row.swipe = Math.max(-80, Math.min(80, row.swipe + d))
                    swipeEnd.restart()
                }
            }
            Timer {
                id: swipeEnd
                interval: 160
                onTriggered: {
                    if (Math.abs(row.swipe) > 50 && !row.deleted) row.view.replyTo(row.key)
                    swipeBack.restart()
                }
            }
            NumberAnimation { id: swipeBack; target: row; property: "swipe"; to: 0; duration: 220; easing.type: Easing.OutBack }

            Avatar {
                visible: row.isGroup && !row.mine && row.lastOfGroup
                size: Style.px(32)
                anchors.bottom: bubble.bottom
                x: 0
                initials: row.senderInitials
                colorIndex: row.senderColor
                source: row.senderAvatar
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: row.view.openContactOf(row.key) }
            }

            Icon {   // swipe hint
                name: "reply"
                size: Style.px(22)
                color: Theme.accent
                opacity: Math.min(1, Math.abs(row.swipe) / 50)
                scale: 0.6 + 0.4 * opacity
                anchors.verticalCenter: bubble.verticalCenter
                x: row.mine ? bubble.x + bubble.width + 10 : bubble.x - width - 10
                visible: row.swipe !== 0
            }

            Item {
                id: bubble
                x: (row.mine ? line.width - width : row.gutter) - row.swipe
                width: content.width
                height: content.height
                transformOrigin: row.mine ? Item.BottomRight : Item.BottomLeft
                transform: Rotation {   // new bubbles swing up into place
                    id: flip
                    origin.x: row.mine ? bubble.width : 0
                    origin.y: bubble.height
                    axis { x: 1; y: row.mine ? -0.35 : 0.35; z: 0 }
                    angle: 0
                }

                // a soft shadow and the bubble's edge below it: bubbles sit on the page like tiles
                Repeater {
                    model: Theme.bubbleShadow && !row.bare ? 3 : 0
                    Rectangle {
                        anchors.fill: bg
                        anchors.topMargin: 3 + index * 2
                        anchors.bottomMargin: -(4 + index * 3)
                        anchors.leftMargin: -index * 1.5 + 1
                        anchors.rightMargin: -index * 1.5 - 1
                        radius: bg.radius + index
                        topLeftRadius: bg.topLeftRadius + index; topRightRadius: bg.topRightRadius + index
                        bottomLeftRadius: bg.bottomLeftRadius + index; bottomRightRadius: bg.bottomRightRadius + index
                        color: "black"
                        opacity: (Theme.dark ? 0.17 : 0.06) * (1 - index * 0.28)
                    }
                }
                Rectangle {
                    visible: !row.bare
                    anchors.fill: bg
                    anchors.topMargin: 3
                    anchors.bottomMargin: -3
                    radius: bg.radius
                    topLeftRadius: bg.topLeftRadius; topRightRadius: bg.topRightRadius
                    bottomLeftRadius: bg.bottomLeftRadius; bottomRightRadius: bg.bottomRightRadius
                    color: Style.mix(row.mine ? Theme.bubbleOut2 : Theme.bubbleIn, "#000000", Theme.dark ? 0.45 : 0.16)
                }
                Rectangle {
                    id: bg
                    visible: !row.bare
                    anchors.fill: parent
                    readonly property real r: Theme.bubbleRadius === undefined ? 18 : Theme.bubbleRadius
                    readonly property real small: Math.min(r, 5)
                    radius: r
                    topLeftRadius: !row.mine && !row.firstOfGroup ? small : r
                    bottomLeftRadius: !row.mine && (!row.lastOfGroup || Theme.bubbleTail) ? small : r
                    topRightRadius: row.mine && !row.firstOfGroup ? small : r
                    bottomRightRadius: row.mine && (!row.lastOfGroup || Theme.bubbleTail) ? small : r
                    gradient: Gradient {
                        GradientStop { position: 0; color: row.mine ? Theme.bubbleOut : Theme.bubbleIn }
                        GradientStop { position: 1; color: row.mine ? Theme.bubbleOut2 : Theme.bubbleIn }
                    }
                    border.width: row.mentionMe && !row.mine ? 1.5 : 0
                    border.color: Theme.accent
                    Rectangle {   // gloss across the top
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                        anchors.margins: 1
                        height: Math.min(parent.height * 0.5, Style.px(26))
                        radius: parent.radius
                        topLeftRadius: Math.max(0, parent.topLeftRadius - 1); topRightRadius: Math.max(0, parent.topRightRadius - 1)
                        bottomLeftRadius: 0; bottomRightRadius: 0
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.rgba(1, 1, 1, row.mine ? 0.2 : (Theme.dark ? 0.07 : 0.5)) }
                            GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0) }
                        }
                    }
                }
                // tail
                Shape {
                    visible: Theme.bubbleTail && row.lastOfGroup && !row.bare
                    width: 12; height: 15
                    anchors.bottom: parent.bottom
                    x: row.mine ? parent.width - 1 : -width + 1
                    layer.enabled: true
                    layer.samples: 4
                    ShapePath {
                        fillColor: row.mine ? Theme.bubbleOut2 : Theme.bubbleIn
                        strokeColor: "transparent"
                        PathSvg { path: row.mine ? "M0,0 C1,8 4,12 12,15 L0,15 Z" : "M12,0 C11,8 8,12 0,15 L12,15 Z" }
                    }
                }

                Column {
                    id: content
                    readonly property real pad: row.bare ? 0 : Style.px(10)
                    readonly property real innerMax: row.maxW - 2 * pad
                    padding: pad
                    topPadding: row.bare ? 0 : Style.px(7)
                    bottomPadding: row.bare ? 0 : Style.px(7)
                    spacing: Style.px(4)
                    width: Math.max(minW, bodyW + 2 * pad)
                    readonly property real minW: row.bare ? 0 : Style.px(64)
                    readonly property real bodyW: {
                        var w = 0
                        if (name.visible) w = Math.max(w, name.implicitWidth)
                        if (fwd.visible) w = Math.max(w, fwd.implicitWidth)
                        if (quote.visible) w = Math.max(w, Math.min(innerMax, quote.natural))
                        if (body.item) w = Math.max(w, body.item.wantWidth)
                        if (timeLine.visible) w = Math.max(w, timeLine.implicitWidth)
                        return Math.min(innerMax, w)
                    }

                    Label2 {
                        id: name
                        visible: row.isGroup && !row.mine && row.firstOfGroup && !row.bare
                        text: row.senderName
                        size: 13
                        font.weight: Font.DemiBold
                        color: Style.c1(row.senderColor)
                        width: Math.min(implicitWidth, content.innerMax)
                    }
                    Row {
                        id: fwd
                        visible: row.fwdName !== "" && !row.deleted
                        spacing: 4
                        Icon { name: "forward"; size: Style.px(14); color: row.fgDim; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { text: "Forwarded from " + row.fwdName; size: 12; color: row.fgDim; font.italic: true }
                    }
                    Rectangle {
                        id: quote
                        visible: row.replyKey !== "" && !row.deleted
                        readonly property real natural: Math.max(qn.implicitWidth, qt.implicitWidth) + 22
                        width: content.bodyW
                        height: visible ? qcol.height + 10 : 0
                        radius: 8
                        color: row.mine ? Style.alpha("white", 0.16) : Style.alpha(Theme.accent, 0.12)
                        clip: true
                        Rectangle { width: 3; height: parent.height; color: row.mine ? Style.alpha("white", 0.85) : Theme.accent }
                        Column {
                            id: qcol
                            x: 11; y: 5
                            width: parent.width - 18
                            Label2 { id: qn; width: parent.width; text: row.replyName; size: 12.5; font.weight: Font.DemiBold; color: row.mine ? row.fg : Theme.accent }
                            Label2 { id: qt; width: parent.width; text: row.replyText; size: 12.5; color: row.fgDim; maximumLineCount: 2; wrapMode: Text.WordWrap }
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: row.view.jumpTo(row.replyKey) }
                    }
                    Loader {
                        id: body
                        sourceComponent: row.deleted ? deletedBody
                                       : row.kind === "image" ? imageBody
                                       : row.kind === "file" ? fileBody
                                       : row.kind === "voice" ? voiceBody
                                       : row.kind === "call" ? callBody
                                       : row.kind === "poll" ? pollBody
                                       : row.kind === "game" ? gameBody
                                       : row.kind === "sticker" ? stickerBody
                                       : textBody
                    }
                    Row {
                        id: timeLine
                        visible: !(body.item && body.item.timeInside)
                        anchors.right: parent.right
                        anchors.rightMargin: content.pad
                        spacing: 4
                        height: Style.px(16)
                        Icon { visible: row.pinned; name: "pin"; size: Style.px(12); color: row.bare ? Theme.textDim : row.fgDim; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { visible: row.edited && !row.deleted; text: "edited"; size: 11; color: row.bare ? Theme.textDim : row.fgDim; anchors.verticalCenter: parent.verticalCenter }
                        Label2 { text: row.timeText; size: 11; color: row.bare ? Theme.textDim : row.fgDim; anchors.verticalCenter: parent.verticalCenter }
                        Ticks { visible: row.mine && !row.deleted; status: row.status; size: Style.px(15); color: row.bare ? Theme.textDim : row.fgDim; anchors.verticalCenter: parent.verticalCenter }
                    }
                }

                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: (ev) => row.view.openMenu(row, ev.position.x + bubble.x, ev.position.y + bubble.y)
                }
                TapHandler {
                    acceptedButtons: Qt.LeftButton
                    onDoubleTapped: if (!row.deleted) Backend.toggleReaction(row.key, (Prefs.recentEmoji && Prefs.recentEmoji.length) ? Prefs.recentEmoji[0] : "❤️")
                }
            }

            // hover actions
            Row {
                id: actions
                opacity: hover.hovered && !row.deleted ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Style.dur(120) } }
                anchors.verticalCenter: bubble.verticalCenter
                x: row.mine ? bubble.x - width - 6 : bubble.x + bubble.width + 6
                spacing: 0
                layoutDirection: row.mine ? Qt.RightToLeft : Qt.LeftToRight
                IconButton { icon: "smile"; size: Style.px(30); background: Style.alpha(Theme.surface, 0.8); onClicked: row.view.pickReaction(row, actions.x + x + width / 2, actions.y) ; tip: "React" }
                IconButton { icon: "reply"; size: Style.px(30); background: Style.alpha(Theme.surface, 0.8); onClicked: row.view.replyTo(row.key); tip: "Reply" }
                IconButton { icon: "more-h"; size: Style.px(30); background: Style.alpha(Theme.surface, 0.8); onClicked: row.view.openMenu(row, actions.x + x, actions.y + height) ; tip: "More" }
            }

            // reactions
            Flow {
                id: reacts
                visible: row.reactions && row.reactions.length > 0 && !row.deleted
                width: Math.min(row.maxW, line.width - row.gutter)
                layoutDirection: row.mine ? Qt.RightToLeft : Qt.LeftToRight
                x: row.mine ? line.width - width - 4 - row.swipe : row.gutter + 4 - row.swipe
                y: bubble.height - Style.px(6)
                spacing: 4
                Repeater {
                    model: row.reactions
                    Rectangle {
                        id: chip
                        height: Style.px(26)
                        width: chipRow.implicitWidth + 14
                        radius: height / 2
                        color: modelData.mine ? Style.mix(Theme.surface2, Theme.accent, 0.25) : Theme.surface2
                        border.width: 1.2
                        border.color: modelData.mine ? Theme.accent : Style.alpha(Theme.text, 0.1)
                        Row {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: 4
                            Text { text: modelData.e; font.pixelSize: Style.px(14); anchors.verticalCenter: parent.verticalCenter }
                            Label2 { visible: modelData.n > 1; text: modelData.n; size: 12; font.weight: Font.DemiBold; color: modelData.mine ? Theme.accent : Theme.text; anchors.verticalCenter: parent.verticalCenter }
                        }
                        scale: 0
                        Component.onCompleted: popIn.start()
                        NumberAnimation { id: popIn; target: chip; property: "scale"; from: 0.3; to: 1; duration: Style.dur(260); easing.type: Easing.OutBack }
                        MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Backend.toggleReaction(row.key, modelData.e) }
                        Tip { text: modelData.names; visible: cma.containsMouse }
                    }
                }
            }

            // reaction burst
            Repeater {
                id: burst
                model: 0
                Text {
                    id: be
                    property real dx: (Math.random() - 0.5) * 120
                    text: burst.emoji
                    font.pixelSize: Style.px(22 + Math.random() * 14)
                    x: (row.mine ? bubble.x + bubble.width - 30 : bubble.x + 20)
                    y: bubble.height - 10
                    opacity: 0
                    Component.onCompleted: fly.start()
                    ParallelAnimation {
                        id: fly
                        NumberAnimation { target: be; property: "y"; to: -60 - Math.random() * 60; duration: 900; easing.type: Easing.OutCubic }
                        NumberAnimation { target: be; property: "x"; to: be.x + be.dx; duration: 900; easing.type: Easing.OutCubic }
                        SequentialAnimation {
                            NumberAnimation { target: be; property: "opacity"; to: 1; duration: 120 }
                            PauseAnimation { duration: 450 }
                            NumberAnimation { target: be; property: "opacity"; to: 0; duration: 330 }
                        }
                        NumberAnimation { target: be; property: "scale"; from: 0.5; to: 1.3; duration: 900 }
                    }
                }
                property string emoji: ""
            }
            Connections {
                target: Backend
                function onReactionBurst(k, e) {
                    if (k !== row.key || !Style.lively) return
                    burst.model = 0
                    burst.emoji = e
                    burst.model = 7
                }
            }
        }
    }

    // ------------------------------------------------------------------ bodies
    Component {
        id: textBody
        TextEdit {
            id: te
            readonly property real wantWidth: Math.min(content.innerMax, natural + (oneLine ? timeW : 0))
            readonly property real natural: meas.implicitWidth + 1
            readonly property real timeW: timeLine.implicitWidth + 10
            readonly property bool oneLine: !row.emojiOnly && natural + timeW <= content.innerMax && meas.lineCount <= 1
            readonly property bool timeInside: false
            width: Math.min(content.innerMax, natural)
            height: implicitHeight - (oneLine ? timeLine.height + content.spacing : 0)
            text: row.emojiOnly ? Fmt.esc(row.text) : Fmt.rich(row.text, row.mine ? "#ffffff" : Theme.accent, row.mine ? "#ffffff" : Theme.accent,
                                   row.mine ? "rgba(255,255,255,0.18)" : Style.alpha(Theme.text, 0.1), "monospace")
            textFormat: TextEdit.RichText
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            color: row.emojiOnly ? Theme.text : row.fg
            selectionColor: row.mine ? Style.alpha("white", 0.35) : Style.alpha(Theme.accent, 0.35)
            selectedTextColor: color
            font.family: Style.family
            font.pixelSize: row.emojiOnly ? Style.px(row.text.length <= 2 ? 46 : row.text.length <= 6 ? 36 : 28) : Style.px(14.5)
            onLinkActivated: (link) => Backend.openUrl(link)
            HoverHandler { cursorShape: te.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor }
            Text {
                id: meas
                visible: false
                text: te.text
                textFormat: Text.RichText
                font: te.font
                width: content.innerMax
                wrapMode: Text.Wrap
                // implicitWidth of a wrapped Text is its widest line
            }
            // big emoji bounce in
            scale: 1
            Component.onCompleted: if (row.emojiOnly && row.fresh && Style.lively && (Date.now() / 1000 - row.ts) < 8) jump.start()
            SequentialAnimation {
                id: jump
                NumberAnimation { target: te; property: "scale"; from: 0.4; to: 1.25; duration: 260; easing.type: Easing.OutQuad }
                NumberAnimation { target: te; property: "scale"; to: 1; duration: 300; easing.type: Easing.OutBounce }
            }
        }
    }
    Component {
        id: deletedBody
        Row {
            readonly property real wantWidth: implicitWidth
            readonly property bool timeInside: false
            spacing: 6
            Icon { name: "close"; size: Style.px(15); color: row.fgDim; anchors.verticalCenter: parent.verticalCenter }
            Label2 { text: row.mine ? "You deleted this message" : "This message was deleted"; size: 14; font.italic: true; color: row.fgDim }
        }
    }
    Component {
        id: stickerBody
        Sticker {
            readonly property real wantWidth: width
            readonly property bool timeInside: false
            size: Style.px(150)
            pack: row.sticker && row.sticker.length > 0 ? row.sticker[0] : "mesh"
            sticker: row.sticker && row.sticker.length > 1 ? row.sticker[1] : "wave"
            playing: hover.hovered || freshPlay.running
            Timer { id: freshPlay; interval: 4000; running: row.fresh && (Date.now() / 1000 - row.ts) < 8 }
        }
    }
    Component {
        id: imageBody
        Column {
            id: ib
            readonly property real wantWidth: imgBox.width
            readonly property bool timeInside: captionText.text === ""
            spacing: 6
            readonly property real aspect: row.att && row.att.w > 0 && row.att.h > 0 ? row.att.h / row.att.w : 0.75
            Item {
                id: imgBox
                width: Math.min(content.innerMax, Style.px(320))
                height: Math.max(Style.px(110), Math.min(Style.px(380), width * ib.aspect))
                RoundImage {
                    id: thumbImg
                    anchors.fill: parent
                    radius: Math.max(4, (Theme.bubbleRadius || 18) - 6)
                    source: row.att ? row.att.thumb : ""
                    blur: 1.0
                    visible: !full.visible || full.status !== Image.Ready
                }
                Rectangle {   // behind a see-through picture: dark and light lines both show on it
                    anchors.fill: parent
                    radius: thumbImg.radius
                    color: "#9098a3"
                    visible: !!row.att && row.att.mime === "image/png" && full.status === Image.Ready
                }
                RoundImage {
                    id: full
                    anchors.fill: parent
                    radius: thumbImg.radius
                    source: row.att && row.att.complete ? row.att.url : ""
                    visible: source !== ""
                    sourceSize: Qt.size(Style.px(640), Style.px(760))
                    opacity: status === Image.Ready ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: Style.dur(300) } }
                }
                Rectangle {
                    anchors.centerIn: parent
                    visible: row.att && !row.att.complete
                    width: Style.px(54); height: width; radius: width / 2
                    color: Style.alpha("black", 0.45)
                    ProgressRing {
                        anchors.centerIn: parent
                        visible: row.att && row.att.loading
                        size: parent.width - 6
                        progress: row.att ? row.att.progress : 0
                    }
                    Icon { anchors.centerIn: parent; name: row.att && row.att.loading ? "close" : "download"; color: "white"; size: Style.px(22) }
                    Label2 {
                        anchors.top: parent.bottom; anchors.topMargin: 6; anchors.horizontalCenter: parent.horizontalCenter
                        text: row.att ? row.att.sizeText : ""; color: "white"; size: 11
                        style: Text.Outline; styleColor: Style.alpha("black", 0.5)
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (row.att.complete) row.view.openImage(row.att.url, row.senderName, row.timeText, row.key)
                        else if (!row.att.loading) Backend.download(row.key)
                    }
                }
                Rectangle {   // time over the picture
                    visible: ib.timeInside
                    anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 6
                    height: Style.px(20); width: tr.implicitWidth + 12; radius: height / 2
                    color: Style.alpha("black", 0.45)
                    Row {
                        id: tr
                        anchors.centerIn: parent
                        spacing: 3
                        Label2 { text: row.timeText; size: 11; color: "white"; anchors.verticalCenter: parent.verticalCenter }
                        Ticks { visible: row.mine; status: row.status; size: Style.px(14); color: "white"; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
            Text {
                id: captionText
                visible: text !== ""
                width: imgBox.width
                text: row.text ? Fmt.rich(row.text, row.mine ? "#ffffff" : Theme.accent, row.mine ? "#ffffff" : Theme.accent, "transparent", "monospace") : ""
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                color: row.fg
                font.family: Style.family
                font.pixelSize: Style.px(14.5)
            }
        }
    }
    Component {
        id: fileBody
        Item {
            readonly property real wantWidth: Math.min(content.innerMax, Style.px(290))
            readonly property bool timeInside: false
            width: wantWidth
            height: Style.px(52)
            Rectangle {
                id: ficon
                width: Style.px(46); height: width; radius: width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: row.mine ? Style.alpha("white", 0.2) : Style.alpha(Theme.accent, 0.18)
                Icon {
                    anchors.centerIn: parent
                    name: row.att && row.att.complete ? (row.att.replay ? "play" : "file") : (row.att && row.att.loading ? "close" : "download")
                    size: Style.px(22)
                    color: row.mine ? row.fg : Theme.accent
                }
                ProgressRing {
                    anchors.fill: parent
                    visible: row.att && row.att.loading
                    size: parent.width
                    progress: row.att ? row.att.progress : 0
                    color: row.mine ? row.fg : Theme.accent
                    track: "transparent"
                }
            }
            Column {
                anchors.left: ficon.right; anchors.leftMargin: 10
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Label2 { width: parent.width; text: row.att ? row.att.name : ""; size: 14; color: row.fg; font.weight: Font.Medium; elide: Text.ElideMiddle }
                Label2 {
                    width: parent.width
                    text: row.att ? (row.att.loading ? Math.round(row.att.progress * 100) + "% of " + row.att.sizeText : row.att.replay ? "Match replay · " + row.att.sizeText : row.att.sizeText + (row.att.name.indexOf(".") > 0 ? " · " + row.att.name.split(".").pop().toUpperCase() : "")) : ""
                    size: 12; color: row.fgDim
                }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (row.att.complete && row.att.replay) Games.playReplay(row.key)
                    else if (row.att.complete) { var u = Backend.exportFile(row.key); if (u) Backend.openUrl(u) }
                    else if (!row.att.loading) Backend.download(row.key)
                }
            }
        }
    }
    Component {
        id: voiceBody
        Loader {
            readonly property real wantWidth: Math.min(content.innerMax, Style.px(290))
            readonly property bool timeInside: false
            width: wantWidth
            height: Style.px(48)
            source: "VoiceNote.qml"
            onLoaded: { item.att = Qt.binding(function () { return row.att }); item.mine = row.mine; item.fg = Qt.binding(function () { return row.fg }); item.key = row.key }
        }
    }
    Component {
        id: gameBody
        // An invite to a match: Join while seats are open, Watch live any time.
        Item {
            readonly property real wantWidth: Math.min(content.innerMax, Style.px(280))
            readonly property bool timeInside: false
            readonly property var g: row.att && row.att.game ? row.att.game : ({})
            readonly property var live: { Games.revision; return Games.matchInfo(g.m || "") }
            width: wantWidth
            height: gcol.implicitHeight + 4
            Column {
                id: gcol
                width: parent.width
                spacing: 8
                Row {
                    spacing: 10
                    width: parent.width
                    Rectangle {
                        width: Style.px(44); height: width; radius: Style.px(12)
                        gradient: Gradient {
                            GradientStop { position: 0; color: g.gm === "arena" ? "#f97316" : "#22c55e" }
                            GradientStop { position: 1; color: g.gm === "arena" ? "#ef4444" : "#3b82f6" }
                        }
                        Icon { anchors.centerIn: parent; name: g.gm === "arena" ? "sword" : "dice"; size: parent.width * 0.55; color: "white" }
                    }
                    Column {
                        width: parent.width - Style.px(44) - 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Label2 { width: parent.width; text: g.nm || "Game"; size: 14.5; font.weight: Font.DemiBold; color: row.fg; elide: Text.ElideRight }
                        Label2 { width: parent.width; text: live.status; size: 12; color: row.fgDim; elide: Text.ElideRight }
                    }
                }
                Row {
                    spacing: 8
                    visible: live.known || live.hasReplay
                    AppButton {
                        visible: live.open && !live.inside
                        text: "Join"; icon: "play"; kind: row.mine ? "secondary" : "primary"
                        implicitHeight: Style.px(34)
                        onClicked: Games.fromCard(g.m, true)
                    }
                    AppButton {
                        visible: live.state !== "ended" || live.inside
                        text: live.inside ? "Open" : (live.state === "lobby" ? "Watch" : "Watch live")
                        icon: "eye"; kind: "secondary"
                        implicitHeight: Style.px(34)
                        onClicked: Games.fromCard(g.m, false)
                    }
                    AppButton {
                        visible: live.state === "ended" && !!live.hasReplay
                        text: "Replay"; icon: "play"; kind: "secondary"
                        implicitHeight: Style.px(34)
                        onClicked: Games.playReplay(g.m)
                    }
                }
            }
        }
    }
    Component {
        id: callBody
        Item {
            readonly property real wantWidth: Math.min(content.innerMax, Style.px(250))
            readonly property bool timeInside: false
            width: wantWidth
            height: Style.px(50)
            readonly property var ca: row.att || ({})
            Rectangle {
                id: cic
                x: content.pad - 2
                anchors.verticalCenter: parent.verticalCenter
                width: Style.px(38); height: width; radius: width / 2
                color: row.mine ? Style.alpha("white", 0.2) : (parent.ca.bad ? Style.alpha("#ef4444", 0.16) : Style.alpha("#22c55e", 0.16))
                Icon {
                    anchors.centerIn: parent
                    name: parent.parent.ca.bad && !row.mine ? "phone-off" : "phone"
                    size: Style.px(19)
                    color: row.mine ? row.fg : (parent.parent.ca.bad ? "#ef4444" : "#16a34a")
                    rotation: row.mine ? 0 : 0
                }
            }
            Column {
                anchors.left: cic.right; anchors.leftMargin: 10
                anchors.right: parent.right; anchors.rightMargin: content.pad
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                Label2 { width: parent.width; text: parent.parent.ca.text || "Voice call"; size: 14.5; font.weight: Font.DemiBold; color: row.fg }
                Label2 { width: parent.width; text: parent.parent.ca.sub || ""; size: 12.5; color: row.fgDim }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: Backend.startCall(Backend.current)
            }
        }
    }
    Component {
        id: pollBody
        Column {
            id: pb
            readonly property real wantWidth: Math.min(content.innerMax, Style.px(320))
            readonly property bool timeInside: false
            width: wantWidth
            spacing: 8
            property var p: row.poll || { q: "", options: [], total: 0, multi: false }
            Label2 { width: parent.width; text: pb.p.q; size: 15; font.weight: Font.DemiBold; color: row.fg; wrapMode: Text.WordWrap }
            Label2 { text: pb.p.multi ? "Poll · pick any" : "Poll · pick one"; size: 12; color: row.fgDim }
            Repeater {
                model: pb.p.options
                Item {
                    width: pb.width
                    height: Style.px(40)
                    readonly property real frac: pb.p.total > 0 ? modelData.count / pb.p.total : 0
                    Rectangle {
                        anchors.fill: parent
                        radius: 10
                        color: row.mine ? Style.alpha("white", 0.12) : Style.alpha(Theme.text, 0.06)
                        Rectangle {
                            height: parent.height
                            width: parent.width * frac
                            radius: 10
                            color: row.mine ? Style.alpha("white", 0.28) : Style.alpha(Theme.accent, 0.3)
                            Behavior on width { NumberAnimation { duration: Style.dur(450); easing.type: Easing.OutCubic } }
                        }
                    }
                    Rectangle {
                        id: mark
                        x: 10
                        anchors.verticalCenter: parent.verticalCenter
                        width: Style.px(18); height: width
                        radius: pb.p.multi ? 5 : width / 2
                        color: modelData.mine ? (row.mine ? "white" : Theme.accent) : "transparent"
                        border.width: 2
                        border.color: row.mine ? Style.alpha("white", 0.8) : Theme.accent
                        Icon { anchors.centerIn: parent; visible: modelData.mine; name: "check"; size: parent.width * 0.8; color: row.mine ? Theme.bubbleOut : Theme.onAccent }
                    }
                    Label2 {
                        anchors.left: mark.right; anchors.leftMargin: 10
                        anchors.right: pct.left; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.text; size: 14; color: row.fg
                    }
                    Label2 {
                        id: pct
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: pb.p.total > 0 ? Math.round(frac * 100) + "%" : ""
                        size: 12.5; font.weight: Font.DemiBold; color: row.fgDim
                    }
                    MouseArea {
                        id: pma
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            var mineNow = []
                            for (var i = 0; i < pb.p.options.length; i++) if (pb.p.options[i].mine) mineNow.push(i)
                            var k = mineNow.indexOf(index)
                            if (pb.p.multi) { if (k >= 0) mineNow.splice(k, 1); else mineNow.push(index) }
                            else mineNow = k >= 0 ? [] : [index]
                            Backend.vote(row.key, mineNow)
                        }
                    }
                    Tip { text: modelData.voters ? modelData.voters : "No votes yet"; visible: pma.containsMouse }
                }
            }
            Label2 { text: pb.p.total === 1 ? "1 vote" : pb.p.total + " votes"; size: 12; color: row.fgDim }
        }
    }

    // arrival animation
    Component.onCompleted: {
        if (fresh && !isSys && Style.anim > 0 && (Date.now() / 1000 - ts) < 8) {
            bubble.opacity = 0
            bubble.scale = 0.86
            flip.angle = 62
            arrive.start()
        }
    }
    ParallelAnimation {
        id: arrive
        NumberAnimation { target: bubble; property: "opacity"; to: 1; duration: Style.dur(200) }
        NumberAnimation { target: bubble; property: "scale"; to: 1; duration: Style.dur(360); easing.type: Easing.OutBack }
        NumberAnimation { target: flip; property: "angle"; to: 0; duration: Style.dur(520); easing.type: Easing.OutBack; easing.overshoot: 1.6 }
    }
}
