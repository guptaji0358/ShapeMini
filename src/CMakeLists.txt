qt_add_executable(ai3dstudio
    app/main.cpp
)

# Singleton flag must be set before qt_add_qml_module, otherwise Theme is not registered
# and every Theme.* colour is undefined (found 2026-12-15: white panels, invisible text).
set_source_files_properties(qml/Theme.qml PROPERTIES QT_QML_SINGLETON_TYPE TRUE)

# C++ types exposed to QML (QML_ELEMENT) must be listed in SOURCES of the QML module,
# otherwise the generated type registration cannot see them.
qt_add_qml_module(ai3dstudio
    URI AI3DStudio
    VERSION 1.0
    SOURCES
        core/AgentProtocol.h core/AgentProtocol.cpp
        core/AgentBridge.h core/AgentBridge.cpp
        core/ChatModel.h core/ChatModel.cpp
        core/LiveActivity.h core/LiveActivity.cpp
        core/BlenderBackend.h core/BlenderBackend.cpp
        viewport/ViewportItem.h viewport/ViewportItem.cpp
        viewport/SceneModel.h viewport/SceneModel.cpp
        viewport/SessionPlayback.h viewport/SessionPlayback.cpp
    QML_FILES
        qml/Main.qml
        qml/Theme.qml
        qml/TitleBar.qml
        qml/ChatPanel.qml
        qml/ViewportPanel.qml
        qml/StatusBar.qml
        qml/HistoryPanel.qml
        qml/ActivityView.qml
        qml/ScreenshotView.qml
        qml/TaskControls.qml
)


# The generated QML registration includes type headers by bare name.
target_include_directories(ai3dstudio PRIVATE core viewport)

target_link_libraries(ai3dstudio PRIVATE
    Qt6::Core
    Qt6::Concurrent
    Qt6::Gui
    Qt6::Qml
    Qt6::Quick
    Qt6::Quick3D
    Qt6::QuickControls2
)

set_target_properties(ai3dstudio PROPERTIES
    WIN32_EXECUTABLE TRUE
)

# Qt runtime deployment is run by hand with windeployqt for now.
install(TARGETS ai3dstudio RUNTIME DESTINATION bin)
