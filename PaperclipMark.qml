import QtQuick
import QtQuick.Shapes

// The brand mark: one paperclip, drawn as a vector.
//
// The bar icon, the panel hero and the empty state all render this file, so
// the plugin's identity is a single shape everywhere — and the same shape as
// assets/paperclipai.svg — instead of whatever bell a Nerd Font happens to
// carry at that codepoint.
//
// The path is authored in the 256-unit box of the brand asset, but it is
// re-emitted at the pixel size the caller asks for rather than drawn large
// and scaled down: a 16px bar icon has to be tessellated at 16px to stay
// crisp. `markPath()` is the only place that knows the geometry.
//
// Nothing here imports the shell, so test/smoke_mark.qml can load the mark
// under plain `qml6`.
Item {
  id: root

  property color color: "#e7e9ea"
  property real markSize: Math.min(width, height)
  // Side bearings, so the clip never touches the edge of its slot.
  property real inset: 0.88
  // Stroke weight, in the 256-unit authoring box.
  property real thickness: 22

  // Motion marks a change, never a state: every animated frame keeps the CPU
  // and GPU out of their deep idle states, so a mark that loops for as long
  // as a state lasts costs battery for hours. When `attention` comes on the
  // wire breathes `breaths` times; when `working` comes on a light runs along
  // it `laps` times. Then the mark holds still, and the state stays readable
  // from its color and the bar's bubble. `motion: false` freezes both and is
  // what the plugin's animation setting switches off.
  property bool motion: true
  property bool working: false
  property bool attention: false
  property int breaths: 3
  property int laps: 1
  // True while the light runs; nothing outside this file binds to it.
  property bool tracing: false
  // Whether any motion runs now. It changes when an animation starts or
  // stops, never per frame; test/smoke_mark.qml reads it.
  readonly property bool animating: tracing || breathe.running
  // How far the wire dims while the travelling light is on it.
  property real traceDim: 0.4

  // ------------------------------------------------------------- geometry
  //
  // Centerline bounds of the path: x 68..152, y 78..228. Half the stroke
  // sticks out past that on every side, and the length is the two straight
  // runs plus the two half-circles (122 + 108 + 26π + 42π).
  readonly property real strokedWidth: 84 + thickness
  readonly property real strokedHeight: 150 + thickness
  readonly property real outlineLength: 531.6

  readonly property real unit: markSize * inset / strokedHeight
  readonly property real strokePx: Math.max(1, thickness * unit)
  // Dash lengths are multiples of the stroke width, so one period of the
  // pattern below is exactly the whole wire.
  readonly property real dashUnits: thickness > 0 ? outlineLength / thickness : 1
  readonly property real traceLength: Math.min(dashUnits * 0.22, dashUnits)

  readonly property real paintedWidth: strokedWidth * unit
  readonly property real paintedHeight: strokedHeight * unit
  readonly property real originX: (width - paintedWidth) / 2
  readonly property real originY: (height - paintedHeight) / 2

  readonly property string path: markPath(unit, originX, originY, thickness)

  function markPath(u, ox, oy, weight) {
    var left = 68 - weight / 2
    var top = 78 - weight / 2
    function x(value) { return (ox + (value - left) * u).toFixed(2) }
    function y(value) { return (oy + (value - top) * u).toFixed(2) }
    function len(value) { return (value * u).toFixed(2) }
    return "M" + x(100) + " " + y(200) +
           " V" + y(78) +
           " a" + len(26) + " " + len(26) + " 0 0 1 " + len(52) + " 0" +
           " V" + y(186) +
           " a" + len(42) + " " + len(42) + " 0 0 1 " + len(-84) + " 0" +
           " V" + y(98)
  }

  implicitWidth: 24
  implicitHeight: 24

  Item {
    id: pulseBox
    anchors.fill: parent

    // The wire. It dims while the light travels it, so "working" reads as
    // movement along one icon rather than as a second icon. The breathing is
    // its opacity, so the path is not rebuilt on any frame of it.
    Shape {
      id: wire
      anchors.fill: parent
      antialiasing: true
      preferredRendererType: Shape.CurveRenderer

      ShapePath {
        strokeColor: root.tracing
          ? Qt.rgba(root.color.r, root.color.g, root.color.b, root.color.a * root.traceDim)
          : root.color
        strokeWidth: root.strokePx
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin

        Behavior on strokeColor {
          enabled: root.motion
          ColorAnimation { duration: 220; easing.type: Easing.OutCubic }
        }

        PathSvg { path: root.path }
      }
    }

    // The travelling light: one dash, one wire long, moved around the path.
    // Dashed strokes are a geometry-renderer feature, so this is its own
    // Shape rather than a second path inside the curve-rendered one.
    Shape {
      id: trace
      anchors.fill: parent
      antialiasing: true
      visible: root.tracing

      ShapePath {
        id: tracePath
        strokeColor: root.color
        strokeWidth: root.strokePx
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        strokeStyle: ShapePath.DashLine
        dashPattern: [root.traceLength, Math.max(0.1, root.dashUnits - root.traceLength)]
        dashOffset: 0

        PathSvg { path: root.path }
      }

      NumberAnimation {
        target: tracePath
        property: "dashOffset"
        running: root.tracing
        from: 0
        to: root.dashUnits
        duration: 2200
        loops: Math.max(1, root.laps)
        onFinished: root.tracing = false
      }
    }
  }

  // Play the motion of the state the mark is in now: on a change into it,
  // and when motion is switched back on.
  function replay() {
    if (!root.motion) return
    if (root.attention) breathe.restart()
    else if (root.working) root.tracing = true
  }

  function settle() {
    breathe.stop()
    wire.opacity = 1
    root.tracing = false
  }

  onAttentionChanged: {
    if (root.attention) {
      root.tracing = false
      root.replay()
    } else {
      breathe.stop()
      wire.opacity = 1
    }
  }
  onWorkingChanged: {
    if (root.working && !root.attention) root.replay()
    else if (!root.working) root.tracing = false
  }
  onMotionChanged: root.motion ? root.replay() : root.settle()
  Component.onCompleted: root.replay()

  // Needs-you breathing. Slow and shallow on purpose, and a few breaths
  // only: the bar should catch the eye once, not flicker in the corner of it
  // all day.
  SequentialAnimation {
    id: breathe
    loops: Math.max(1, root.breaths)

    NumberAnimation {
      target: wire
      property: "opacity"
      to: 0.45
      duration: 950
      easing.type: Easing.InOutQuad
    }
    NumberAnimation {
      target: wire
      property: "opacity"
      to: 1.0
      duration: 950
      easing.type: Easing.InOutQuad
    }
  }
}
