@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo ======================================================
echo   [PLEPA] ANIMA Asset Studio GUI
echo   URL: http://127.0.0.1:8090
echo ======================================================

netstat -ano | findstr /C:":8090 " | findstr "LISTENING" > nul
if %errorlevel%==0 (
    echo [INFO] Port 8090 is already in use - GUI server is already running.
    echo [INFO] Opening browser only.
    start "" http://127.0.0.1:8090
    pause
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" plepa_gui\app.py
) else if exist "..\plepa\.venv\Scripts\python.exe" (
    "..\plepa\.venv\Scripts\python.exe" plepa_gui\app.py
) else (
    python plepa_gui\app.py
)

pause
