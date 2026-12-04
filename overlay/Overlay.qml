import QtQuick
import QtQuick.Window
import QtWebEngine
import org.kde.layershell 1.0 as LayerShell

Window {
    id: overlay

    required property var config
    required property var controller
    required property var targetScreen

    property bool editing: controller.editing
    property bool hide: controller.hidden
    property bool interactive: (!config.clickthrough || editing) && !hide
    property int px: config.x
    property int py: config.y
    property int shownX: config.x
    property int shownY: config.y

    width: config.w
    height: config.h
    color: "transparent"
    visible: false
    flags: Qt.FramelessWindowHint | (((config.clickthrough && !editing) || hide) ? Qt.WindowTransparentForInput : 0)

    LayerShell.Window.screen: targetScreen
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
    LayerShell.Window.margins.left: px
    LayerShell.Window.margins.top: py
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: interactive
        ? LayerShell.Window.KeyboardInteractivityOnDemand
        : LayerShell.Window.KeyboardInteractivityNone
    LayerShell.Window.scope: "act-overlay"

    onHideChanged: overlay.update()
    onPxChanged: overlay.update()
    onPyChanged: overlay.update()
    onWidthChanged: overlay.update()
    onHeightChanged: overlay.update()
    onInteractiveChanged: overlay.update()
    onAfterAnimating: {
        shownX = px
        shownY = py
    }

    WebEngineView {
        id: view
        anchors.fill: parent
        profile: controller.profile
        backgroundColor: "transparent"
        opacity: overlay.hide ? 0 : config.opacity
        zoomFactor: config.zoom
        settings.playbackRequiresUserGesture: false

        Component.onCompleted: url = config.url
        onJavaScriptConsoleMessage: (level, message) => controller.log(config.name, message)
        onLoadingChanged: (info) => {
            controller.log(config.name, "load status " + info.status)
            if (info.status === WebEngineView.LoadFailedStatus)
                retry.start()
        }
        onUrlChanged: controller.navigated(config.name, url.toString())
        onRenderProcessTerminated: retry.start()
        onContextMenuRequested: (request) => request.accepted = true
        onNewWindowRequested: {}
        onFeaturePermissionRequested: (origin, feature) => grantFeaturePermission(origin, feature, false)
    }

    Timer {
        id: retry
        interval: 5000
        onTriggered: view.reload()
    }

    Connections {
        target: controller
        function onReloadAll() {
            view.reload()
        }
    }

    Rectangle {
        visible: overlay.editing
        anchors.fill: parent
        color: "#40203060"
        border.color: "#60a0ff"
        border.width: 2

        Text {
            anchors.centerIn: parent
            color: "white"
            text: config.name + "\ndrag to move, corner to resize"
            horizontalAlignment: Text.AlignHCenter
        }

        MouseArea {
            property point pressedAt
            property point startPosition

            anchors.fill: parent
            onPressed: (mouse) => {
                pressedAt = Qt.point(mouse.x + overlay.shownX, mouse.y + overlay.shownY)
                startPosition = Qt.point(overlay.px, overlay.py)
            }
            onPositionChanged: (mouse) => {
                const maxX = overlay.targetScreen.geometry.width - overlay.width
                const maxY = overlay.targetScreen.geometry.height - overlay.height
                const x = startPosition.x + mouse.x + overlay.shownX - pressedAt.x
                const y = startPosition.y + mouse.y + overlay.shownY - pressedAt.y
                overlay.px = Math.max(0, Math.min(maxX, x))
                overlay.py = Math.max(0, Math.min(maxY, y))
            }
            onReleased: controller.moved(config.name, overlay.px, overlay.py, overlay.width, overlay.height)
        }

        Rectangle {
            width: 22
            height: 22
            color: "#60a0ff"
            anchors.right: parent.right
            anchors.bottom: parent.bottom

            MouseArea {
                property point pressedAt
                property size startSize

                anchors.fill: parent
                onPressed: (mouse) => {
                    pressedAt = mapToItem(null, mouse.x, mouse.y)
                    startSize = Qt.size(overlay.width, overlay.height)
                }
                onPositionChanged: (mouse) => {
                    const point = mapToItem(null, mouse.x, mouse.y)
                    overlay.width = Math.max(80, startSize.width + point.x - pressedAt.x)
                    overlay.height = Math.max(40, startSize.height + point.y - pressedAt.y)
                }
                onReleased: controller.moved(config.name, overlay.px, overlay.py, overlay.width, overlay.height)
            }
        }
    }
}
