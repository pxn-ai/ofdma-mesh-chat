import QtQuick
import QtQuick.Controls.Basic

// A chat in the list: avatar, title, last message or typing, time, badges.
Item {
    id: root
    required property int index
    required property string cid
    required property string kind
    required property string title
    required property string initials
    required property int color
    required property string avatar
    required property bool online
    required property int onlineCount
    required property int members
    required property string lastText
    required property string lastSender
    required property string lastTime
    required property bool lastMine
    required property string lastStatus
    required property int unread
    required property string typing
    required property bool muted
    required property bool pinned
    required property string draft
    required property bool mention
    required property bool isAll
    readonly property bool current: Backend.current === cid
    signal menu(var row, real x, real y)
    width: ListView.view ? ListView.view.width : 300
    height: Style.sp(74)

    // the row lifts off the list as a card when it is open or under the mouse
    Item {
        id: card
        anchors.fill: parent
        anchors.leftMargin: 8; anchors.rightMargin: 8
        anchors.topMargin: 3; anchors.bottomMargin: 3
        readonly property bool raised: root.current || ma.containsMouse
        transform: Translate { y: card.raised ? -1.5 : 0; Behavior on y { NumberAnimation { duration: Style.dur(160); easing.type: Easing.OutCubic } } }
        Shadow {
            anchors.fill: parent
            radius: Style.radius
            depth: root.current ? 8 : 5
            strength: Theme.dark ? 0.55 : 0.18
            opacity: card.raised ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Style.dur(180) } }
        }
        Rectangle {
            anchors.fill: parent
            radius: Style.radius
            opacity: card.raised ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Style.dur(180) } }
            border.color: root.current ? Style.alpha(Theme.accent, 0.35) : Style.alpha(Theme.text, 0.06)
            gradient: Gradient {
                GradientStop { position: 0; color: root.current ? Style.mix(Theme.surface2, Theme.accent, Theme.dark ? 0.2 : 0.12) : Style.mix(Theme.surface2, Theme.text, 0.03) }
                GradientStop { position: 1; color: root.current ? Style.mix(Theme.surface, Theme.accent, Theme.dark ? 0.1 : 0.06) : Theme.surface }
            }
            Rectangle {   // top edge catching the light
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                anchors.leftMargin: parent.radius; anchors.rightMargin: parent.radius; anchors.topMargin: 1
                height: 1
                color: Qt.rgba(1, 1, 1, Theme.dark ? 0.1 : 0.7)
            }
            Rectangle {
                visible: root.current
                width: 4; height: parent.height * 0.5; radius: 2
                anchors.verticalCenter: parent.verticalCenter
                x: 2
                gradient: Gradient { GradientStop { position: 0; color: Theme.accent2 } GradientStop { position: 1; color: Theme.accent } }
            }
        }
    }
    Avatar {
        id: av
        x: Style.sp(18)
        anchors.verticalCenter: parent.verticalCenter
        size: Style.px(50)
        initials: root.initials
        colorIndex: root.color
        source: root.avatar
        online: root.online
        showOnline: root.kind === "direct" || root.isAll
        dotBorder: Theme.surface
        ring: root.isAll && root.onlineCount > 0 && root.unread > 0
    }
    Column {
        anchors.left: av.right
        anchors.leftMargin: Style.sp(12)
        anchors.right: parent.right
        anchors.rightMargin: Style.sp(18)
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.px(4)
        Item {
            width: parent.width
            height: tl.implicitHeight
            Row {
                id: titleRow
                width: parent.width - timeRow.width - 8
                spacing: 4
                Label2 {
                    id: tl
                    width: Math.min(implicitWidth, titleRow.width - (mutedIc.visible ? 18 : 0))
                    text: root.title
                    size: 15
                    font.weight: root.unread > 0 ? Font.Bold : Font.DemiBold
                }
                Icon { id: mutedIc; visible: root.muted; name: "volume-off"; size: Style.px(14); color: Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
            }
            Row {
                id: timeRow
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Ticks { visible: root.lastMine && root.typing === ""; status: root.lastStatus; size: Style.px(15); color: Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
                Label2 { text: root.lastTime; size: 12; color: root.unread > 0 && !root.muted ? Theme.accent : Theme.textDim; anchors.verticalCenter: parent.verticalCenter }
            }
        }
        Item {
            width: parent.width
            height: Style.px(20)
            Item {
                anchors.left: parent.left
                anchors.right: badges.left
                anchors.rightMargin: 6
                height: parent.height
                Row {
                    visible: root.typing !== ""
                    spacing: 6
                    anchors.verticalCenter: parent.verticalCenter
                    TypingDots { dot: Style.px(5); anchors.verticalCenter: parent.verticalCenter }
                    Label2 { text: root.typing; size: 13.5; color: Theme.accent; font.italic: true }
                }
                Label2 {
                    visible: root.typing === ""
                    width: parent.width
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.StyledText
                    text: root.draft !== "" && !root.current
                          ? "<font color='" + Theme.danger + "'>Draft:</font> " + esc(root.draft)
                          : (root.lastSender !== "" ? "<font color='" + Theme.text + "'>" + esc(root.lastSender) + ":</font> " : "") + esc(root.lastText)
                    size: 13.5
                    dim: true
                    function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
                }
            }
            Row {
                id: badges
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Rectangle {
                    visible: root.mention
                    width: Style.px(20); height: width; radius: width / 2
                    color: Theme.accent
                    Icon { anchors.centerIn: parent; name: "at"; size: parent.width * 0.7; color: Theme.onAccent }
                }
                Badge { count: root.unread; muted: root.muted; anchors.verticalCenter: parent.verticalCenter }
                Icon { visible: root.pinned && root.unread === 0; name: "pin"; size: Style.px(15); color: Theme.textDim; anchors.verticalCenter: parent.verticalCenter; rotation: 30 }
            }
        }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onClicked: (m) => {
            if (m.button === Qt.RightButton) root.menu(root, m.x, m.y)
            else Backend.openChat(root.cid)
        }
    }
}
