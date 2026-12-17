import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// Side panel for the recorded sessions, with three tabs: the steps (selecting one with a recorded
// scene shows it in the live view), the agent activity timeline, and the screenshot history.
Rectangle {
    id: root
    required property SessionPlayback playback
    required property LiveActivity live
    property int currentTab: 0
    signal screenshotRequested(string source, string caption)

    color: Theme.bgPanel
    border.color: Theme.border

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 8
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "History"
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: 13
                font.bold: true
                Layout.fillWidth: true
            }
            Button {
                id: refreshButton
                text: "Refresh"
                padding: 4
                font.family: Theme.fontFamily
                font.pixelSize: 11
                contentItem: Text {
                    text: refreshButton.text
                    color: Theme.textPrimary
                    font: refreshButton.font
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: refreshButton.hovered ? Theme.bgElevated : "transparent"
                    border.color: Theme.border
                }
                onClicked: root.playback.refresh()
            }
        }

        ComboBox {
            id: sessionBox
            Layout.fillWidth: true
            visible: root.playback.sessions.length > 0
            model: root.playback.sessions
            font.family: Theme.fontFamily
            font.pixelSize: 12
            palette.text: Theme.textPrimary
            palette.buttonText: Theme.textPrimary
            palette.button: Theme.bgElevated
            palette.window: Theme.bgElevated
            palette.base: Theme.bgElevated
            palette.light: Theme.border
            palette.midlight: Theme.border
            palette.mid: Theme.border
            palette.dark: Theme.textSecondary
            palette.highlightedText: Theme.textPrimary
            onActivated: function (index) { root.playback.sessionId = root.playback.sessions[index] }

            // Re-assert the index: a new model resets it, and refresh() can change the selection.
            function sync() { currentIndex = root.playback.sessions.indexOf(root.playback.sessionId) }
            Component.onCompleted: sync()
            onModelChanged: Qt.callLater(sync)
            Connections {
                target: root.playback
                function onSessionIdChanged() { sessionBox.sync() }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: root.playback.sessions.length === 0
            text: "No recorded sessions yet."
            wrapMode: Text.Wrap
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: 12
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: ["Steps", "Activity", "Screenshots"]
                delegate: Button {
                    id: tabButton
                    required property string modelData
                    required property int index
                    Layout.fillWidth: true
                    text: modelData
                    padding: 4
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    contentItem: Text {
                        text: tabButton.text
                        color: Theme.textPrimary
                        font: tabButton.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: tabButton.hovered || root.currentTab === tabButton.index
                               ? Theme.bgElevated : "transparent"
                        border.color: root.currentTab === tabButton.index ? Theme.accent : Theme.border
                    }
                    onClicked: root.currentTab = index
                }
            }
        }

        ActivityView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.currentTab === 1
            playback: root.playback
            live: root.live
        }

        ScreenshotView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.currentTab === 2
            playback: root.playback
            onScreenshotRequested: function (source, caption) { root.screenshotRequested(source, caption) }
        }

        ListView {
            id: stepList
            visible: root.currentTab === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 4
            model: root.playback.steps
            ScrollBar.vertical: ScrollBar { }

            delegate: Rectangle {
                id: row
                required property var modelData
                readonly property bool current: root.playback.activeStep === modelData.step
                                                && root.playback.activeSession === root.playback.sessionId
                width: stepList.width
                height: rowText.implicitHeight + 12
                radius: Theme.radius
                color: current ? Theme.userBubble
                               : (rowMouse.containsMouse && modelData.hasScene ? Theme.bgElevated : "transparent")
                border.color: current ? Theme.accent : Theme.border
                opacity: modelData.hasScene ? 1 : 0.5

                Column {
                    id: rowText
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 6
                    spacing: 2
                    Text {
                        width: parent.width
                        text: "Step " + row.modelData.step
                              + (row.modelData.hasScene ? "" : "  ·  no 3D scene")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                    }
                    Text {
                        width: parent.width
                        text: row.modelData.request
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: 12
                    }
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    enabled: row.modelData.hasScene
                    onClicked: root.playback.showStep(row.modelData.step)
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: text.length > 0
            text: root.playback.error
            wrapMode: Text.Wrap
            color: Theme.danger
            font.family: Theme.fontFamily
            font.pixelSize: 11
        }

        Button {
            id: liveButton
            Layout.fillWidth: true
            visible: root.playback.active
            text: "Back to current scene"
            padding: 6
            font.family: Theme.fontFamily
            font.pixelSize: 12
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
    }
}
