import QtQuick

// Text in the theme's font and colours. size is the unscaled pixel size.
Text {
    property real size: 14
    property bool dim: false
    color: dim ? Theme.textDim : Theme.text
    font.family: Style.family
    font.pixelSize: Style.px(size)
    elide: Text.ElideRight
    textFormat: Text.PlainText
    renderType: Text.QtRendering
}
