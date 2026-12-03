@echo off
chcp 936 >nul
cd /d "%~dp0"

if exist "dist\WildCodeToolbox.exe" (
    start "" "dist\WildCodeToolbox.exe" --app space_watch
    exit /b 0
)
set "PY=py -3.12"
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 set "PY=python"
start "" %PY% main.py --app space_watch
exit /b 0
