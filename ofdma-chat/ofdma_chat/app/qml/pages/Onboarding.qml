import QtQuick
import "../components"

// First start: name, colour and a few words, over a moving mesh.
Rectangle {
    id: root
    color: Theme.bg
    property int colorIx: Math.floor(Math.random() * 10)
    Wallpaper { anchors.fill: parent; kind: "stars" }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Style.alpha(Theme.accent, 0.18) }
            GradientStop { position: 1; color: Style.alpha(Theme.accent2, 0.05) }
        }
    }
    MouseArea { anchors.fill: parent }  // keeps clicks away from the app behind

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(Style.px(440), parent.width - 40)
        height: col.implicitHeight + 56
        radius: Style.radius + 10
        color: Style.alpha(Theme.surface, 0.94)
        border.color: Style.alpha(Theme.accent, 0.3)
        scale: 0.9
        opacity: 0
        Component.onCompleted: intro.start()
        ParallelAnimation {
            id: intro
            NumberAnimation { target: card; property: "opacity"; to: 1; duration: Style.dur(400) }
            NumberAnimation { target: card; property: "scale"; to: 1; duration: Style.dur(500); easing.type: Easing.OutBack }
        }
        Column {
            id: col
            anchors.centerIn: parent
            width: parent.width - 56
            spacing: Style.sp(14)
            Item {
                width: parent.width
                height: Style.px(120)
                Avatar {
                    anchors.centerIn: parent
                    size: Style.px(96)
                    initials: nameField.text.trim() !== "" ? nameField.text.trim().split(" ").map(function (x) { return x[0] }).join("").substring(0, 2).toUpperCase() : "📡"
                    colorIndex: root.colorIx
                    ring: true
                }
            }
            Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "Welcome to OFDMA Chat"; size: 22; font.weight: Font.Bold }
            Label2 {
                width: parent.width; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter; dim: true; size: 13.5
                text: Backend.me.demo ? "This is the demo: four bot stations share a pretend mesh with you." : "Your radio is station " + Backend.me.station + ". Tell the others who you are."
            }
            Field { id: nameField; width: parent.width; placeholderText: "Your name"; icon: "user"; maximumLength: 40; focus: true; onAccepted: go.clicked() }
            Field { id: aboutField; width: parent.width; placeholderText: "A few words about you (optional)"; icon: "edit"; maximumLength: 140; onAccepted: go.clicked() }
            Flow {
                width: parent.width
                spacing: 8
                Repeater {
                    model: 10
                    Rectangle {
                        width: Style.px(30); height: width; radius: width / 2
                        gradient: Gradient { GradientStop { position: 0; color: Style.c1(index) } GradientStop { position: 1; color: Style.c2(index) } }
                        border.width: root.colorIx === index ? 3 : 0
                        border.color: Theme.text
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.colorIx = index }
                    }
                }
            }
            AppButton {
                id: go
                width: parent.width
                text: "Start chatting"
                icon: "forward-arrow"
                enabled2: nameField.text.trim() !== ""
                onClicked: if (enabled2) { Backend.finishSetup(nameField.text, aboutField.text, root.colorIx); Backend.effect("confetti") }
            }
        }
    }
}
