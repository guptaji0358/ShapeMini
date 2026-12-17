qt_add_executable(tst_chatmodel
    tst_chatmodel.cpp
    ../src/core/ChatModel.h ../src/core/ChatModel.cpp
)

target_include_directories(tst_chatmodel PRIVATE ../src)

target_link_libraries(tst_chatmodel PRIVATE Qt6::Core Qt6::Qml Qt6::Test)

add_test(NAME tst_chatmodel COMMAND tst_chatmodel)

qt_add_executable(tst_agentprotocol
    tst_agentprotocol.cpp
    ../src/core/AgentProtocol.h ../src/core/AgentProtocol.cpp
)

target_include_directories(tst_agentprotocol PRIVATE ../src)

target_link_libraries(tst_agentprotocol PRIVATE Qt6::Core Qt6::Test)

add_test(NAME tst_agentprotocol COMMAND tst_agentprotocol)

qt_add_executable(tst_sessionplayback
    tst_sessionplayback.cpp
    ../src/viewport/SceneModel.h ../src/viewport/SceneModel.cpp
    ../src/viewport/SessionPlayback.h ../src/viewport/SessionPlayback.cpp
)

target_include_directories(tst_sessionplayback PRIVATE ../src)

target_link_libraries(tst_sessionplayback PRIVATE Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick3D Qt6::Test)

add_test(NAME tst_sessionplayback COMMAND tst_sessionplayback)

qt_add_executable(tst_liveactivity
    tst_liveactivity.cpp
    ../src/core/LiveActivity.h ../src/core/LiveActivity.cpp
)

target_include_directories(tst_liveactivity PRIVATE ../src)

target_link_libraries(tst_liveactivity PRIVATE Qt6::Core Qt6::Qml Qt6::Test)

add_test(NAME tst_liveactivity COMMAND tst_liveactivity)

qt_add_executable(tst_sceneanimation
    tst_sceneanimation.cpp
    ../src/viewport/SceneModel.h ../src/viewport/SceneModel.cpp
)

target_include_directories(tst_sceneanimation PRIVATE ../src)

target_link_libraries(tst_sceneanimation PRIVATE Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick3D Qt6::Test)

add_test(NAME tst_sceneanimation COMMAND tst_sceneanimation)
