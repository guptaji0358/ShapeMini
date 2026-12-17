import QtQuick
import QtQuick.Controls
import AI3DStudio

// Screenshot history: the renders recorded for the selected session's steps, newest first.
ListView {
    id: root
    required property SessionPlayback playback
    signal screenshotRequested(string source, string caption)

    clip: true
    spacing: 6
    model: root.playback.steps.filter(function (step) { return step.screenshot !== "" }).reverse()
    ScrollBar.vertical: ScrollBar { }

    Label {
        anchors.left: parent.left
        anchors.right: parent.right
        visible: root.count === 0
        text: "No screenshots were recorded in this session."
        wrapMode: Text.Wrap
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: 12
    }

    delegate: Rectangle {
        id: card
        required property var modelData
        readonly property string caption: "Step " + modelData.step + "  ·  " + modelData.request
        width: root.width
        height: body.implicitHeight + 12
        radius: Theme.radius
        color: mouse.containsMouse ? Theme.bgElevated : "transparent"
        border.color: Theme.border

        Column {
            id: body
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 6
            spacing: 4

            Image {
                width: parent.width
                height: width * 0.625
                source: card.modelData.screenshot
                sourceSize.width: 512
                fillMode: Image.PreserveAspectFit
                asynchronous: true
            }
            Text {
                width: parent.width
                text: card.caption
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }
        }

        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: root.screenshotRequested(card.modelData.screenshot, card.caption)
        }
    }
}
