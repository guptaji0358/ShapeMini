import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import AI3DStudio

// Custom frameless shell: own title bar, chat panel beside the 3D viewport, status bar.
Window {
    id: win
    width: 1360
    height: 820
    minimumWidth: 960
    minimumHeight: 600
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

    Connections {
        target: agent
        function onReplyReceived(requestId, text) {
            chat.append(1, text)   // ChatPanel role 1 = Assistant
        }
        function onErrorReceived(message) {
            chat.append(2, message) // role 2 = System
        }
    }

    Component.onCompleted: {
        agent.start(pythonInterpreter)   // set in main.cpp from AI3D_PYTHON, default "python"
        blender.probe()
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
                Layout.preferredWidth: 380
                Layout.minimumWidth: 300
                Layout.fillHeight: true
                model: chat
                agentRunning: agent.running
                onSendRequested: function (text) {
                    chat.append(0, text)   // role 0 = User
                    agent.sendChat(text)
                }
            }

            ViewportPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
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
