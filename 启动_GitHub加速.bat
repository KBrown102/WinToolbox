@echo off
chcp 936 >nul
cd /d "%~dp0"
title 需要管理员权限
net session >nul 2>nul
if errorlevel 1 (
    echo 正在申请管理员权限 ...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

if exist "dist\WildCodeToolbox.exe" (
    start "" "dist\WildCodeToolbox.exe" --app github_accel
    exit /b 0
)
set "PY=py -3.12"
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 set "PY=python"
start "" %PY% main.py --app github_accel
exit /b 0
