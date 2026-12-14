import QtQuick

// A soft drop shadow built from stacked translucent shapes, so it looks the same
// with every scene-graph renderer (no shader effects). Put it just before the item
// it belongs to and give it the same geometry.
Item {
    id: root
    property real radius: Style.radius
    property real depth: 6            // how high the item floats above the page
    property real strength: Theme.dark ? 0.5 : 0.2
    property color color: "black"
    readonly property var weights: [0.32, 0.22, 0.14, 0.08]
    Repeater {
        model: 4
        Rectangle {
            readonly property real spread: index * root.depth * 0.3
            x: -spread + root.depth * 0.12
            y: -spread + root.depth * (0.3 + index * 0.24)
            width: root.width + 2 * spread
            height: root.height + 2 * spread
            radius: root.radius + spread
            color: root.color
            opacity: root.strength * root.weights[index]
        }
    }
}
