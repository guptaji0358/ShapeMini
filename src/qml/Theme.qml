pragma Singleton
import QtQuick

// Single source of dark-theme tokens for the whole shell.
QtObject {
    readonly property color bgWindow: "#0e0f12"
    readonly property color bgPanel: "#16181d"
    readonly property color bgElevated: "#1d2027"
    readonly property color bgInput: "#101216"
    readonly property color border: "#2a2e37"
    readonly property color textPrimary: "#e6e8ec"
    readonly property color textSecondary: "#9aa1ad"
    readonly property color textMuted: "#646b78"
    readonly property color accent: "#4f8cff"
    readonly property color accentHover: "#6b9fff"
    readonly property color userBubble: "#23406e"
    readonly property color assistantBubble: "#1f222a"
    readonly property color danger: "#d94f4f"
    readonly property color success: "#5fc46a"

    readonly property int radius: 8
    readonly property int spacing: 10
    readonly property int titleBarHeight: 36
    readonly property int statusBarHeight: 24
    readonly property string fontFamily: "Segoe UI"
}
