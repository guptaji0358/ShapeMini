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
                    text: root.hasScene ? "Live 3D view" : ""
                    visible: root.width >= 620
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                }
                Item { Layout.fillWidth: true }
                Repeater {
                    model: [
                        { label: "Save .blend", text: "save" },
                        { label: "Export .glb", text: "export glb" },
                        { label: "Export .obj", text: "export obj" }
                    ]
                    delegate: Button {
                        required property var modelData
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
                            materials: PrincipledMaterial {
                                baseColor: modelData.color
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
                text: "No model yet. Ask in the chat to create one."
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: 14
            }
        }
    }
}
