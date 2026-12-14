import QtQuick
import "../components"

// New group in two steps (members, then name and picture); also adds members to a group.
SheetPage {
    id: page
    property string addTo: ""          // set: add members to this group instead
    property int step: 0
    property string icon: "📻"
    title: addTo !== "" ? "Add members" : (step === 0 ? "New group" : "Name the group")
    Component.onCompleted: Backend.clearSelection()
    Component.onDestruction: Backend.clearSelection()

    // ---------------------------------------------------------------- step 1
    Column {
        visible: page.step === 0
        width: parent.width
        spacing: Style.sp(12)
        Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 13; text: Backend.selectedCount === 0 ? "Pick the people to " + (page.addTo !== "" ? "add." : "chat with.") : Backend.selectedCount + " selected" }
        Repeater {
            model: Backend.contactModel
            Item {
                required property string iid
                required property string name
                required property string about
                required property string initials
                required property int color
                required property string avatar
                required property bool online
                required property string lastSeen
                required property bool selected
                required property int quality
                width: parent.width
                height: Style.px(58)
                Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 10; color: cma.containsMouse ? Style.alpha(Theme.text, 0.05) : "transparent" }
                Avatar { id: cav; anchors.verticalCenter: parent.verticalCenter; size: Style.px(44); initials: parent.initials; colorIndex: parent.color; source: parent.avatar; online: parent.online; showOnline: true; dotBorder: Theme.surface }
                Column {
                    anchors.left: cav.right; anchors.leftMargin: 12
                    anchors.right: check.left; anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 { width: parent.width; text: parent.parent.name; font.weight: Font.DemiBold }
                    Label2 { width: parent.width; text: parent.parent.online ? (parent.parent.about || "online") : parent.parent.lastSeen; dim: true; size: 12.5 }
                }
                Rectangle {
                    id: check
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: Style.px(24); height: width; radius: width / 2
                    color: parent.selected ? Theme.accent : "transparent"
                    border.width: 2
                    border.color: parent.selected ? Theme.accent : Style.alpha(Theme.text, 0.3)
                    Icon { anchors.centerIn: parent; visible: parent.parent.selected; name: "check"; size: parent.width * 0.75; color: Theme.onAccent }
                    scale: parent.selected ? 1.1 : 1
                    Behavior on scale { NumberAnimation { duration: Style.dur(160); easing.type: Easing.OutBack } }
                }
                MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Backend.toggleSelect(parent.iid) }
            }
        }
        Label2 { visible: Backend.contactModel.count === 0; text: "No other stations heard yet. Once a radio joins the mesh it shows up here."; width: parent.width; wrapMode: Text.WordWrap; dim: true }
        AppButton {
            width: parent.width
            text: page.addTo !== "" ? "Add " + Backend.selectedCount : "Next"
            icon: page.addTo !== "" ? "user-plus" : "forward-arrow"
            enabled2: Backend.selectedCount > 0
            onClicked: {
                if (page.addTo !== "") { Backend.groupAdd(page.addTo, Backend.selection()); Backend.clearSelection(); page.sheet.back() }
                else page.step = 1
            }
        }
    }

    // ---------------------------------------------------------------- step 2
    Column {
        visible: page.step === 1
        width: parent.width
        spacing: Style.sp(12)
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: Style.px(96); height: width; radius: width / 2
            gradient: Gradient { GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } }
            Text { anchors.centerIn: parent; text: page.icon; font.pixelSize: parent.width * 0.5 }
        }
        Flow {
            width: parent.width
            spacing: 4
            Repeater {
                model: ["📻", "📡", "🎲", "⚔️", "🚀", "🎮", "☕", "🔥", "🌙", "🎉", "🏆", "💡", "🛰️", "🧪", "🎧", "🍕"]
                Rectangle {
                    width: Style.px(40); height: width; radius: 10
                    color: page.icon === modelData ? Style.alpha(Theme.accent, 0.25) : (ima.containsMouse ? Style.alpha(Theme.text, 0.08) : "transparent")
                    Text { anchors.centerIn: parent; text: modelData; font.pixelSize: Style.px(22) }
                    MouseArea { id: ima; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: page.icon = modelData }
                }
            }
        }
        Field { id: gname; width: parent.width; placeholderText: "Group name"; icon: "users"; maximumLength: 60 }
        Field { id: gabout; width: parent.width; placeholderText: "What is it about? (optional)"; icon: "edit"; maximumLength: 200 }
        Label2 { text: Backend.selectedCount + " members and you"; dim: true; size: 12.5 }
        Row {
            spacing: 10
            AppButton { kind: "secondary"; text: "Back"; icon: "back"; onClicked: page.step = 0 }
            AppButton {
                text: "Create group"; icon: "check"
                enabled2: gname.text.trim() !== ""
                onClicked: { Backend.createGroup(gname.text, Backend.selection(), page.icon, gabout.text); Backend.clearSelection(); page.sheet.close() }
            }
        }
    }
}
