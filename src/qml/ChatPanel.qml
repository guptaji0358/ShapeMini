import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// Chat Mode panel. Messages come from the ChatModel (kind: 0 user, 1 assistant, 2 system).
Rectangle {
    id: panel
    property var model
    property bool agentRunning: false
    property var agentBridge: null
    signal sendRequested(string text)

    color: Theme.bgPanel

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spacing
        spacing: Theme.spacing

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "Chat"
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: 15
                font.bold: true
            }
            Item { Layout.fillWidth: true }
            Label {
                text: panel.agentRunning ? "agent online" : "agent offline"
                color: panel.agentRunning ? Theme.success : Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: panel.model
            onCountChanged: positionViewAtEnd()

            delegate: Item {
                id: row
                required property int kind
                required property string text
                required property string time
                width: list.width
                height: bubble.height

                Rectangle {
                    id: bubble
                    width: Math.min(parent.width * 0.85, msg.implicitWidth + 24)
                    height: msg.implicitHeight + 16
                    radius: Theme.radius
                    anchors.right: kind === 0 ? parent.right : undefined
                    anchors.left: kind === 0 ? undefined : parent.left
                    color: kind === 0 ? Theme.userBubble
                         : kind === 2 ? "transparent" : Theme.assistantBubble
                    border.width: kind === 2 ? 1 : 0
                    border.color: Theme.danger

                    Text {
                        id: msg
                        x: 12
                        y: 8
                        width: bubble.width - 24
                        text: row.text
                        wrapMode: Text.Wrap
                        color: kind === 2 ? Theme.danger : Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: 13
                    }
                }
            }
        }

        TaskControls {
            Layout.fillWidth: true
            agent: panel.agentBridge
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            TextField {
                id: input
                Layout.fillWidth: true
                placeholderText: "Describe what to model..."
                color: Theme.textPrimary
                placeholderTextColor: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: 13
                background: Rectangle {
                    radius: Theme.radius
                    color: Theme.bgInput
                    border.color: input.activeFocus ? Theme.accent : Theme.border
                }
                onAccepted: send()
            }

            Button {
                text: "Send"
                enabled: input.text.trim().length > 0
                contentItem: Text {
                    text: parent.text
                    color: parent.enabled ? "white" : Theme.textMuted
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    font.family: Theme.fontFamily
                    font.pixelSize: 13
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: parent.enabled ? Theme.accent : Theme.bgElevated
                }
                onClicked: send()
            }
        }
    }

    function send() {
        const t = input.text.trim()
        if (t.length === 0)
            return
        panel.sendRequested(t)
        input.clear()
    }
}
