import QtQuick

// Rounded raised panel; children are stacked in a column.
Rectangle {
    id: root
    default property alias content: col.data
    property real pad: Style.sp(14)
    property alias spacing: col.spacing
    width: parent ? parent.width : 300
    height: col.implicitHeight + 2 * pad
    radius: Style.radius
    color: Theme.surface2
    border.color: Style.alpha(Theme.text, 0.05)
    Column {
        id: col
        x: root.pad
        y: root.pad
        width: root.width - 2 * root.pad
        spacing: Style.sp(10)
    }
}
