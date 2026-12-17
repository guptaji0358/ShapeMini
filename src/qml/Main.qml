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

    // Recorded-step playback (workspace/sessions/). Read-only; shares the live view's SceneModel.
    SessionPlayback {
        id: playback
        scene: scene
        liveScenePath: agent.workspaceScenePath()
    }

    // Requests in flight, for the activity timeline.
    LiveActivity {
        id: liveActivity
    }

    function sendToAgent(text) {
        chat.append(0, text)   // role 0 = User
        liveActivity.begin(agent.sendChat(text), text)
    }

    // The agent writes the step recording right after its reply, so re-read a moment later.
    Timer {
        id: historyRefresh
        interval: 800
        onTriggered: playback.refresh()
    }

    Connections {
        target: agent
        function onProgressReceived(requestId, phase, text) {
            liveActivity.addPhase(requestId, phase, text)
        }
        function onRunningChanged() {
            if (!agent.running)
                liveActivity.clear()
        }
        function onReplyReceived(requestId, text) {
            liveActivity.finish(requestId)
            chat.append(1, text)   // ChatPanel role 1 = Assistant
            historyRefresh.restart()
        }
        function onErrorReceived(message) {
            chat.append(2, message) // role 2 = System
        }
        function onSceneReady(path) {
            playback.showLiveScene(path)
        }
    }

    Component.onCompleted: {
        agent.start(pythonInterpreter)   // set in main.cpp from AI3D_PYTHON, default "python"
        blender.probe()
        // Default: models from an earlier session are cleared at startup. Set
        // "keep_models_on_close": true in workspace/settings.json to keep them.
        if (!agent.keepModelsOnClose())
            agent.clearLiveScene()
        scene.load(agent.workspaceScenePath())   // empty unless the scene was kept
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
                agentBridge: agent
                onSendRequested: function (text) { win.sendToAgent(text) }
            }

            ViewportPanel {
                id: viewport
                sceneModel: scene
                playback: playback
                live: liveActivity
                Layout.fillWidth: true
                Layout.fillHeight: true
                onChatRequested: function (text) { win.sendToAgent(text) }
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
