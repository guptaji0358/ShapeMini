qt_add_executable(ai3dstudio
    app/main.cpp
)

# C++ types exposed to QML (QML_ELEMENT) must be listed in SOURCES of the QML module,
# otherwise the generated type registration cannot see them.
qt_add_qml_module(ai3dstudio
    URI AI3DStudio
    VERSION 1.0
    SOURCES
        core/AgentBridge.h core/AgentBridge.cpp
        core/ChatModel.h core/ChatModel.cpp
        core/BlenderBackend.h core/BlenderBackend.cpp
        viewport/ViewportItem.h viewport/ViewportItem.cpp
    QML_FILES
        qml/Main.qml
        qml/Theme.qml
        qml/TitleBar.qml
        qml/ChatPanel.qml
        qml/ViewportPanel.qml
        qml/StatusBar.qml
)

set_source_files_properties(qml/Theme.qml PROPERTIES QT_QML_SINGLETON_TYPE TRUE)

# The generated QML registration includes type headers by bare name.
target_include_directories(ai3dstudio PRIVATE core viewport)

target_link_libraries(ai3dstudio PRIVATE
    Qt6::Core
    Qt6::Concurrent
    Qt6::Gui
    Qt6::Qml
    Qt6::Quick
    Qt6::QuickControls2
)

set_target_properties(ai3dstudio PROPERTIES
    WIN32_EXECUTABLE TRUE
)

# Qt runtime deployment is run by hand with windeployqt for now.
install(TARGETS ai3dstudio RUNTIME DESTINATION bin)
