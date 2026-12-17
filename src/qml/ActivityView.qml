import QtQuick
import QtQuick.Controls
import AI3DStudio

// Agent activity timeline: requests still running (live phases) above the recorded steps
// of the selected session, newest first.
ListView {
    id: root
    required property SessionPlayback playback
    required property LiveActivity live

    function entries() {
        const running = root.live.runs.map(function (run) {
            return { running: true, title: "Running now", time: "",
                     request: run.request, phases: run.phases, reply: "" }
        })
        const recorded = root.playback.steps.map(function (step) {
            return { running: false, title: "Step " + step.step, time: step.time.replace("T", "  "),
                     request: step.request, phases: step.phases, reply: step.reply }
        })
        return running.concat(recorded.reverse())
    }

    clip: true
    spacing: 4
    model: entries()
    ScrollBar.vertical: ScrollBar { }

    Label {
        anchors.left: parent.left
        anchors.right: parent.right
        visible: root.count === 0
        text: "No agent activity yet."
        wrapMode: Text.Wrap
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: 12
    }

    delegate: Rectangle {
        id: card
        required property var modelData
        width: root.width
        height: body.implicitHeight + 12
        radius: Theme.radius
        color: "transparent"
        border.color: modelData.running ? Theme.accent : Theme.border

        Column {
            id: body
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 6
            spacing: 4

            Text {
                width: parent.width
                text: card.modelData.title + (card.modelData.time ? "  ·  " + card.modelData.time : "")
                wrapMode: Text.Wrap
                color: card.modelData.running ? Theme.accent : Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }
            Text {
                width: parent.width
                text: card.modelData.request
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: 12
            }
            Repeater {
                model: card.modelData.phases
                delegate: Row {
                    id: phaseRow
                    required property var modelData
                    width: body.width
                    spacing: 6
                    Text {
                        width: 58
                        text: phaseRow.modelData.phase
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: phaseRow.modelData.phase === "ITERATE" ? Theme.danger : Theme.success
                        font.family: Theme.fontFamily
                        font.pixelSize: 10
                        font.bold: true
                    }
                    Text {
                        width: phaseRow.width - 64
                        text: phaseRow.modelData.text
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                    }
                }
            }
            Text {
                width: parent.width
                visible: text.length > 0
                text: card.modelData.reply
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 6
                elide: Text.ElideRight
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }
        }
    }
}
