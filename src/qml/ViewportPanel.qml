import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick3D
import AI3DStudio

// 3D viewport: a live Qt Quick 3D view of the scene written by the agent (workspace/scene.json).
// Drag to orbit, wheel to zoom. Header buttons send save/export requests through the agent.
Rectangle {
    id: root
    color: Theme.bgWindow

    // SceneModel from Main.qml; its meshes drive the 3D view.
    property var sceneModel: null
    // SessionPlayback from Main.qml; drives the History panel.
    property var playback: null
    // LiveActivity from Main.qml; the running requests in the activity timeline.
    property var live: null
    property bool historyOpen: false
    // Kept here so the selected tab survives closing and reopening the panel.
    property int historyTab: 0
    property string screenshotSource: ""
    property string screenshotCaption: ""
    readonly property bool inPlayback: playback !== null && playback.active
    readonly property bool hasScene: sceneModel !== null && sceneModel.meshes.length > 0
    // Orbit state (degrees) and camera distance; the scene is normalised to radius 100.
    property real yaw: 30
    property real pitch: -20
    property real distance: 300
    // Save and export buttons send these requests through the agent (chat-driven).
    signal chatRequested(string text)

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 32
            color: Theme.bgPanel
            clip: true

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 8
                spacing: 6
                Label {
                    text: "Viewport"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: 13
                    font.bold: true
                }
                Label {
                    text: root.inPlayback ? "Recorded step " + root.playback.activeStep
                                          : root.hasScene ? "Live 3D view" : ""
                    visible: root.inPlayback || root.width >= 620
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                }
                Item { Layout.fillWidth: true }
                Button {
                    id: historyButton
                    visible: root.playback !== null
                    text: "History"
                    padding: 4
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    contentItem: Text {
                        text: historyButton.text
                        color: Theme.textPrimary
                        font: historyButton.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: historyButton.hovered || root.historyOpen ? Theme.bgElevated : "transparent"
                        border.color: root.historyOpen ? Theme.accent : Theme.border
                    }
                    onClicked: {
                        root.historyOpen = !root.historyOpen
                        if (root.historyOpen)
                            root.playback.refresh()
                    }
                }
                Button {
                    id: liveButton
                    visible: root.inPlayback && !root.historyOpen
                    text: "Back to current scene"
                    padding: 4
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    contentItem: Text {
                        text: liveButton.text
                        color: Theme.textPrimary
                        font: liveButton.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: liveButton.hovered ? Theme.accentHover : Theme.accent
                    }
                    onClicked: root.playback.showLive()
                }
                Button {
                    id: playButton
                    visible: root.hasScene && root.sceneModel.animated
                    text: root.sceneModel !== null && root.sceneModel.playing ? "Pause" : "Play"
                    padding: 4
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    contentItem: Text {
                        text: playButton.text
                        color: Theme.textPrimary
                        font: playButton.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: playButton.hovered ? Theme.bgElevated : "transparent"
                        border.color: Theme.border
                    }
                    onClicked: root.sceneModel.playing = !root.sceneModel.playing
                }
                Repeater {
                    model: [
                        { label: "Save .blend", text: "save" },
                        { label: "Export .glb", text: "export glb" },
                        { label: "Export .obj", text: "export obj" }
                    ]
                    delegate: Button {
                        required property var modelData
                        // Save and export act on the current scene, so they are hidden during playback.
                        visible: !root.inPlayback
                        text: modelData.label
                        padding: 4
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                        contentItem: Text {
                            text: parent.text
                            color: Theme.textPrimary
                            font: parent.font
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: Theme.radius
                            color: parent.hovered ? Theme.bgElevated : "transparent"
                            border.color: Theme.border
                        }
                        onClicked: root.chatRequested(modelData.text)
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            ViewportItem {
                anchors.fill: parent
            }

            View3D {
                id: view3d
                anchors.fill: parent
                visible: root.hasScene
                camera: camera

                environment: SceneEnvironment {
                    clearColor: "#14161b"
                    backgroundMode: SceneEnvironment.Color
                    antialiasingMode: SceneEnvironment.MSAA
                    antialiasingQuality: SceneEnvironment.High
                }

                PerspectiveCamera {
                    id: camera
                    position: Qt.vector3d(0, 0, root.distance)
                    clipNear: 1
                    clipFar: 10000
                }

                DirectionalLight {
                    eulerRotation.x: -35
                    eulerRotation.y: -30
                    brightness: 1.2
                }

                Node {
                    eulerRotation.x: root.pitch
                    eulerRotation.y: root.yaw

                    Repeater3D {
                        model: root.hasScene ? root.sceneModel.meshes : []
                        delegate: Model {
                            required property var modelData
                            geometry: modelData.geometry
                            Texture {
                                id: baseColorTexture
                                textureData: modelData.texture
                                generateMipmaps: true
                                mipFilter: Texture.Linear
                            }
                            materials: PrincipledMaterial {
                                baseColor: modelData.texture ? "white" : modelData.color
                                baseColorMap: modelData.texture ? baseColorTexture : null
                                roughness: 0.6
                            }
                        }
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                visible: root.hasScene
                property real lastX: 0
                property real lastY: 0
                onPressed: function (mouse) { lastX = mouse.x; lastY = mouse.y }
                onPositionChanged: function (mouse) {
                    if (!pressed)
                        return
                    root.yaw += (mouse.x - lastX) * 0.4
                    root.pitch = Math.max(-85, Math.min(85, root.pitch + (mouse.y - lastY) * 0.4))
                    lastX = mouse.x
                    lastY = mouse.y
                }
                onWheel: function (wheel) {
                    root.distance = Math.max(120, Math.min(1500, root.distance - wheel.angleDelta.y * 0.5))
                }
            }

            Label {
                anchors.centerIn: parent
                visible: !root.hasScene
                text: root.inPlayback ? "This recorded scene has no objects."
                                      : "No model yet. Ask in the chat to create one."
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: 14
            }

            // A recorded screenshot, enlarged over the 3D view. Click to close.
            Rectangle {
                anchors.fill: parent
                visible: root.screenshotSource !== ""
                color: Theme.bgWindow
                MouseArea {
                    anchors.fill: parent
                    onClicked: root.screenshotSource = ""
                    onWheel: function (wheel) { wheel.accepted = true }
                }
                Image {
                    anchors.fill: parent
                    anchors.margins: 12
                    anchors.bottomMargin: 36
                    anchors.rightMargin: root.historyOpen ? historyLoader.width + 12 : 12
                    source: root.screenshotSource
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                }
                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 12
                    anchors.rightMargin: root.historyOpen ? historyLoader.width + 12 : 12
                    text: root.screenshotCaption + "  ·  click to close"
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                }
            }

            Loader {
                id: historyLoader
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
                width: Math.min(300, parent.width)
                active: root.historyOpen && root.playback !== null
                sourceComponent: HistoryPanel {
                    playback: root.playback
                    live: root.live
                    currentTab: root.historyTab
                    onCurrentTabChanged: root.historyTab = currentTab
                    onScreenshotRequested: function (source, caption) {
                        root.screenshotCaption = caption
                        root.screenshotSource = source
                    }
                }
            }
        }
    }
}
