import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// Bottom status strip: agent runtime state and Blender backend detection.
Rectangle {
    id: bar
    property bool agentRunning: false
    property string agentStatus: ""
    property string blenderVersion: ""
    property bool blenderFound: false

    height: Theme.statusBarHeight
    color: Theme.bgPanel

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: 1
        color: Theme.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 18

        Label {
            text: "Agent: " + (bar.agentRunning ? "running" : "stopped")
                  + (bar.agentStatus.length > 0 ? " — " + bar.agentStatus : "")
            color: bar.agentRunning ? Theme.success : Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: 11
        }

        Item { Layout.fillWidth: true }

        Label {
            text: bar.blenderFound
                  ? "Blender " + bar.blenderVersion
                  : "Blender: not found (set BLENDER_EXE)"
            color: bar.blenderFound ? Theme.textSecondary : Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: 11
        }
    }
}
