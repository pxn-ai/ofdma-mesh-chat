import QtQuick
import QtQuick.Particles

// Full-window celebrations: confetti, hearts, fire, stars, fireworks, rocket.
//
// The particle system stays "running" and is paused while idle, so it costs
// nothing between effects. Every ImageParticle is warmed up once at start:
// an ImageParticle only learns that it needs per-particle colour when it first
// draws, so particles of a burst made before that stay white.
// Burst-only emitters are disabled: a disabled emitter's burst is born now,
// while an enabled one (emitRate 0) dates it back to its last emission, so a
// second burst after a pause would be born already dead.
Item {
    id: root
    anchors.fill: parent
    enabled: false   // never takes the mouse
    property string current: ""
    readonly property var sparkColors: ["#ff4d6d", "#ffd166", "#4cc9f0", "#c77dff", "#80ed99", "#ff9f1c"]

    function play(kind) {
        if (Style.anim === 0) return
        current = kind
        sys.paused = false
        stopTimer.restart()
        if (kind === "confetti") { confetti.burst(Style.lively ? 160 : 80); confettiTail.restart() }
        else if (kind === "hearts") hearts.burst(Style.lively ? 34 : 18)
        else if (kind === "fire") { fire.burst(Style.lively ? 40 : 22); embers.burst(Style.lively ? 110 : 70) }
        else if (kind === "stars") stars.burst(Style.lively ? 50 : 26)
        else if (kind === "fireworks") { fwLeft = Style.lively ? 7 : 4; fwTimer.interval = 10; fwTimer.restart() }
        else if (kind === "rocket") rocketAnim.restart()
    }
    property int fwLeft: 0
    property int fwShell: 0

    Component.onCompleted: {
        // warm-up: one particle per ImageParticle group, off screen
        sys.paused = false
        embers.burst(1, -200, -200)
        trail.burst(1, -200, -200)
        for (var i = 0; i < sparkEmitters.count; i++) sparkEmitters.itemAt(i).burst(1, -200, -200)
        smoke.burst(1, -200, -200)
        stopTimer.interval = 1500
        stopTimer.restart()
    }

    // pause only once every particle is gone (the longest life is confetti: 5 s)
    Timer { id: stopTimer; interval: 6000; onTriggered: { sys.paused = true; root.current = ""; interval = 6000 } }
    Timer { id: confettiTail; interval: 260; onTriggered: confetti.burst(Style.lively ? 90 : 40) }
    Timer {
        id: fwTimer
        repeat: true
        onTriggered: {
            var s = shells.itemAt(root.fwShell++ % shells.count)
            s.launch(root.width * (0.14 + Math.random() * 0.72), root.height * (0.12 + Math.random() * 0.33),
                     Math.floor(Math.random() * root.sparkColors.length))
            interval = 260 + Math.random() * 320
            if (--root.fwLeft <= 0) stop()
        }
    }

    ParticleSystem { id: sys; running: true; paused: true }

    // confetti from the top
    ItemParticle {
        system: sys
        groups: ["confetti"]
        fade: true
        delegate: Rectangle {
            width: 7 + Math.random() * 6
            height: 4 + Math.random() * 5
            radius: Math.random() < 0.3 ? width / 2 : 1
            color: ["#f43f5e", "#f59e0b", "#10b981", "#3b82f6", "#a855f7", "#22d3ee", "#facc15", "#ec4899"][Math.floor(Math.random() * 8)]
            rotation: Math.random() * 360
            NumberAnimation on rotation { from: Math.random() * 360; to: Math.random() * 720 + 360; duration: 3000 + Math.random() * 2000; running: true }
        }
    }
    Emitter {
        id: confetti
        system: sys
        enabled: false
        group: "confetti"
        x: 0; y: -10; width: root.width; height: 1
        emitRate: 0
        lifeSpan: 4200
        lifeSpanVariation: 800
        velocity: AngleDirection { angle: 90; angleVariation: 25; magnitude: 260; magnitudeVariation: 160 }
    }
    Gravity { system: sys; groups: ["confetti"]; angle: 90; magnitude: 140 }
    Wander { system: sys; groups: ["confetti"]; xVariance: 80; pace: 120 }

    // hearts rising from the bottom
    ItemParticle {
        system: sys
        groups: ["hearts"]
        delegate: Text {
            text: ["❤️", "💖", "💕", "💗", "😍"][Math.floor(Math.random() * 5)]
            font.pixelSize: 22 + Math.random() * 26
        }
    }
    Emitter {
        id: hearts
        system: sys
        enabled: false
        group: "hearts"
        x: root.width * 0.15; y: root.height + 10; width: root.width * 0.7; height: 90
        emitRate: 0
        lifeSpan: 3400
        lifeSpanVariation: 700
        velocity: AngleDirection { angle: 270; angleVariation: 18; magnitude: 290; magnitudeVariation: 130 }
    }
    Wander { system: sys; groups: ["hearts"]; xVariance: 60; pace: 90 }

    // fire and embers from the bottom
    ItemParticle {
        system: sys
        groups: ["fire"]
        delegate: Text { text: "🔥"; font.pixelSize: 26 + Math.random() * 30 }
    }
    Emitter {
        id: fire
        system: sys
        enabled: false
        group: "fire"
        x: 0; y: root.height + 10; width: root.width; height: 40
        emitRate: 0
        lifeSpan: 2400
        lifeSpanVariation: 500
        velocity: AngleDirection { angle: 270; angleVariation: 12; magnitude: 330; magnitudeVariation: 140 }
    }
    ImageParticle {
        system: sys
        groups: ["embers"]
        source: "qrc:///particleresources/glowdot.png"
        color: "#ff7a18"
        colorVariation: 0.12
        entryEffect: ImageParticle.Fade
    }
    Emitter {
        id: embers
        system: sys
        enabled: false
        group: "embers"
        x: 0; y: root.height; width: root.width; height: 60
        emitRate: 0
        lifeSpan: 2200
        lifeSpanVariation: 600
        size: 16; sizeVariation: 10; endSize: 3
        velocity: AngleDirection { angle: 270; angleVariation: 18; magnitude: 260; magnitudeVariation: 120 }
    }
    Wander { system: sys; groups: ["embers"]; xVariance: 40; pace: 160 }

    // stars twinkling everywhere
    ItemParticle {
        system: sys
        groups: ["stars"]
        delegate: Text { text: ["⭐", "✨", "🌟", "💫"][Math.floor(Math.random() * 4)]; font.pixelSize: 16 + Math.random() * 26 }
    }
    Emitter {
        id: stars
        system: sys
        enabled: false
        group: "stars"
        anchors.fill: parent
        emitRate: 0
        lifeSpan: 2600
        lifeSpanVariation: 900
        velocity: AngleDirection { angle: 270; angleVariation: 180; magnitude: 30; magnitudeVariation: 30 }
    }

    // fireworks: a shell climbs with a glittering trail, then bursts in one colour
    ImageParticle {
        system: sys
        groups: ["trail"]
        source: "qrc:///particleresources/glowdot.png"
        color: "#ffe8a3"
        colorVariation: 0.05
        entryEffect: ImageParticle.Fade
    }
    Emitter {   // only used by the warm-up; the shells carry their own trail emitters
        id: trail
        system: sys
        enabled: false
        group: "trail"
        emitRate: 0
        lifeSpan: 400
    }
    Repeater {
        id: sparkColorsRep
        model: root.sparkColors.length
        ImageParticle {
            system: sys
            groups: ["sp" + index]
            source: "qrc:///particleresources/glowdot.png"
            color: root.sparkColors[index]
            colorVariation: 0.06
            entryEffect: ImageParticle.Scale
        }
    }
    Repeater {
        id: sparkEmitters
        model: root.sparkColors.length
        Emitter {
            system: sys
            group: "sp" + index
            enabled: false
            width: 1; height: 1
            emitRate: 0
            lifeSpan: 1500
            lifeSpanVariation: 500
            size: 15; sizeVariation: 7; endSize: 2
            velocity: AngleDirection { angle: 0; angleVariation: 180; magnitude: 170; magnitudeVariation: 60 }
        }
    }
    Gravity { system: sys; groups: ["sp0", "sp1", "sp2", "sp3", "sp4", "sp5"]; angle: 90; magnitude: 70 }
    Friction { system: sys; groups: ["sp0", "sp1", "sp2", "sp3", "sp4", "sp5"]; factor: 0.9 }

    Repeater {
        id: shells
        model: 8
        Item {
            id: shell
            width: 4; height: 4
            x: -50; y: -50
            property real tx: 0
            property real ty: 0
            property int colorIx: 0
            function launch(px, py, c) {
                tx = px; ty = py; colorIx = c
                x = px + (Math.random() - 0.5) * 60
                y = root.height + 10
                flight.restart()
            }
            Rectangle {
                anchors.centerIn: parent
                width: 5; height: 5; radius: 2.5
                color: "#fff6d5"
                visible: flight.running
            }
            Emitter {
                anchors.fill: parent
                system: sys
                group: "trail"
                enabled: flight.running
                emitRate: 110
                lifeSpan: 450
                lifeSpanVariation: 150
                size: 7; sizeVariation: 3; endSize: 1
                velocity: AngleDirection { angle: 90; angleVariation: 20; magnitude: 40; magnitudeVariation: 20 }
            }
            // a soft flash where it bursts
            Rectangle {
                id: flash
                x: shell.tx - shell.x - width / 2
                y: shell.ty - shell.y - height / 2
                width: 90; height: 90; radius: 45
                color: root.sparkColors[shell.colorIx]
                opacity: 0
                scale: 0.2
            }
            SequentialAnimation {
                id: flight
                ParallelAnimation {
                    NumberAnimation { target: shell; property: "y"; to: shell.ty; duration: 620; easing.type: Easing.OutCubic }
                    NumberAnimation { target: shell; property: "x"; to: shell.tx; duration: 620; easing.type: Easing.OutQuad }
                }
                ScriptAction {
                    script: sparkEmitters.itemAt(shell.colorIx).burst(Style.lively ? 150 : 110, shell.tx, shell.ty)
                }
                ParallelAnimation {
                    NumberAnimation { target: flash; property: "opacity"; from: 0.45; to: 0; duration: 420; easing.type: Easing.OutQuad }
                    NumberAnimation { target: flash; property: "scale"; from: 0.2; to: 1.4; duration: 420; easing.type: Easing.OutQuad }
                }
            }
        }
    }

    // rocket with a smoke trail
    Text {
        id: rocket
        text: "🚀"
        font.pixelSize: 64
        visible: rocketAnim.running
        x: -100
        y: root.height
    }
    Emitter {
        id: smoke
        system: sys
        group: "smoke"
        x: rocket.x + 8; y: rocket.y + rocket.height - 14; width: 8; height: 8
        enabled: rocketAnim.running
        emitRate: 120
        lifeSpan: 1200
        size: 26; sizeVariation: 10; endSize: 60
        velocity: AngleDirection { angle: 135; angleVariation: 25; magnitude: 70; magnitudeVariation: 30 }
    }
    ImageParticle {
        system: sys
        groups: ["smoke"]
        source: "qrc:///particleresources/fuzzydot.png"
        color: "#fbbf24"
        colorVariation: 0.15
        alpha: 0.5
    }
    ParallelAnimation {
        id: rocketAnim
        NumberAnimation { target: rocket; property: "x"; from: -80; to: root.width + 80; duration: 2200; easing.type: Easing.InQuad }
        NumberAnimation { target: rocket; property: "y"; from: root.height; to: -120; duration: 2200; easing.type: Easing.InQuad }
    }
}
