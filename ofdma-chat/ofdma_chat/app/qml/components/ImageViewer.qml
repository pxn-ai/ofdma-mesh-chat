import QtQuick
import QtQuick.Controls.Basic

// Full-window picture viewer: wheel or pinch to zoom, drag to pan, Esc to close.
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0
    opacity: shown ? 1 : 0
    z: 80
    property bool shown: false
    property string source: ""
    property string title: ""
    property string sub: ""
    property string key: ""
    Behavior on opacity { NumberAnimation { duration: Style.dur(200) } }

    function show(src, t, s, k) {
        source = src; title = t || ""; sub = s || ""; key = k || ""
        img.scale = 1; img.x = 0; img.y = 0
        shown = true
        root.forceActiveFocus()
    }
    function hide() { shown = false }
    Keys.onEscapePressed: hide()

    Rectangle { anchors.fill: parent; color: "black"; opacity: 0.92 }
    MouseArea { anchors.fill: parent; onClicked: root.hide(); onWheel: (w) => { img.scale = Math.max(0.5, Math.min(6, img.scale * (w.angleDelta.y > 0 ? 1.12 : 0.89))) } }
    Item {
        id: stage
        anchors.fill: parent
        anchors.margins: 60
        Image {
            id: img
            width: stage.width
            height: stage.height
            source: root.source
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            mipmap: true
            Behavior on scale { NumberAnimation { duration: 120 } }
            DragHandler { target: img }
            PinchHandler { target: img; minimumScale: 0.5; maximumScale: 6 }
            TapHandler { onDoubleTapped: { img.scale = img.scale > 1.01 ? 1 : 2.2; if (img.scale === 1) { img.x = 0; img.y = 0 } } }
            scale: root.shown ? 1 : 0.85
            Rectangle {   // behind a see-through picture, as in the chat
                z: -1
                anchors.centerIn: parent
                width: img.paintedWidth; height: img.paintedHeight
                color: "#9098a3"
            }
        }
    }
    Row {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.margins: 14
        spacing: 10
        Column {
            Label2 { text: root.title; color: "white"; size: 15; font.weight: Font.DemiBold }
            Label2 { text: root.sub; color: "#bbbbbb"; size: 12 }
        }
    }
    Row {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 10
        spacing: 6
        IconButton { icon: "download"; color: "white"; hoverColor: "white"; tip: "Save to Downloads"; visible: root.key !== ""
            onClicked: { var u = Backend.exportFile(root.key); if (u) Backend.toast("Saved to Downloads/OFDMA Chat") } }
        IconButton { icon: "close"; color: "white"; hoverColor: "white"; tip: "Close"; onClicked: root.hide() }
    }
}
