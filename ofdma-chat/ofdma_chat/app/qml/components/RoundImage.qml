import QtQuick
import QtQuick.Effects

// An image with rounded corners (radius = width / 2 makes a circle).
Item {
    id: root
    property alias source: img.source
    property alias status: img.status
    property alias fillMode: img.fillMode
    property alias sourceSize: img.sourceSize
    property alias asynchronous: img.asynchronous
    property real radius: 12
    property real blur: 0
    property alias painted: img.paintedWidth

    Image {
        id: img
        anchors.fill: parent
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
        mipmap: true
        visible: false
        cache: true
    }
    Item {
        id: mask
        anchors.fill: parent
        layer.enabled: true
        layer.smooth: true
        visible: false
        Rectangle { anchors.fill: parent; radius: root.radius; color: "black" }
    }
    MultiEffect {
        anchors.fill: parent
        source: img
        maskEnabled: true
        maskSource: mask
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
        blurEnabled: root.blur > 0
        blur: root.blur
        blurMax: 48
        autoPaddingEnabled: false
    }
}
