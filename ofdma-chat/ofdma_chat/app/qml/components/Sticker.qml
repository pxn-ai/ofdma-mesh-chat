import QtQuick
import "stickers.js" as Stickers

// An animated sticker: big emoji moving in its own way.
Item {
    id: root
    property string pack: "mesh"
    property string sticker: "wave"
    property real size: 120
    property bool playing: true
    readonly property var def: Stickers.find(pack, sticker)
    width: size
    height: size

    // radio waves / shine behind
    Repeater {
        model: root.def.a === "waves" ? 3 : 0
        Rectangle {
            id: ring
            anchors.centerIn: parent
            width: root.size * 0.5; height: width; radius: width / 2
            color: "transparent"; border.color: Theme.accent; border.width: 2
            opacity: 0
            SequentialAnimation {
                running: root.playing && Style.anim > 0
                loops: Animation.Infinite
                PauseAnimation { duration: index * 500 }
                ParallelAnimation {
                    NumberAnimation { target: ring; property: "width"; from: root.size * 0.4; to: root.size; duration: 1500 }
                    NumberAnimation { target: ring; property: "opacity"; from: 0.9; to: 0; duration: 1500 }
                }
                PauseAnimation { duration: (2 - index) * 500 }
            }
        }
    }
    Rectangle {
        visible: root.def.a === "shine"
        anchors.centerIn: parent
        width: root.size * 0.9; height: width; radius: width / 2
        gradient: Gradient {
            GradientStop { position: 0; color: Style.alpha("#fde68a", 0.0) }
            GradientStop { position: 0.5; color: Style.alpha("#fde68a", 0.55) }
            GradientStop { position: 1; color: Style.alpha("#fde68a", 0.0) }
        }
        RotationAnimation on rotation { running: root.playing && root.def.a === "shine" && Style.anim > 0; from: 0; to: 360; duration: 3000; loops: Animation.Infinite }
    }
    Text {
        id: em
        anchors.centerIn: parent
        text: root.def.e
        font.pixelSize: root.size * 0.62
        transformOrigin: Item.Center
    }
    // one motion per kind (def.a)
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "bounce"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: -root.size * 0.12; duration: 300; easing.type: Easing.OutQuad }
        NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: 0; duration: 300; easing.type: Easing.OutBounce }
        PauseAnimation { duration: 400 }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "wiggle"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "rotation"; to: 18; duration: 180 }
        NumberAnimation { target: em; property: "rotation"; to: -14; duration: 220 }
        NumberAnimation { target: em; property: "rotation"; to: 12; duration: 200 }
        NumberAnimation { target: em; property: "rotation"; to: 0; duration: 200 }
        PauseAnimation { duration: 700 }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "pulse"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "scale"; to: 1.16; duration: 260; easing.type: Easing.OutQuad }
        NumberAnimation { target: em; property: "scale"; to: 1.0; duration: 420; easing.type: Easing.OutElastic }
        PauseAnimation { duration: 500 }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "tilt"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "rotation"; to: -12; duration: 700; easing.type: Easing.InOutSine }
        NumberAnimation { target: em; property: "rotation"; to: 12; duration: 1400; easing.type: Easing.InOutSine }
        NumberAnimation { target: em; property: "rotation"; to: 0; duration: 700; easing.type: Easing.InOutSine }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "shake"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: 6; duration: 60 }
        NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: -6; duration: 80 }
        NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: 4; duration: 70 }
        NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: 0; duration: 60 }
        PauseAnimation { duration: 900 }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "flicker"
        loops: Animation.Infinite
        ParallelAnimation {
            NumberAnimation { target: em; property: "scale"; to: 1.08; duration: 140 }
            NumberAnimation { target: em; property: "opacity"; to: 0.85; duration: 140 }
        }
        ParallelAnimation {
            NumberAnimation { target: em; property: "scale"; to: 0.96; duration: 160 }
            NumberAnimation { target: em; property: "opacity"; to: 1; duration: 160 }
        }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "float"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: -root.size * 0.07; duration: 1300; easing.type: Easing.InOutSine }
        NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: root.size * 0.03; duration: 1300; easing.type: Easing.InOutSine }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "spin"
        loops: Animation.Infinite
        NumberAnimation { target: em; property: "rotation"; from: 0; to: 360; duration: 900; easing.type: Easing.OutBack }
        PauseAnimation { duration: 900 }
    }
    SequentialAnimation {
        running: root.playing && Style.anim > 0 && root.def.a === "fly"
        loops: Animation.Infinite
        ParallelAnimation {
            NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: root.size * 0.08; duration: 600; easing.type: Easing.InOutSine }
            NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: -root.size * 0.08; duration: 600; easing.type: Easing.InOutSine }
        }
        ParallelAnimation {
            NumberAnimation { target: em; property: "anchors.horizontalCenterOffset"; to: -root.size * 0.04; duration: 700; easing.type: Easing.InOutSine }
            NumberAnimation { target: em; property: "anchors.verticalCenterOffset"; to: root.size * 0.05; duration: 700; easing.type: Easing.InOutSine }
        }
    }
}
