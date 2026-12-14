import QtQuick
import QtQuick.Controls.Basic
import "stickers.js" as Stickers

// Sticker packs; a sticker moves when the pointer is over it.
Popup {
    id: root
    signal picked(string pack, string sticker)
    width: Style.px(380)
    height: Style.px(360)
    padding: 0
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    property int packIx: 0
    background: Rectangle {
        color: Theme.surface2; radius: 16; border.color: Theme.divider
        Rectangle { anchors.fill: parent; z: -1; radius: 16; color: "black"; opacity: 0.25; anchors.topMargin: 6; anchors.bottomMargin: -6 }
    }
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Style.dur(150) }
            NumberAnimation { property: "scale"; from: 0.9; to: 1; duration: Style.dur(200); easing.type: Easing.OutBack }
        }
    }
    contentItem: Column {
        Row {
            height: Style.px(46)
            leftPadding: 10
            spacing: 6
            Repeater {
                model: Stickers.packs
                Chip {
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name
                    checked: index === root.packIx
                    onClicked: root.packIx = index
                }
            }
        }
        GridView {
            id: grid
            width: root.width
            height: root.height - Style.px(46)
            clip: true
            cellWidth: (width - 8) / 4
            cellHeight: cellWidth
            leftMargin: 4
            model: Stickers.packs[root.packIx].items
            delegate: Item {
                width: grid.cellWidth
                height: grid.cellHeight
                Rectangle { anchors.fill: parent; anchors.margins: 4; radius: 14; color: sma.containsMouse ? Style.alpha(Theme.text, 0.08) : "transparent" }
                Sticker {
                    anchors.centerIn: parent
                    size: grid.cellWidth * 0.86
                    pack: Stickers.packs[root.packIx].id
                    sticker: modelData.id
                    playing: sma.containsMouse
                }
                MouseArea { id: sma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.picked(Stickers.packs[root.packIx].id, modelData.id); root.close() } }
            }
        }
    }
}
