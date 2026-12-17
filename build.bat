@echo off
rem Builds AI 3D Studio (Qt 6.12.1 mingw_64, CMake + Ninja) into .\build, runs the C++ tests, and launches the app.
rem   build.bat            build, test, launch (runs setup-kaggle.bat first if the Kaggle variables are missing)
rem   build.bat nolaunch   build and test only
rem   build.bat nopause    skip the final "press any key" wait (for scripted runs)
rem A running AI 3D Studio is closed before the build so its .exe can be replaced (same as Motiva's build script).
rem Override the Qt root with QT_ROOT if Qt is installed somewhere other than C:\Qt.

setlocal enabledelayedexpansion
cd /d "%~dp0"

set "NOLAUNCH="
set "NOPAUSE="
for %%A in (%*) do (
    if /i "%%A"=="nolaunch" set "NOLAUNCH=1"
    if /i "%%A"=="nopause" set "NOPAUSE=1"
)

if not defined QT_ROOT set "QT_ROOT=C:\Qt"
set "QT_KIT=%QT_ROOT%\6.12.1\mingw_64"
set "MINGW=%QT_ROOT%\Tools\mingw1510_64"
set "CMAKE_BIN=%QT_ROOT%\Tools\CMake_64\bin"
set "NINJA_DIR=%QT_ROOT%\Tools\Ninja"
if not exist "%QT_KIT%\bin\Qt6Core.dll" (
    echo Qt 6.12.1 mingw_64 not found at %QT_KIT%. Set QT_ROOT to the folder that holds Tools and 6.12.1.
    goto :failed
)
if not exist "%MINGW%\bin\g++.exe" (
    echo MinGW not found at %MINGW%.
    goto :failed
)
set "PATH=%QT_KIT%\bin;%MINGW%\bin;%CMAKE_BIN%;%NINJA_DIR%;%PATH%"

rem --- Kaggle: the app runs image-to-3D on Kaggle only when both variables are set.
call :check_kaggle
if defined KAGGLE_MISSING (
    echo Kaggle is not set up yet. Running setup-kaggle.bat ...
    call "%~dp0setup-kaggle.bat"
    call :check_kaggle
    if defined KAGGLE_MISSING echo Kaggle variables are still missing; the app will use the public Space instead.
)

rem --- Close a running app so its .exe can be replaced.
taskkill /F /IM ai3dstudio.exe >nul 2>&1

echo.
echo Configuring build ...
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Debug "-DCMAKE_PREFIX_PATH=%QT_KIT:\=/%" "-DCMAKE_CXX_COMPILER=%MINGW:\=/%/bin/g++.exe" || goto :failed

echo.
echo Building ...
cmake --build build || goto :failed

echo.
echo Running C++ tests ...
ctest --test-dir build --output-on-failure || goto :failed

echo.
echo BUILD OK
if defined NOLAUNCH goto :done
echo Launching build\ai3dstudio.exe
powershell -NoProfile -Command "Start-Process -FilePath '%~dp0build\ai3dstudio.exe' -WorkingDirectory '%~dp0build'"
goto :done

:check_kaggle
set "KAGGLE_MISSING="
if not defined KAGGLE_USERNAME set "KAGGLE_MISSING=1"
if not defined KAGGLE_API_TOKEN set "KAGGLE_MISSING=1"
rem Variables saved by setup-kaggle.bat are read from the user environment, not from this process.
if defined KAGGLE_MISSING (
    for /f "usebackq delims=" %%V in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('KAGGLE_USERNAME','User')"`) do set "KAGGLE_USERNAME=%%V"
    for /f "usebackq delims=" %%V in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN','User')"`) do set "KAGGLE_API_TOKEN=%%V"
    set "KAGGLE_MISSING="
    if not defined KAGGLE_USERNAME set "KAGGLE_MISSING=1"
    if not defined KAGGLE_API_TOKEN set "KAGGLE_MISSING=1"
)
exit /b 0

:failed
echo.
echo BUILD FAILED. If the linker could not write ai3dstudio.exe, close the running app and run this again.
if defined NOPAUSE exit /b 1
pause
exit /b 1

:done
if defined NOPAUSE exit /b 0
pause
exit /b 0
