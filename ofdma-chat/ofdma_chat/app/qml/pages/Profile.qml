import QtQuick
import QtQuick.Dialogs
import "../components"

SheetPage {
    id: page
    title: "Profile"
    property int color: Backend.me.color || 0

    Item {
        width: parent.width
        height: Style.px(150)
        Avatar {
            id: big
            anchors.centerIn: parent
            size: Style.px(120)
            initials: Backend.me.initials || "?"
            colorIndex: page.color
            source: Backend.me.avatar || ""
        }
        Rectangle {
            anchors.right: big.right
            anchors.bottom: big.bottom
            width: Style.px(38); height: width; radius: width / 2
            gradient: Gradient { GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } }
            border.color: Theme.surface; border.width: 3
            Icon { anchors.centerIn: parent; name: "camera"; size: parent.width * 0.5; color: Theme.onAccent }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pick.open() }
        }
    }
    AppButton { anchors.horizontalCenter: parent.horizontalCenter; visible: (Backend.me.avatar || "") !== ""; kind: "ghost"; text: "Remove photo"; icon: "trash"; onClicked: Backend.clearAvatar() }
    FileDialog {
        id: pick
        title: "Choose a profile picture"
        nameFilters: ["Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.heic)"]
        onAccepted: Backend.setAvatar(String(selectedFile))
    }

    Label2 { text: "Name"; size: 12; dim: true }
    Field { id: name; width: parent.width; text: Backend.me.name || ""; maximumLength: 40; icon: "user" }
    Label2 { text: "About"; size: 12; dim: true }
    Field { id: about; width: parent.width; text: Backend.me.about || ""; maximumLength: 140; placeholderText: "A few words about you"; icon: "edit" }
    Label2 { text: "Colour"; size: 12; dim: true }
    Flow {
        width: parent.width
        spacing: 10
        Repeater {
            model: Style.palette.length
            Rectangle {
                width: Style.px(36); height: width; radius: width / 2
                gradient: Gradient { GradientStop { position: 0; color: Style.c1(index) } GradientStop { position: 1; color: Style.c2(index) } }
                border.width: page.color === index ? 3 : 0
                border.color: Theme.text
                scale: page.color === index ? 1.12 : 1
                Behavior on scale { NumberAnimation { duration: Style.dur(150); easing.type: Easing.OutBack } }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.color = index }
            }
        }
    }
    AppButton {
        width: parent.width
        text: "Save"
        icon: "check"
        enabled2: name.text.trim() !== ""
        onClicked: { Backend.setProfile(name.text, about.text, page.color); Backend.toast("Profile saved"); page.sheet.back() }
    }
    Card {
        Label2 { text: "Install id " + (Backend.stats().iid || ""); size: 12; dim: true }
        Label2 { width: parent.width; wrapMode: Text.WordWrap; text: "Your name, colour, picture and about text are shared with every station of the mesh."; size: 12; dim: true }
    }
}
