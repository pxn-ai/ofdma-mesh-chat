import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Settings"

    Rectangle {
        width: parent.width
        height: Style.px(96)
        radius: Style.radius + 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Style.alpha(Theme.accent, 0.22) }
            GradientStop { position: 1; color: Style.alpha(Theme.accent2, 0.12) }
        }
        border.color: Style.alpha(Theme.accent, 0.25)
        Avatar {
            id: av
            x: 16
            anchors.verticalCenter: parent.verticalCenter
            size: Style.px(62)
            initials: Backend.me.initials || "?"
            colorIndex: Backend.me.color || 0
            source: Backend.me.avatar || ""
            online: Backend.me.connected
            showOnline: true
            dotBorder: Theme.surface2
        }
        Column {
            anchors.left: av.right; anchors.leftMargin: 16
            anchors.right: parent.right; anchors.rightMargin: 40
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Label2 { width: parent.width; text: Backend.me.name || ""; size: 18; font.weight: Font.Bold }
            Label2 { width: parent.width; text: Backend.me.about || "Add a few words about you"; dim: true; size: 13 }
            Label2 { text: Backend.me.station >= 0 ? "Station " + Backend.me.station + (Backend.me.demo ? " · demo" : "") : "No radio yet"; size: 12; color: Theme.accent }
        }
        Icon { anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter; name: "chevron-right"; color: Theme.textDim; size: 20 }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.sheet.push(Qt.resolvedUrl("Profile.qml")) }
    }

    SectionTitle { text: "Look and feel" }
    SettingRow { icon: "palette"; tint: "#8b5cf6"; text: "Appearance"; sub: "Theme " + Theme.name + ", wallpaper, text size, animations"; chevron: true; onClicked: page.sheet.push(Qt.resolvedUrl("Appearance.qml")) }
    SettingRow { icon: "volume"; tint: "#f59e0b"; text: "Notifications and sounds"; sub: (Theme.sounds === "Off" ? "Sounds off" : Theme.sounds + " sounds") + ", banners, previews"; chevron: true; onClicked: page.sheet.push(Qt.resolvedUrl("Sounds.qml")) }
    SettingRow { icon: "chat"; tint: "#10b981"; text: "Chats"; sub: "Enter to send, downloads, clock, typing"; chevron: true; onClicked: page.sheet.push(Qt.resolvedUrl("ChatSettings.qml")) }

    SectionTitle { text: "Radio" }
    SettingRow {
        icon: "mesh"; tint: "#06b6d4"; text: "Network"
        sub: Backend.network.connected ? "Station " + Backend.network.station + " · " + (Backend.network.halfDuplex ? "half duplex" : "full duplex") : "Not connected to a radio"
        chevron: true
        onClicked: page.sheet.push(Qt.resolvedUrl("Network.qml"))
    }
    SettingRow { icon: "game"; tint: "#ec4899"; text: "Game Hub"; sub: "Ludo and Arena battle, live matches and replays"; chevron: true; onClicked: page.sheet.push(Qt.resolvedUrl("GameHub.qml")) }

    SectionTitle { text: "About" }
    SettingRow { icon: "info"; tint: "#64748b"; text: "OFDMA Chat"; sub: "Chat and games over your own 2.45 GHz OFDMA mesh of ANTSDR E200 radios. Version 0.2"; }
}
