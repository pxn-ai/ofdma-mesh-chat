import QtQuick
import QtQuick.Controls.Basic

// Emoji grid with categories and recently used.
Popup {
    id: root
    signal picked(string emoji)
    width: Style.px(360)
    height: Style.px(380)
    padding: 0
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    property int cat: 0
    readonly property var cats: [
        { icon: "clock", list: Prefs.recentEmoji || [] },
        { icon: "smile", list: "😀 😃 😄 😁 😆 😅 🤣 😂 🙂 🙃 😉 😊 😇 🥰 😍 🤩 😘 😗 😚 😋 😛 😜 🤪 😝 🤑 🤗 🤭 🤫 🤔 🤐 🤨 😐 😑 😶 😏 😒 🙄 😬 🤥 😌 😔 😪 🤤 😴 😷 🤒 🤕 🤢 🤮 🥵 🥶 🥴 😵 🤯 🤠 🥳 😎 🤓 🧐 😕 😟 🙁 😮 😯 😲 😳 🥺 😦 😧 😨 😰 😥 😢 😭 😱 😖 😣 😞 😓 😩 😫 🥱 😤 😡 😠 🤬 😈 👿 💀 👻 👽 👾 🤖 💩 😺 😸 😹 😻 😼 😽 🙀 😿 😾".split(" ") },
        { icon: "user", list: "👋 🤚 🖐️ ✋ 🖖 👌 🤌 🤏 ✌️ 🤞 🤟 🤘 🤙 👈 👉 👆 👇 ☝️ 👍 👎 ✊ 👊 🤛 🤜 👏 🙌 👐 🤲 🤝 🙏 ✍️ 💪 🦾 🧠 👀 👁️ 👅 👄 🧑 👩 👨 🧑‍💻 🧑‍🔬 🧑‍🚀 🥷 🦸 🧙 🧛 🧜 🧚 💃 🕺 🏃 🚶".split(" ") },
        { icon: "heart", list: "❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💔 ❣️ 💕 💞 💓 💗 💖 💘 💝 💯 💢 💥 💫 💦 💨 💬 💭 💤 ✅ ❌ ❓ ❗ ⚠️ 🔥 ✨ ⭐ 🌟 ⚡ 🎵 🎶 ➕ ➖ ✔️ 🆗 🆒 🆕 🔴 🟠 🟡 🟢 🔵 🟣 ⚫ ⚪".split(" ") },
        { icon: "sun", list: "🐶 🐱 🐭 🐹 🐰 🦊 🐻 🐼 🐨 🐯 🦁 🐮 🐷 🐸 🐵 🐔 🐧 🐦 🐤 🦆 🦅 🦉 🦇 🐺 🐗 🐴 🦄 🐝 🐛 🦋 🐌 🐞 🐢 🐍 🦖 🐙 🦑 🦀 🐠 🐬 🐳 🦈 🌵 🌲 🌳 🌴 🌱 🌿 🍀 🍁 🍄 🌸 🌺 🌻 🌹 🌷 🌍 🌙 ☀️ ⛅ 🌧️ ⛈️ ❄️ 🌈 🌊".split(" ") },
        { icon: "star", list: "🍏 🍎 🍐 🍊 🍋 🍌 🍉 🍇 🍓 🫐 🍒 🍑 🥭 🍍 🥥 🥝 🍅 🥑 🌶️ 🌽 🥕 🥔 🥐 🍞 🧀 🥚 🍳 🥞 🥓 🍗 🍖 🌭 🍔 🍟 🍕 🌮 🌯 🥗 🍝 🍜 🍲 🍛 🍣 🍱 🥟 🍤 🍙 🍚 🍰 🎂 🧁 🍩 🍪 🍫 🍬 🍭 🍿 ☕ 🍵 🧋 🥤 🍺 🍻 🥂 🍷 🍹".split(" ") },
        { icon: "game", list: "⚽ 🏀 🏈 ⚾ 🎾 🏐 🏉 🎱 🏓 🏸 🥊 🎯 🎮 🕹️ 🎲 ♟️ 🧩 🎳 🏆 🥇 🥈 🥉 🎖️ 🎉 🎊 🎈 🎁 🎀 🎨 🎬 🎤 🎧 🎸 🎹 🥁 🎺".split(" ") },
        { icon: "antenna", list: "📡 📻 📱 💻 🖥️ ⌨️ 🖱️ 🔋 🔌 💡 🔦 🛰️ 🚀 ✈️ 🚗 🚲 ⏰ ⌛ 📷 📸 🔭 🔬 🧪 🧲 🔧 🔨 🛠️ ⚙️ 📦 ✉️ 📌 📎 ✏️ 📝 📚 🔒 🔑 💰 💎 🧭 🗺️".split(" ") }
    ]

    function remember(e) {
        var r = (Prefs.recentEmoji || []).slice()
        var i = r.indexOf(e)
        if (i >= 0) r.splice(i, 1)
        r.unshift(e)
        Prefs.recentEmoji = r.slice(0, 24)
    }

    background: Rectangle {
        color: Theme.surface2
        radius: 16
        border.color: Theme.divider
        Rectangle { anchors.fill: parent; z: -1; radius: 16; color: "black"; opacity: 0.25; anchors.topMargin: 6; anchors.bottomMargin: -6 }
    }
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(150) }
            NumberAnimation { property: "scale"; from: 0.9; to: 1; duration: Style.dur(200); easing.type: Easing.OutBack }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Style.dur(120) } }

    contentItem: Column {
        Row {
            id: tabs
            width: parent.width
            height: Style.px(44)
            Repeater {
                model: root.cats
                Item {
                    width: tabs.width / root.cats.length
                    height: tabs.height
                    Icon { anchors.centerIn: parent; name: modelData.icon; size: Style.px(19); color: index === root.cat ? Theme.accent : Theme.textDim }
                    Rectangle { anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width * 0.6; height: 2; radius: 1; color: Theme.accent; visible: index === root.cat }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.cat = index }
                }
            }
        }
        Rectangle { width: parent.width; height: 1; color: Theme.divider }
        GridView {
            id: grid
            width: parent.width
            height: root.height - tabs.height - 1
            clip: true
            cellWidth: (width - 12) / 8
            cellHeight: cellWidth
            leftMargin: 6
            topMargin: 6
            model: root.cats[root.cat].list
            ScrollBar.vertical: ScrollBar { width: 6 }
            delegate: Item {
                width: grid.cellWidth
                height: grid.cellHeight
                Rectangle { anchors.fill: parent; anchors.margins: 2; radius: 8; color: ema.containsMouse ? Style.alpha(Theme.text, 0.1) : "transparent" }
                Text {
                    anchors.centerIn: parent
                    text: modelData
                    font.pixelSize: Style.px(24)
                    scale: ema.pressed ? 0.8 : (ema.containsMouse ? 1.18 : 1)
                    Behavior on scale { NumberAnimation { duration: Style.dur(120); easing.type: Easing.OutBack } }
                }
                MouseArea {
                    id: ema
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { root.remember(modelData); root.picked(modelData) }
                }
            }
            Label2 { anchors.centerIn: parent; visible: grid.count === 0; text: "Emoji you use show up here"; dim: true }
        }
    }
}
