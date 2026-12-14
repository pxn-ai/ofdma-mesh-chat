import QtQuick

// Delivery state of my message: pending (clock), sent, delivered, read.
Item {
    id: root
    property string status: ""
    property color color: Theme.textDim
    property color readColor: Theme.read
    property real size: 16
    width: size * 1.1
    height: size
    visible: status !== ""
    Icon {
        id: ic
        anchors.centerIn: parent
        size: root.size
        name: root.status === "pending" ? "clock" : root.status === "sent" ? "check" : "check2"
        color: root.status === "read" ? root.readColor : root.color
        Behavior on color { ColorAnimation { duration: Style.dur(250) } }
    }
    onStatusChanged: if (Style.lively) pop.restart()
    SequentialAnimation {
        id: pop
        NumberAnimation { target: ic; property: "scale"; to: 1.35; duration: 110 }
        NumberAnimation { target: ic; property: "scale"; to: 1.0; duration: 180; easing.type: Easing.OutBack }
    }
}
