import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// Custom title bar for the frameless window: drag to move, window buttons on the right.
Rectangle {
    id: bar
    required property Window window
    property string title: ""

    height: Theme.titleBarHeight
    color: Theme.bgPanel

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Theme.border
    }

    // Drag area (behind the controls).
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: function (mouse) { bar.window.startSystemMove() }
        onDoubleClicked: bar.window.visibility === Window.Maximized
                         ? bar.window.showNormal() : bar.window.showMaximized()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        spacing: 8

        Rectangle {
            Layout.preferredWidth: 10
            Layout.preferredHeight: 10
            radius: 5
            color: Theme.accent
        }

        Label {
            text: bar.title
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: 13
            font.bold: true
        }

        Item { Layout.fillWidth: true }

        Repeater {
            model: [
                { glyph: "–", action: "min" },
                { glyph: "□", action: "max" },
                { glyph: "✕", action: "close" }
            ]
            delegate: Rectangle {
                required property var modelData
                Layout.preferredWidth: 46
                Layout.fillHeight: true
                color: hover.containsMouse
                       ? (modelData.action === "close" ? Theme.danger : Theme.bgElevated)
                       : "transparent"

                Text {
                    anchors.centerIn: parent
                    text: modelData.glyph
                    color: Theme.textPrimary
                    font.pixelSize: 12
                }
                MouseArea {
                    id: hover
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        if (modelData.action === "min") bar.window.showMinimized()
                        else if (modelData.action === "max")
                            bar.window.visibility === Window.Maximized
                                ? bar.window.showNormal() : bar.window.showMaximized()
                        else Qt.quit()
                    }
                }
            }
        }
    }
}
