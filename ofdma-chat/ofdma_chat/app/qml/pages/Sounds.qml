import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Notifications and sounds"

    SectionTitle { text: "Notifications" }
    SettingRow { icon: "bell"; tint: "#f59e0b"; text: "Banners in the app"; sub: "A card for messages in other chats"; Toggle { checked: Prefs.banners; onToggled: (on) => Prefs.banners = on } }
    SettingRow { icon: "info"; tint: "#3b82f6"; text: "System notifications"; sub: "While the window is in the background"; Toggle { checked: Prefs.desktopNotify; onToggled: (on) => Prefs.desktopNotify = on } }
    SettingRow { icon: "eye"; tint: "#10b981"; text: "Show message text"; sub: "Off shows only who wrote"; Toggle { checked: Prefs.notifyPreview; onToggled: (on) => Prefs.notifyPreview = on } }

    SectionTitle { text: "Sound pack" }
    Grid {
        width: parent.width
        columns: 3
        spacing: 10
        Repeater {
            model: Themes.soundPacks()
            Rectangle {
                width: (parent.width - 20) / 3
                height: Style.px(74)
                radius: Style.radius
                color: Theme.sounds === modelData ? Style.alpha(Theme.accent, 0.18) : Theme.surface2
                border.width: Theme.sounds === modelData ? 2 : 1
                border.color: Theme.sounds === modelData ? Theme.accent : Style.alpha(Theme.text, 0.06)
                Column {
                    anchors.centerIn: parent
                    spacing: 6
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; name: modelData === "Off" ? "volume-off" : "volume"; size: Style.px(22); color: Theme.sounds === modelData ? Theme.accent : Theme.textDim }
                    Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: modelData; size: 13.5; font.weight: Font.DemiBold }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { Themes.set("sounds", modelData); Backend.play("receive") }
                }
            }
        }
    }
    SettingRow { text: "Volume"; value: Math.round(Theme.volume * 100) + "%"; SliderX { width: Style.px(160); from: 0; to: 1; value: Theme.volume; onMoved: Themes.set("volume", value); onPressedChanged: if (!pressed) Backend.play("notify") } }
    Label2 { text: "Try them"; size: 12; dim: true }
    Flow {
        width: parent.width
        spacing: 6
        Repeater {
            model: [["send", "Send"], ["receive", "Receive"], ["notify", "Notify"], ["react", "React"], ["online", "Online"], ["error", "Error"], ["win", "Win"], ["dice", "Dice"]]
            Chip { text: modelData[1]; icon: "play"; onClicked: Backend.play(modelData[0]) }
        }
    }
}
