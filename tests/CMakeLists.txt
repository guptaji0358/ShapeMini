qt_add_executable(tst_chatmodel
    tst_chatmodel.cpp
    ../src/core/ChatModel.h ../src/core/ChatModel.cpp
)

target_include_directories(tst_chatmodel PRIVATE ../src)

target_link_libraries(tst_chatmodel PRIVATE Qt6::Core Qt6::Qml Qt6::Test)

add_test(NAME tst_chatmodel COMMAND tst_chatmodel)
