cmake_minimum_required(VERSION 3.26)

project(AI3DStudio VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Concurrent Gui Qml Quick Quick3D QuickControls2 Test)

qt_standard_project_setup(REQUIRES 6.8)

enable_testing()

add_subdirectory(src)
add_subdirectory(tests)
