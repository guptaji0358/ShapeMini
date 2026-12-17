import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// Pause, resume, interrupt and manual takeover for the agent's running task.
// agent is the AgentBridge; its taskState decides which buttons are shown.
Rectangle {
    id: root
    property var agent: null
    readonly property string taskState: agent ? agent.taskState : "idle"
    readonly property bool busy: taskState === "running" || taskState === "pausing" || taskState === "paused"

    visible: agent !== null && agent.running
    implicitHeight: column.implicitHeight + 12
    radius: Theme.radius
    color: taskState === "idle" ? "transparent" : Theme.bgElevated
    border.color: taskState === "manual" ? Theme.accent : Theme.border
    border.width: taskState === "idle" ? 0 : 1

    ColumnLayout {
        id: column
        x: 6
        y: 6
        width: parent.width - 12
        spacing: 6

        Text {
            Layout.fillWidth: true
            visible: text !== ""
            text: ({
                "running": "Agent is working",
                "pausing": "Pausing after the current step…",
                "paused": "Paused",
                "interrupting": "Interrupting…",
                "manual": "You have control of the scene"
            })[root.taskState] || ""
            wrapMode: Text.Wrap
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: 11
        }

        Flow {
            Layout.fillWidth: true
            spacing: 6

            Repeater {
                model: [
                    { label: "Pause", action: "pause", shown: root.taskState === "running" },
                    { label: "Resume", action: "resume",
                      shown: root.taskState === "paused" || root.taskState === "pausing" },
                    { label: "Interrupt", action: "interrupt", shown: root.busy },
                    { label: "Take over", action: "takeover", shown: root.busy || root.taskState === "idle" },
                    { label: "Hand back", action: "handback", shown: root.taskState === "manual" }
                ]
                delegate: Button {
                    id: button
                    required property var modelData
                    visible: modelData.shown
                    text: modelData.label
                    padding: 5
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    contentItem: Text {
                        text: button.text
                        color: Theme.textPrimary
                        font: button.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: button.hovered ? Theme.bgInput : "transparent"
                        border.color: button.modelData.action === "handback" ? Theme.accent : Theme.border
                    }
                    onClicked: root.agent.sendControl(modelData.action)
                }
            }
        }
    }
}
