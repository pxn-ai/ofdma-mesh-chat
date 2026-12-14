import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Contact"
    property string iid: ""
    property var c: Backend.contactInfo(iid)
    Timer { interval: 1000; running: true; repeat: true; onTriggered: page.c = Backend.contactInfo(page.iid) }
    readonly property string direct: {
        var a = Number(Backend.me.iid), b = Number(page.iid)
        return "d:" + Math.min(a, b) + ":" + Math.max(a, b)
    }
    property var media: Backend.sharedMedia(direct)

    Column {
        width: parent.width
        spacing: 8
        Avatar {
            anchors.horizontalCenter: parent.horizontalCenter
            size: Style.px(116)
            initials: page.c.initials || "?"
            colorIndex: page.c.color || 0
            source: page.c.avatar || ""
            online: !!page.c.online
            showOnline: !page.c.isMe
            dotBorder: Theme.surface
            ring: !!page.c.online && !page.c.isMe
        }
        Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: page.c.name || ""; size: 22; font.weight: Font.Bold }
        Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: page.c.lastSeen || ""; size: 13; color: page.c.online ? Theme.accent : Theme.textDim }
    }
    Label2 { visible: (page.c.about || "") !== ""; width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: page.c.about || "" }
    Row {
        visible: !page.c.isMe
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 10
        AppButton { text: "Message"; icon: "chat"; onClicked: { Backend.openDirect(page.iid); page.sheet.close() } }
        AppButton {
            kind: "secondary"; text: "Call"; icon: "phone"
            enabled2: !!page.c.online
            onClicked: { Backend.openDirect(page.iid); Backend.startCall(page.direct); page.sheet.close() }
        }
        AppButton { kind: "secondary"; text: "Game"; icon: "game"; onClicked: Backend.toast("The Game Hub arrives in the next step") }
    }

    SectionTitle { text: "Radio link"; visible: !page.c.isMe }
    Card {
        visible: !page.c.isMe
        Row {
            width: parent.width
            spacing: 16
            Column {
                Label2 { text: page.c.online && page.c.sinr > -99 ? Math.round(page.c.sinr) + " dB" : "—"; size: 28; font.weight: Font.Bold; color: Style.qualityColor(Style.sinrQuality(page.c.sinr)) }
                Label2 { text: "SINR"; dim: true; size: 12 }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Label2 { text: "Receive: " + (page.c.mcsText || "—"); size: 13 }
                Label2 { text: "Send: " + (page.c.mcsOutText || "—"); size: 13 }
                Label2 { text: page.c.station >= 0 ? "Station " + page.c.station : "Station unknown"; size: 12; dim: true }
            }
            Item { width: 1; height: 1 }
            SignalBars { size: Style.px(30); quality: page.c.online ? Style.sinrQuality(page.c.sinr) : 0; anchors.verticalCenter: parent.verticalCenter }
        }
        Sparkline {
            width: parent.width
            height: Style.px(56)
            values: page.c.history || []
            color: Style.qualityColor(Style.sinrQuality(page.c.sinr))
        }
        Label2 { text: "Last two minutes"; size: 11; dim: true }
    }

    SectionTitle { text: "Groups in common"; visible: page.c.groups && page.c.groups.length > 0 }
    Repeater {
        model: page.c.groups || []
        SettingRow {
            text: modelData.title
            sub: modelData.members + " members"
            chevron: true
            onClicked: { Backend.openChat(modelData.id); page.sheet.close() }
            Avatar { size: Style.px(30); initials: modelData.initials; colorIndex: modelData.color; source: modelData.avatar }
        }
    }

    SectionTitle { text: "Shared media"; visible: page.media.length > 0 }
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
                Icon { anchors.centerIn: parent; visible: modelData.kind !== "image"; name: modelData.kind === "voice" ? "mic" : "file"; color: Theme.accent; size: Style.px(24) }
            }
        }
    }
}
