import QtQuick
import QtQuick.Window

// A line icon from the app's set, painted in any colour.
Image {
    id: root
    property string name: "info"
    property color color: Theme.text
    property real size: 22
    width: size
    height: size
    smooth: true
    asynchronous: false
    source: name ? "image://icon/" + name + "?" + String(color).replace("#", "") : ""
    sourceSize: Qt.size(Math.ceil(size * Screen.devicePixelRatio), Math.ceil(size * Screen.devicePixelRatio))
}
