@echo off
rem Stores the Kaggle username and API token for AI 3D Studio as user environment variables.
rem The app reads KAGGLE_USERNAME and KAGGLE_API_TOKEN to run image-to-3D on your Kaggle GPU.
rem Create the token at https://www.kaggle.com/settings/api (Create New Token). The token is typed hidden
rem and is not written to any file in this project. Run this again to replace the values.
rem build.bat runs this script automatically when the variables are missing.

setlocal enabledelayedexpansion
echo Kaggle setup for AI 3D Studio
echo.
set "KU="
set /p "KU=Kaggle username: "
if not defined KU (
    echo No username entered. Nothing was changed.
    exit /b 1
)
set "KT="
for /f "usebackq delims=" %%T in (`powershell -NoProfile -Command "$s = Read-Host 'Kaggle API token (hidden)' -AsSecureString; [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))"`) do set "KT=%%T"
if not defined KT (
    echo No token entered. Nothing was changed.
    exit /b 1
)

rem Pass the values through the environment so no quoting problems can affect the token.
set "KAGGLE_SETUP_USER=!KU!"
set "KAGGLE_SETUP_TOKEN=!KT!"
powershell -NoProfile -Command "[Environment]::SetEnvironmentVariable('KAGGLE_USERNAME', $env:KAGGLE_SETUP_USER, 'User'); [Environment]::SetEnvironmentVariable('KAGGLE_API_TOKEN', $env:KAGGLE_SETUP_TOKEN, 'User')"
if errorlevel 1 (
    echo Could not save the variables.
    exit /b 1
)
echo.
echo Saved KAGGLE_USERNAME and KAGGLE_API_TOKEN for your Windows user.
echo Close and reopen AI 3D Studio so it picks them up.
exit /b 0
