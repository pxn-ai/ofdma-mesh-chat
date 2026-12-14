import QtQuick
import "../components"
import OfdmaGames 1.0

// Games on the air: start one, join a lobby, watch a live match, see replays.
SheetPage {
    id: page
    title: "Game Hub"

    readonly property real colW: (width - 2 * Style.sp(18) - 12) / 2
    readonly property int liveCount: {
        var n = 0, m = Games.matches || []
        for (var i = 0; i < m.length; i++) if (m[i].state !== "ended") n++
        return n
    }

    // ------------------------------------------------------------ new match
    Row {
        width: parent.width
        spacing: 12
        Repeater {
            model: [
                { game: "ludo", name: "Ludo", sub: "2 to 4 players · house rules", c1: "#16a34a", c2: "#2563eb" },
                { game: "arena", name: "Arena battle", sub: "Up to 5 vehicles · live", c1: "#f97316", c2: "#db2777" }
            ]
            Item {
                id: tile
                width: page.colW
                height: Style.px(184)
                readonly property real lift: Style.px(6)
                // where the pointer is over the card, -1..1, for the tilt
                property real tx: gma.containsMouse ? (gma.mouseX / width - 0.5) * 2 : 0
                property real ty: gma.containsMouse ? (gma.mouseY / height - 0.5) * 2 : 0
                Behavior on tx { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } }
                Behavior on ty { NumberAnimation { duration: Style.dur(220); easing.type: Easing.OutCubic } }
                property real t: 0
                NumberAnimation on t { running: Style.anim > 0 && page.visible; from: 0; to: Math.PI * 2; duration: 5200; loops: Animation.Infinite }

                Shadow {
                    anchors.fill: face
                    anchors.topMargin: Style.px(4)
                    radius: face.radius
                    depth: gma.pressed ? 4 : (gma.containsMouse ? 18 : 12)
                    color: Qt.darker(modelData.c2, 2.6)
                    strength: Theme.dark ? 0.85 : 0.45
                    Behavior on depth { NumberAnimation { duration: Style.dur(200) } }
                }
                // the side of the slab, seen under the face
                Rectangle {
                    x: face.x; width: face.width
                    y: face.y + tile.lift; height: face.height
                    radius: face.radius
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Qt.darker(modelData.c1, 1.7) }
                        GradientStop { position: 1; color: Qt.darker(modelData.c2, 1.7) }
                    }
                    transform: faceTilt
                }
                Rectangle {
                    id: face
                    width: tile.width
                    height: tile.height - tile.lift
                    y: gma.pressed ? tile.lift - 2 : (gma.containsMouse ? -2 : 0)
                    Behavior on y { NumberAnimation { duration: Style.dur(140); easing.type: Easing.OutCubic } }
                    radius: Style.radius + 4
                    clip: true
                    antialiasing: true
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: modelData.c1 }
                        GradientStop { position: 1; color: modelData.c2 }
                    }
                    transform: Rotation {
                        id: faceTilt
                        origin.x: tile.width / 2; origin.y: tile.height / 2
                        axis { x: -tile.ty; y: tile.tx + 0.0001; z: 0 }
                        angle: (Math.abs(tile.tx) + Math.abs(tile.ty)) > 0.001 ? 7 * Math.min(1, Math.sqrt(tile.tx * tile.tx + tile.ty * tile.ty)) : 0
                    }

                    // soft light from the top, and a glare that follows the pointer
                    Rectangle {
                        anchors.fill: parent
                        radius: parent.radius
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.22) }
                            GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0.02) }
                            GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0.14) }
                        }
                    }
                    Rectangle {
                        width: parent.width * 1.1; height: width
                        radius: width / 2
                        x: parent.width * (0.5 + tile.tx * 0.35) - width / 2
                        y: parent.height * (0.2 + tile.ty * 0.35) - height / 2
                        opacity: gma.containsMouse ? 1 : 0.5
                        Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.0) }
                            GradientStop { position: 0.45; color: Qt.rgba(1, 1, 1, 0.10) }
                            GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0.0) }
                        }
                    }

                    // art: a 3D die over glowing pawns, floating
                    Item {
                        visible: modelData.game === "ludo"
                        x: tile.width - width - Style.px(14) - tile.tx * Style.px(8)
                        y: Style.px(10) + Math.sin(tile.t) * Style.px(4) - tile.ty * Style.px(6)
                        width: Style.px(108); height: width
                        Repeater {
                            model: ["#ef4444", "#22c55e", "#3b82f6", "#facc15"]
                            Item {
                                readonly property real a: tile.t + index * Math.PI / 2
                                x: parent.width / 2 + Math.cos(a) * Style.px(44) - width / 2
                                y: parent.height * 0.62 + Math.sin(a) * Style.px(14) - height / 2
                                z: Math.sin(a)
                                width: Style.px(16); height: Style.px(24)
                                scale: 0.85 + 0.2 * (Math.sin(a) + 1) / 2
                                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height - height / 2; width: parent.width * 1.2; height: width * 0.35; radius: height / 2; color: Qt.rgba(0, 0, 0, 0.22) }
                                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.42; width: parent.width; height: parent.height * 0.58; radius: width * 0.4
                                    gradient: Gradient { orientation: Gradient.Horizontal
                                        GradientStop { position: 0; color: Qt.lighter(modelData, 1.3) }
                                        GradientStop { position: 1; color: Qt.darker(modelData, 1.4) } } }
                                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: parent.width * 0.72; height: width; radius: width / 2
                                    gradient: Gradient {
                                        GradientStop { position: 0; color: Qt.lighter(modelData, 1.5) }
                                        GradientStop { position: 1; color: Qt.darker(modelData, 1.3) } }
                                    Rectangle { x: parent.width * 0.22; y: parent.height * 0.16; width: parent.width * 0.32; height: width; radius: width / 2; color: Qt.rgba(1, 1, 1, 0.7) } }
                            }
                        }
                        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.64; width: Style.px(50); height: Style.px(12); radius: height / 2; color: Qt.rgba(0, 0, 0, 0.25); z: 2 }
                        Dice3D {
                            z: 3
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: Style.px(2) - Math.abs(Math.sin(tile.t * 2)) * Style.px(6)
                            width: Style.px(62); height: width
                            value: 5
                            rx: Math.sin(tile.t) * 14 + tile.ty * 14
                            ry: Math.sin(tile.t * 0.5) * 30 + tile.tx * 20
                            rz: 0
                            tint: "#fbfbfd"
                            pipColor: "#1e293b"
                        }
                    }
                    // art: the shrinking zone and a vehicle, floating
                    Item {
                        visible: modelData.game === "arena"
                        x: tile.width - width - Style.px(14) - tile.tx * Style.px(8)
                        y: Style.px(12) + Math.sin(tile.t + 1) * Style.px(4) - tile.ty * Style.px(6)
                        width: Style.px(104); height: width
                        transform: Scale { origin.x: 52; origin.y: 52; yScale: 0.72 }
                        Rectangle { anchors.centerIn: parent; width: parent.width; height: width; radius: width / 2; color: "transparent"; border.color: Qt.rgba(1, 1, 1, 0.35); border.width: 2
                            scale: 0.92 + 0.08 * Math.sin(tile.t * 2) }
                        Rectangle { anchors.centerIn: parent; width: parent.width * 0.62; height: width; radius: width / 2; color: Qt.rgba(1, 1, 1, 0.12); border.color: Qt.rgba(1, 1, 1, 0.5); border.width: 2 }
                        Item {   // a vehicle seen from above, driving round the zone
                            readonly property real a: tile.t
                            x: parent.width / 2 + Math.cos(a) * parent.width * 0.31 - width / 2
                            y: parent.height / 2 + Math.sin(a) * parent.width * 0.31 - height / 2
                            width: Style.px(34); height: Style.px(26)
                            rotation: a * 57.2958 + 90
                            Rectangle { x: 3; y: 5; width: parent.width; height: parent.height; radius: Style.px(6); color: Qt.rgba(0, 0, 0, 0.3) }
                            Rectangle { y: 0; width: parent.width; height: Style.px(6); radius: 2; color: "#1f2937" }
                            Rectangle { y: parent.height - height; width: parent.width; height: Style.px(6); radius: 2; color: "#1f2937" }
                            Rectangle { y: Style.px(3); width: parent.width; height: parent.height - Style.px(6); radius: Style.px(5)
                                gradient: Gradient { GradientStop { position: 0; color: "white" } GradientStop { position: 1; color: "#cbd5e1" } } }
                            Rectangle { x: parent.width * 0.45; anchors.verticalCenter: parent.verticalCenter; width: Style.px(26); height: Style.px(5); radius: 2; color: "#7f1d1d" }
                            Rectangle { x: parent.width * 0.5 - width / 2; anchors.verticalCenter: parent.verticalCenter; width: Style.px(14); height: width; radius: width / 2; color: modelData.c2; border.color: "#7f1d1d"; border.width: 2 }
                        }
                    }

                    Icon { x: Style.px(16); y: Style.px(16); name: modelData.game === "arena" ? "sword" : "dice"; size: Style.px(26); color: "white" }
                    Column {
                        x: Style.px(16)
                        width: tile.width - 2 * Style.px(16)
                        anchors.bottom: parent.bottom; anchors.bottomMargin: Style.px(14)
                        spacing: Style.px(2)
                        Label2 { text: modelData.name; size: 19; font.weight: Font.Bold; color: "white"; style: Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.25) }
                        Label2 { text: modelData.sub; size: 12.5; color: "white"; opacity: 0.88 }
                        Item { width: 1; height: Style.px(8) }
                        Item {
                            height: Style.px(32); width: nm.implicitWidth + Style.px(30)
                            Rectangle { y: 3; width: parent.width; height: parent.height - 2; radius: height / 2; color: Qt.rgba(0, 0, 0, 0.22) }
                            Rectangle {
                                width: parent.width; height: parent.height - 2
                                y: gma.pressed ? 2 : 0
                                radius: height / 2
                                color: Qt.rgba(1, 1, 1, gma.containsMouse ? 0.34 : 0.24)
                                border.color: Qt.rgba(1, 1, 1, 0.45)
                                Rectangle { x: 2; y: 1; width: parent.width - 4; height: parent.height / 2; radius: height; color: Qt.rgba(1, 1, 1, 0.14) }
                                Row {
                                    id: nm
                                    anchors.centerIn: parent
                                    spacing: 6
                                    Icon { name: "plus"; size: Style.px(15); color: "white"; anchors.verticalCenter: parent.verticalCenter }
                                    Label2 { text: "New match"; size: 13; color: "white"; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                                }
                            }
                        }
                    }
                }
                MouseArea { id: gma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { Games.newMatch(modelData.game, ""); page.sheet.close() } }
            }
        }
    }

    // ------------------------------------------------------------ on the air
    Row {
        spacing: 8
        SectionTitle { text: "On the air"; anchors.verticalCenter: parent.verticalCenter }
        Rectangle {
            visible: page.liveCount > 0
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: Style.sp(3)
            height: Style.px(18); width: lc.implicitWidth + 12; radius: height / 2
            color: Style.alpha(Theme.accent, 0.18)
            Label2 { id: lc; anchors.centerIn: parent; text: page.liveCount; size: 11; color: Theme.accent; font.bold: true }
        }
    }
    Repeater {
        model: Games.matches
        Rectangle {
            id: mc
            width: parent.width
            height: Style.px(76)
            radius: Style.radius
            color: mhover.containsMouse ? Style.mix(Theme.surface2, Theme.text, 0.03) : Theme.surface2
            border.color: modelData.state === "playing" ? Style.alpha("#ef4444", 0.35) : Style.alpha(Theme.text, 0.06)
            readonly property bool arena: modelData.game === "arena"
            MouseArea { id: mhover; anchors.fill: parent; hoverEnabled: true }
            Rectangle {
                id: gicon
                x: Style.px(14)
                anchors.verticalCenter: parent.verticalCenter
                width: Style.px(46); height: width; radius: Style.px(14)
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: mc.arena ? "#f97316" : "#16a34a" }
                    GradientStop { position: 1; color: mc.arena ? "#db2777" : "#2563eb" }
                }
                Icon { anchors.centerIn: parent; name: mc.arena ? "sword" : "dice"; size: parent.width * 0.5; color: "white" }
            }
            Column {
                anchors.left: gicon.right; anchors.leftMargin: Style.px(12)
                anchors.right: acts.left; anchors.rightMargin: Style.px(10)
                anchors.verticalCenter: parent.verticalCenter
                spacing: Style.px(4)
                Label2 { width: parent.width; text: modelData.title + (modelData.mine ? "" : " · " + modelData.hostName); font.weight: Font.DemiBold; size: 14.5; elide: Text.ElideRight }
                Row {
                    spacing: 8
                    Rectangle {
                        visible: modelData.state === "playing"
                        anchors.verticalCenter: parent.verticalCenter
                        height: Style.px(18); width: lv.implicitWidth + Style.px(20); radius: height / 2
                        color: Style.alpha("#ef4444", 0.16)
                        Rectangle {
                            x: Style.px(7); anchors.verticalCenter: parent.verticalCenter
                            width: Style.px(6); height: width; radius: width / 2; color: "#ef4444"
                            SequentialAnimation on opacity {
                                running: Style.anim > 0; loops: Animation.Infinite
                                NumberAnimation { to: 0.25; duration: 700 }
                                NumberAnimation { to: 1; duration: 700 }
                            }
                        }
                        Label2 { id: lv; x: Style.px(16); anchors.verticalCenter: parent.verticalCenter; text: "LIVE"; size: 10; color: "#f87171"; font.bold: true; font.letterSpacing: 0.6 }
                    }
                    // seats: filled and free
                    Row {
                        visible: modelData.state === "lobby"
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Repeater {
                            model: modelData.total || 0
                            Rectangle { width: Style.px(8); height: width; radius: width / 2; color: index < modelData.filled ? Theme.accent : Style.alpha(Theme.text, 0.18) }
                        }
                    }
                    Label2 { text: modelData.status; size: 12.5; dim: true; anchors.verticalCenter: parent.verticalCenter }
                }
            }
            Row {
                id: acts
                anchors.right: parent.right; anchors.rightMargin: Style.px(14)
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                AppButton { visible: modelData.open && !modelData.inside; text: "Join"; implicitHeight: Style.px(32); onClicked: { Games.fromCard(modelData.id, true); page.sheet.close() } }
                AppButton { visible: modelData.state !== "ended" || modelData.inside; text: modelData.inside ? "Open" : "Watch"; icon: modelData.inside ? "" : "eye"; kind: "secondary"; implicitHeight: Style.px(32); onClicked: { Games.watch(modelData.id); page.sheet.close() } }
            }
        }
    }
    Rectangle {
        visible: Games.matches.length === 0
        width: parent.width
        height: emptyCol.implicitHeight + Style.px(36)
        radius: Style.radius
        color: "transparent"
        border.color: Style.alpha(Theme.text, 0.12)
        border.width: 1
        Column {
            id: emptyCol
            anchors.centerIn: parent
            width: parent.width - Style.px(40)
            spacing: Style.px(8)
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Style.px(48); height: width; radius: width / 2
                color: Style.alpha(Theme.accent, 0.14)
                Icon { anchors.centerIn: parent; name: "antenna"; size: Style.px(24); color: Theme.accent }
            }
            Label2 { anchors.horizontalCenter: parent.horizontalCenter; text: "Nothing on the air yet"; size: 15; font.weight: Font.DemiBold }
            Label2 { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; dim: true; size: 13
                text: "Start a match above, or invite people from any chat with the paper clip, then Play Ludo or Arena battle." }
        }
    }

    // ------------------------------------------------------------ replays
    SectionTitle { text: "Replays"; visible: Games.replays.length > 0 }
    Flow {
        visible: Games.replays.length > 0
        width: parent.width
        spacing: 12
        Repeater {
            model: Games.replays
            Rectangle {
                width: page.colW
                height: Style.px(60)
                radius: Style.radius
                color: rma.containsMouse ? Style.mix(Theme.surface2, Theme.text, 0.04) : Theme.surface2
                border.color: Style.alpha(Theme.text, 0.06)
                Rectangle {
                    id: ricon
                    x: Style.px(12); anchors.verticalCenter: parent.verticalCenter
                    width: Style.px(36); height: width; radius: Style.px(11)
                    color: Style.alpha(modelData.game === "arena" ? "#f97316" : "#22c55e", 0.18)
                    Icon { anchors.centerIn: parent; name: modelData.game === "arena" ? "sword" : "dice"; size: parent.width * 0.55; color: modelData.game === "arena" ? "#fb923c" : "#4ade80" }
                }
                Column {
                    anchors.left: ricon.right; anchors.leftMargin: Style.px(10)
                    anchors.right: pl.left; anchors.rightMargin: Style.px(6)
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 { width: parent.width; text: modelData.title; size: 13.5; font.weight: Font.Medium; elide: Text.ElideRight }
                    Label2 { width: parent.width; text: modelData.when; size: 12; dim: true; elide: Text.ElideRight }
                }
                Rectangle {
                    id: pl
                    anchors.right: parent.right; anchors.rightMargin: Style.px(12)
                    anchors.verticalCenter: parent.verticalCenter
                    width: Style.px(30); height: width; radius: width / 2
                    color: rma.containsMouse ? Theme.accent : Style.alpha(Theme.accent, 0.16)
                    Icon { anchors.centerIn: parent; anchors.horizontalCenterOffset: 1; name: "play"; size: Style.px(14); color: rma.containsMouse ? Theme.onAccent : Theme.accent }
                }
                MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { Games.playReplay(modelData.file); page.sheet.close() } }
            }
        }
    }
}
