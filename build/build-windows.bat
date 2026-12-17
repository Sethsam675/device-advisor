@echo off
REM ============================================================
REM  Build Device Advisor into a standalone Windows .exe
REM  Run this ON Windows, from the repo ROOT folder, e.g.:
REM      build\build-windows.bat
REM  Requirements: Python 3.8+ on PATH (python --version).
REM ============================================================

cd /d "%~dp0.."

echo === Installing / updating PyInstaller ===
python -m pip install --upgrade pyinstaller
if errorlevel 1 goto :err

echo.
echo === Building DeviceAdvisor.exe ===
REM --add-data bundles the web app inside the exe (served from memory on launch).
REM Add  --icon build\icon.ico  here once you have an icon file.
python -m PyInstaller --onefile --name DeviceAdvisor --add-data "index.html;." agent\device-agent.py
if errorlevel 1 goto :err

echo.
echo ============================================================
echo  Done.  Your app is:   dist\DeviceAdvisor.exe
echo.
echo  Double-click it to start the agent and open the app.
echo.
echo  For ADB / Fastboot reads, put adb.exe, fastboot.exe and
echo  their DLLs either next to DeviceAdvisor.exe, or in a
echo  "platform-tools" folder beside it.
echo ============================================================
goto :eof

:err
echo.
echo BUILD FAILED. Check that Python and pip are installed and on PATH.
exit /b 1
