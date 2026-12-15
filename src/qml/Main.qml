import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import AI3DStudio

// Custom frameless shell: own title bar, chat panel beside the 3D viewport, status bar.
Window {
    id: win
    // Fit the window to the screen's logical work area (Windows 125%/150% scaling
    // shrinks it); the frameless window has no OS frame to drag it back on screen.
    width: Math.max(640, Math.min(1360, Screen.desktopAvailableWidth - 40))
    height: Math.max(420, Math.min(820, Screen.desktopAvailableHeight - 40))
    x: Math.max(0, (Screen.desktopAvailableWidth - width) / 2)
    y: Math.max(0, (Screen.desktopAvailableHeight - height) / 2)
    minimumWidth: 640
    minimumHeight: 420
    visible: true
    title: "AI 3D Studio"
    color: Theme.bgWindow
    flags: Qt.Window | Qt.FramelessWindowHint

    // Core services (C++). Created once for the whole window.
    AgentBridge {
        id: agent
    }

    BlenderBackend {
        id: blender
    }

    ChatModel {
        id: chat
    }

    // Live 3D view data (workspace/scene.json), reloaded after every agent reply that changes it.
    SceneModel {
        id: scene
    }

    Connections {
        target: agent
        function onReplyReceived(requestId, text) {
            chat.append(1, text)   // ChatPanel role 1 = Assistant
        }
        function onErrorReceived(message) {
            chat.append(2, message) // role 2 = System
        }
        function onSceneReady(path) {
            scene.load(path)
        }
    }

    Component.onCompleted: {
        agent.start(pythonInterpreter)   // set in main.cpp from AI3D_PYTHON, default "python"
        blender.probe()
        scene.load(agent.workspaceScenePath())   // show the last saved scene, if any
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        TitleBar {
            Layout.fillWidth: true
            window: win
            title: "AI 3D Studio"
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 1

            ChatPanel {
                Layout.preferredWidth: 340
                Layout.minimumWidth: 260
                Layout.fillHeight: true
                model: chat
                agentRunning: agent.running
                onSendRequested: function (text) {
                    chat.append(0, text)   // role 0 = User
                    agent.sendChat(text)
                }
            }

            ViewportPanel {
                id: viewport
                sceneModel: scene
                Layout.fillWidth: true
                Layout.fillHeight: true
                onChatRequested: function (text) {
                    chat.append(0, text)
                    agent.sendChat(text)
                }
            }
        }

        StatusBar {
            Layout.fillWidth: true
            agentRunning: agent.running
            agentStatus: agent.lastStatus
            blenderVersion: blender.available ? blender.version : ""
            blenderFound: blender.available
        }
    }
}
