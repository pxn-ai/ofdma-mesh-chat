import QtQuick
import QtQuick.Shapes

// Circular progress (0..1); spins when indeterminate.
Item {
    id: root
    property real progress: 0
    property bool indeterminate: false
    property real size: 44
    property real thickness: 3
    property color color: "white"
    property color track: Style.alpha("white", 0.25)
    width: size
    height: size
    Shape {
        anchors.fill: parent
        layer.enabled: true
        layer.samples: 4
        ShapePath {
            strokeColor: root.track
            strokeWidth: root.thickness
            fillColor: "transparent"
            PathAngleArc { centerX: root.size / 2; centerY: root.size / 2; radiusX: root.size / 2 - root.thickness; radiusY: radiusX; startAngle: 0; sweepAngle: 360 }
        }
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.thickness
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: root.size / 2; centerY: root.size / 2
                radiusX: root.size / 2 - root.thickness; radiusY: radiusX
                startAngle: -90
                sweepAngle: root.indeterminate ? 90 : Math.max(4, 360 * root.progress)
                Behavior on sweepAngle { NumberAnimation { duration: 250 } }
            }
        }
        RotationAnimation on rotation { running: root.indeterminate && root.visible; from: 0; to: 360; duration: 1000; loops: Animation.Infinite }
    }
}
