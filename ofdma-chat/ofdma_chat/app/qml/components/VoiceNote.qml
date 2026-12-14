import QtQuick
import QtMultimedia

// Voice message: play / pause, waveform you can click to seek, duration.
Item {
    id: root
    property var att: null
    property bool mine: false
    property color fg: Theme.text
    property string key: ""
    readonly property bool ready: att && att.complete
    readonly property var levels: {
        var w = att && att.wv ? att.wv : []
        if (w.length > 0) return w
        var out = [], seed = 1
        var s = att ? att.fid : "x"
        for (var i = 0; i < s.length; i++) seed = (seed * 31 + s.charCodeAt(i)) % 100003
        for (var k = 0; k < 40; k++) { seed = (seed * 16807) % 2147483647; out.push(6 + seed % 24) }
        return out
    }
    readonly property real played: player.duration > 0 ? player.position / player.duration : 0

    MediaPlayer {
        id: player
        source: root.ready ? root.att.url : ""
        audioOutput: AudioOutput { volume: 1.0 }
        onPlaybackStateChanged: if (playbackState === MediaPlayer.StoppedState) position = 0
    }

    Rectangle {
        id: btn
        width: Style.px(42); height: width; radius: width / 2
        anchors.verticalCenter: parent.verticalCenter
        color: root.mine ? Style.alpha("white", 0.22) : Theme.accent
        Icon {
            anchors.centerIn: parent
            name: !root.ready ? (root.att && root.att.loading ? "close" : "download") : (player.playbackState === MediaPlayer.PlayingState ? "pause" : "play")
            size: Style.px(20)
            color: root.mine ? root.fg : Theme.onAccent
        }
        ProgressRing { anchors.fill: parent; size: parent.width; visible: root.att && root.att.loading; progress: root.att ? root.att.progress : 0; track: "transparent"; color: root.mine ? root.fg : Theme.onAccent }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                if (!root.ready) { if (!root.att.loading) Backend.download(root.key); return }
                if (player.playbackState === MediaPlayer.PlayingState) player.pause(); else player.play()
            }
        }
    }
    Item {
        id: wave
        anchors.left: btn.right; anchors.leftMargin: 10
        anchors.right: dur.left; anchors.rightMargin: 8
        height: parent.height
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Repeater {
                model: Math.min(root.levels.length, Math.floor(wave.width / 4))
                Rectangle {
                    readonly property real lv: root.levels[Math.floor(index * root.levels.length / Math.max(1, Math.floor(wave.width / 4)))]
                    width: 2; radius: 1
                    height: Math.max(3, Math.min(30, lv))
                    anchors.verticalCenter: parent.verticalCenter
                    color: index / Math.max(1, Math.floor(wave.width / 4)) < root.played ? (root.mine ? root.fg : Theme.accent) : Style.alpha(root.mine ? root.fg : Theme.text, 0.35)
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            enabled: root.ready
            onClicked: (m) => { if (player.duration > 0) { player.position = player.duration * m.x / width; if (player.playbackState !== MediaPlayer.PlayingState) player.play() } }
        }
    }
    Label2 {
        id: dur
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: player.playbackState === MediaPlayer.PlayingState || player.position > 0
              ? Math.floor(player.position / 60000) + ":" + ("0" + Math.floor(player.position / 1000) % 60).slice(-2)
              : (root.att ? root.att.duText : "")
        size: 12
        color: Style.alpha(root.fg, 0.7)
    }
}
