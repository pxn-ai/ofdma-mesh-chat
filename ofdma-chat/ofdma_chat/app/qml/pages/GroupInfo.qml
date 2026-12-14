import QtQuick
import QtQuick.Controls.Basic
import "../components"

SheetPage {
    id: page
    title: "Group"
    property string cid: Backend.current
    readonly property var h: Backend.header
    property bool editing: false
    property var media: Backend.sharedMedia(cid)
    Component.onCompleted: Backend.showMembers(cid)
    headerExtra: [ IconButton { icon: "edit"; tip: "Edit"; visible: page.h.canSend; checked: page.editing; onClicked: page.editing = !page.editing } ]

    Column {
        width: parent.width
        spacing: 8
        Avatar {
            anchors.horizontalCenter: parent.horizontalCenter
            size: Style.px(110)
            initials: page.h.initials || "?"
            colorIndex: page.h.color || 0
            source: page.h.avatar || ""
        }
        Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: page.h.title || ""; size: 21; font.weight: Font.Bold; width: Math.min(implicitWidth, parent.width) }
        Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "Group · " + page.h.members + " members"; dim: true; size: 13 }
    }
    Label2 { visible: !page.editing && (page.h.about || "") !== ""; width: parent.width; wrapMode: Text.WordWrap; text: page.h.about || ""; horizontalAlignment: Text.AlignHCenter }

    Column {
        visible: page.editing
        width: parent.width
        spacing: 8
        Field { id: ename; width: parent.width; text: page.h.title || ""; placeholderText: "Group name"; icon: "users" }
        Field { id: eicon; width: parent.width; text: page.h.initials || ""; placeholderText: "Emoji"; icon: "smile"; maximumLength: 4 }
        Field { id: eabout; width: parent.width; text: page.h.about || ""; placeholderText: "Description"; icon: "edit" }
        AppButton { text: "Save"; icon: "check"; onClicked: { Backend.groupInfo(page.cid, ename.text.trim(), eicon.text.trim(), eabout.text.trim()); page.editing = false } }
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 12
        Repeater {
            model: [
                { icon: page.h.muted ? "bell" : "bell-off", text: page.h.muted ? "Unmute" : "Mute", act: "mute" },
                { icon: "user-plus", text: "Add", act: "add" },
                { icon: "pin", text: page.h.pinnedChat ? "Unpin" : "Pin", act: "pin" },
                { icon: "leave", text: "Leave", act: "leave" }
            ]
            Rectangle {
                width: Style.px(76); height: Style.px(64); radius: Style.radius
                color: Theme.surface2
                visible: modelData.act !== "add" || page.h.isAdmin
                opacity: page.h.canSend || modelData.act === "mute" || modelData.act === "pin" ? 1 : 0.4
                Column {
                    anchors.centerIn: parent
                    spacing: 4
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; name: modelData.icon; size: Style.px(22); color: modelData.act === "leave" ? Theme.danger : Theme.accent }
                    Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: modelData.text; size: 12; color: modelData.act === "leave" ? Theme.danger : Theme.text }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (modelData.act === "mute") Backend.chatSetting(page.cid, "muted", !page.h.muted)
                        else if (modelData.act === "pin") Backend.chatSetting(page.cid, "pinned", !page.h.pinnedChat)
                        else if (modelData.act === "add" && page.h.canSend) page.sheet.push(Qt.resolvedUrl("NewGroup.qml"), { addTo: page.cid })
                        else if (modelData.act === "leave" && page.h.canSend) leave.open()
                    }
                }
            }
        }
    }

    SectionTitle { text: "Shared media" ; visible: page.media.length > 0 }
    Grid {
        visible: page.media.length > 0
        width: parent.width
        columns: 4
        spacing: 4
        Repeater {
            model: page.media.slice(0, 12)
            Rectangle {
                width: (parent.width - 12) / 4; height: width; radius: 8
                color: Theme.surface2
                RoundImage { anchors.fill: parent; radius: 8; visible: modelData.kind === "image"; source: modelData.kind === "image" ? (modelData.url || modelData.thumb || "") : ""; blur: modelData.url ? 0 : 0.8 }
                Column {
                    anchors.centerIn: parent; visible: modelData.kind !== "image"; spacing: 2
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; name: modelData.kind === "voice" ? "mic" : "file"; color: Theme.accent; size: Style.px(22) }
                    Label2 { width: parent.parent.width - 8; horizontalAlignment: Text.AlignHCenter; text: modelData.name; size: 10; dim: true; elide: Text.ElideMiddle }
                }
            }
        }
    }

    SectionTitle { text: page.h.members + " members" }
    Repeater {
        model: Backend.memberModel
        Item {
            required property string iid
            required property string name
            required property string about
            required property string initials
            required property int color
            required property string avatar
            required property bool online
            required property string lastSeen
            required property bool isMe
            required property bool admin
            required property int quality
            width: parent.width
            height: Style.px(56)
            Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 10; color: mma.containsMouse ? Style.alpha(Theme.text, 0.05) : "transparent" }
            Avatar { id: mav; anchors.verticalCenter: parent.verticalCenter; size: Style.px(42); initials: parent.initials; colorIndex: parent.color; source: parent.avatar; online: parent.online && !parent.isMe; showOnline: !parent.isMe; dotBorder: Theme.surface }
            Column {
                anchors.left: mav.right; anchors.leftMargin: 12
                anchors.right: badges.left; anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                Label2 { width: parent.width; text: parent.parent.isMe ? "You" : parent.parent.name; font.weight: Font.DemiBold }
                Label2 { width: parent.width; text: parent.parent.isMe ? (Backend.me.about || "") : (parent.parent.online ? (parent.parent.about || "online") : parent.parent.lastSeen); dim: true; size: 12.5 }
            }
            Row {
                id: badges
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Rectangle {
                    visible: parent.parent.admin
                    height: Style.px(20); width: at.implicitWidth + 12; radius: height / 2
                    color: Style.alpha(Theme.accent, 0.18)
                    Label2 { id: at; anchors.centerIn: parent; text: "admin"; size: 11; color: Theme.accent; font.weight: Font.DemiBold }
                }
                SignalBars { visible: Prefs.linkBadges && !parent.parent.isMe && parent.parent.online; size: Style.px(14); quality: parent.parent.quality; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea {
                id: mma
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: Qt.PointingHandCursor
                onClicked: (m) => {
                    if (parent.isMe) return
                    if (m.button === Qt.RightButton || page.h.isAdmin) { memberMenu.who = parent; memberMenu.popup() }
                    else page.sheet.push(Qt.resolvedUrl("ContactInfo.qml"), { iid: parent.iid })
                }
            }
        }
    }

    AppMenu {
        id: memberMenu
        property var who: null
        AppMenuItem { text: "Info"; iconName: "info"; onTriggered: page.sheet.push(Qt.resolvedUrl("ContactInfo.qml"), { iid: memberMenu.who.iid }) }
        AppMenuItem { text: "Message"; iconName: "chat"; onTriggered: { Backend.openDirect(memberMenu.who.iid); page.sheet.close() } }
        AppMenuItem { visible: page.h.isAdmin; height: visible ? implicitHeight : 0; text: memberMenu.who && memberMenu.who.admin ? "Dismiss as admin" : "Make admin"; iconName: "shield"; onTriggered: Backend.groupAdmin(page.cid, memberMenu.who.iid, !memberMenu.who.admin) }
        AppMenuItem { visible: page.h.isAdmin; height: visible ? implicitHeight : 0; text: "Remove from group"; iconName: "trash"; danger: true; onTriggered: Backend.groupRemove(page.cid, memberMenu.who.iid) }
    }
    Modal {
        id: leave
        parent: Overlay.overlay
        title: "Leave " + (page.h.title || "the group") + "?"
        Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; text: "You stop getting its messages. Someone in the group can add you again." }
        footer: [
            AppButton { kind: "secondary"; text: "Stay"; onClicked: leave.close() },
            AppButton { kind: "danger"; text: "Leave"; icon: "leave"; onClicked: { Backend.groupLeave(page.cid); leave.close(); page.sheet.close() } }
        ]
    }
}
