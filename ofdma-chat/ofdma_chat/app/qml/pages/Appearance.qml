import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Appearance"
    headerExtra: [ IconButton { icon: "sliders"; tip: "Edit colours"; onClicked: page.sheet.push(Qt.resolvedUrl("ThemeEditor.qml")) } ]
    property var names: Themes.names()
    Connections { target: Themes; function onNamesChanged() { page.names = Themes.names() } }

    SectionTitle { text: "Theme" }
    Grid {
        width: parent.width
        columns: 2
        spacing: 12
        Repeater {
            model: page.names
            Item {
                id: tc
                width: (parent.width - 12) / 2
                height: width * 0.72
                readonly property var t: Themes.preview(modelData)
                readonly property bool current: Theme.name === modelData || Theme.name === modelData + " (mine)"
                Rectangle {
                    anchors.fill: parent
                    radius: 14
                    color: tc.t.bg || "#000"
                    border.width: tc.current ? 2.5 : 1
                    border.color: tc.current ? Theme.accent : Style.alpha(Theme.text, 0.12)
                    clip: true
                    scale: tma.containsMouse ? 1.03 : 1
                    Behavior on scale { NumberAnimation { duration: Style.dur(150) } }
                    Rectangle { width: parent.width * 0.3; height: parent.height; color: tc.t.surface || "#111"; radius: 14 }
                    Rectangle { x: parent.width * 0.38; y: parent.height * 0.18; width: parent.width * 0.4; height: parent.height * 0.17; radius: 8; color: tc.t.bubbleIn || "#333" }
                    Rectangle {
                        x: parent.width * 0.52; y: parent.height * 0.42; width: parent.width * 0.42; height: parent.height * 0.17; radius: 8
                        gradient: Gradient { GradientStop { position: 0; color: tc.t.bubbleOut || "#55f" } GradientStop { position: 1; color: tc.t.bubbleOut2 || "#55f" } }
                    }
                    Rectangle { x: parent.width * 0.38; y: parent.height * 0.66; width: parent.width * 0.3; height: parent.height * 0.13; radius: 7; color: tc.t.bubbleIn || "#333" }
                    Repeater {
                        model: 3
                        Rectangle { x: parent.width * 0.05; y: parent.height * (0.16 + index * 0.22); width: parent.width * 0.2; height: parent.height * 0.12; radius: 5; color: Style.alpha(tc.t.text || "#fff", 0.12) }
                    }
                    Rectangle {
                        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                        height: Style.px(28)
                        color: Style.alpha("black", 0.35)
                        Label2 { anchors.verticalCenter: parent.verticalCenter; x: 10; text: modelData; color: "white"; size: 12.5; font.weight: Font.DemiBold }
                        Icon { visible: tc.current; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; name: "check"; size: 16; color: "white" }
                    }
                }
                MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Themes.apply(modelData) }
            }
        }
    }
    AppButton { width: parent.width; kind: "secondary"; icon: "sliders"; text: "Customize colours and fonts"; onClicked: page.sheet.push(Qt.resolvedUrl("ThemeEditor.qml")) }

    SectionTitle { text: "Wallpaper" }
    Grid {
        width: parent.width
        columns: 4
        spacing: 8
        Repeater {
            model: Themes.wallpapers()
            Item {
                width: (parent.width - 24) / 4
                height: width * 1.25
                Wallpaper { anchors.fill: parent; kind: modelData; layer.enabled: true; clip: true }
                Rectangle {
                    anchors.fill: parent; radius: 10; color: "transparent"
                    border.width: Theme.wallpaper === modelData ? 2.5 : 1
                    border.color: Theme.wallpaper === modelData ? Theme.accent : Style.alpha(Theme.text, 0.15)
                }
                Label2 { anchors.bottom: parent.bottom; anchors.bottomMargin: 4; anchors.horizontalCenter: parent.horizontalCenter; text: modelData; size: 11; color: Theme.text; style: Text.Outline; styleColor: Style.alpha(Theme.bg, 0.6) }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Themes.set("wallpaper", modelData) }
            }
        }
    }
    SettingRow { text: "Pattern strength"; SliderX { width: Style.px(170); from: 0; to: 1; value: Theme.wallOpacity; onMoved: Themes.set("wallOpacity", value) } }

    SectionTitle { text: "Text and bubbles" }
    SettingRow { text: "Text size"; value: Math.round(Theme.fontScale * 100) + "%"; SliderX { width: Style.px(150); from: 0.85; to: 1.35; stepSize: 0.05; value: Theme.fontScale; onMoved: Themes.set("fontScale", value) } }
    SettingRow { text: "Bubble roundness"; SliderX { width: Style.px(170); from: 2; to: 24; stepSize: 1; value: Theme.bubbleRadius; onMoved: Themes.set("bubbleRadius", value) } }
    SettingRow { text: "Corner roundness"; SliderX { width: Style.px(170); from: 2; to: 22; stepSize: 1; value: Theme.radius; onMoved: Themes.set("radius", value) } }
    SettingRow { text: "Spacing"; SliderX { width: Style.px(170); from: 0.85; to: 1.2; stepSize: 0.05; value: Theme.density; onMoved: Themes.set("density", value) } }
    SettingRow { text: "Bubble tails"; Toggle { checked: Theme.bubbleTail; onToggled: (on) => Themes.set("bubbleTail", on) } }
    SettingRow { text: "Bubble shadows"; Toggle { checked: Theme.bubbleShadow; onToggled: (on) => Themes.set("bubbleShadow", on) } }
    SettingRow { text: "Frosted glass bars"; Toggle { checked: Theme.glass; onToggled: (on) => Themes.set("glass", on) } }

    SectionTitle { text: "Motion" }
    Segmented {
        width: parent.width
        options: ["Off", "Calm", "Lively"]
        current: Style.anim
        onPicked: (i) => Themes.set("animation", i)
    }
    Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 12; text: "Lively adds celebrations (send 🎉, ❤️, 🔥, ⭐, 🎆 or 🚀 on its own), moving wallpapers and bouncier bubbles." }
}
