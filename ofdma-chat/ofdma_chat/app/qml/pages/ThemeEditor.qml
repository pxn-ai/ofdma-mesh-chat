import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Edit theme"
    readonly property var colorTokens: Themes.tokens().filter(function (t) { return t.kind === "color" })
    readonly property bool builtin: ["Midnight", "Daylight", "Aurora", "Sunset", "Ocean", "Terminal", "Rose", "Mono"].indexOf(Theme.name) >= 0

    // live preview
    Rectangle {
        width: parent.width
        height: Style.px(170)
        radius: Style.radius
        clip: true
        color: Theme.bg
        border.color: Theme.divider
        Wallpaper { anchors.fill: parent; layer.enabled: true }
        Column {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 8
            Rectangle {
                width: Math.min(parent.width * 0.7, inT.implicitWidth + 24); height: inT.implicitHeight + 16; radius: Theme.bubbleRadius
                color: Theme.bubbleIn
                Label2 { id: inT; anchors.centerIn: parent; text: "How is the link today? 📡"; color: Theme.bubbleInText }
            }
            Rectangle {
                anchors.right: parent.right
                width: Math.min(parent.width * 0.7, outT.implicitWidth + 24); height: outT.implicitHeight + 16; radius: Theme.bubbleRadius
                gradient: Gradient { GradientStop { position: 0; color: Theme.bubbleOut } GradientStop { position: 1; color: Theme.bubbleOut2 } }
                Label2 { id: outT; anchors.centerIn: parent; text: "256-QAM all the way 🚀"; color: Theme.bubbleOutText }
            }
            Row {
                spacing: 8
                AppButton { text: "Accent"; height: Style.px(32) }
                Chip { text: "Chip"; checked: true }
                Badge { count: 3 }
            }
        }
    }

    Row {
        width: parent.width
        spacing: 8
        Field { id: newName; width: parent.width - saveBtn.width - 8; placeholderText: "Name for this theme"; text: page.builtin ? "" : Theme.name.replace(" (mine)", "") }
        AppButton { id: saveBtn; text: "Save"; icon: "check"; enabled2: newName.text.trim() !== ""; onClicked: { if (Themes.saveAs(newName.text)) Backend.toast("Theme saved"); else Backend.toast("Pick another name") } }
    }
    AppButton {
        visible: !page.builtin && Themes.names().indexOf(Theme.name) >= 8
        kind: "danger"; icon: "trash"; text: "Delete this theme"
        onClicked: { var n = Theme.name; Themes.apply("Midnight"); Themes.remove(n) }
    }

    SectionTitle { text: "Colours" }
    Repeater {
        model: page.colorTokens
        SettingRow {
            text: modelData.label
            Rectangle {
                width: Style.px(54); height: Style.px(30); radius: 8
                color: Theme[modelData.key]
                border.color: Style.alpha(Theme.text, 0.25)
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        picker.key = modelData.key
                        picker.load(Theme[modelData.key])
                        var p = mapToItem(page, 0, height)
                        picker.x = Math.max(8, Math.min(page.width - picker.width - 8, p.x - picker.width + width))
                        picker.y = Math.min(page.height - picker.height - 8, p.y + 6)
                        picker.open()
                    }
                }
            }
        }
    }
    SectionTitle { text: "Font" }
    Flow {
        width: parent.width
        spacing: 6
        Repeater {
            model: ["", "Inter", "Helvetica Neue", "Avenir Next", "SF Pro Rounded", "Menlo", "Georgia", "DejaVu Sans", "JetBrains Mono"].filter(function (f) { return f === "" || Qt.fontFamilies().indexOf(f) >= 0 })
            Chip {
                text: modelData === "" ? "System" : modelData
                checked: (Theme.fontFamily || "") === modelData
                onClicked: Themes.set("fontFamily", modelData)
            }
        }
    }
    SettingRow { text: "Dark theme (affects contrast of some parts)"; Toggle { checked: Theme.dark; onToggled: (on) => Themes.set("dark", on) } }

    ColorPicker {
        id: picker
        parent: page
        property string key: ""
        onPicked: (c) => Themes.set(key, String(c).substring(0, 7))
    }
}
