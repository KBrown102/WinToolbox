@echo off
chcp 936 >nul
cd /d "%~dp0"
where pythonw >nul 2>nul
if errorlevel 1 goto nopy
start "" pythonw "%~dp0webui\app.py"
exit /b 0
:nopy
echo 找不到 pythonw，先把 Python 加到 PATH 再跑。
pause
exit /b 1
