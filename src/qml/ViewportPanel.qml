import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import AI3DStudio

// 3D viewport area: header with view info, the custom ViewportItem, and an empty-state overlay.
Rectangle {
    color: Theme.bgWindow

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 32
            color: Theme.bgPanel

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                Label {
                    text: "Viewport"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: 13
                    font.bold: true
                }
                Item { Layout.fillWidth: true }
                Label {
                    text: "Perspective  ·  Grid placeholder"
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ViewportItem {
                anchors.fill: parent
            }

            Label {
                anchors.centerIn: parent
                text: "No model yet. Ask in the chat to create one."
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: 14
            }
        }
    }
}
