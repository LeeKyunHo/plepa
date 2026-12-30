@echo off
chcp 65001 > nul
cd /d "%~dp0"
set "PLEPA_PORT=8080"
set "PLEPA_PYTHON="
if exist "folder.env" for /f "usebackq eol=# tokens=1,* delims==" %%A in ("folder.env") do set "%%A=%%B"
if exist ".venv\Scripts\python.exe" set "PLEPA_PYTHON=.venv\Scripts\python.exe"
if not exist "%PLEPA_PYTHON%" set "PLEPA_PYTHON=python"

echo ======================================================
echo   [PLEPA] ANIMA Asset Studio GUI
echo   URL: http://127.0.0.1:%PLEPA_PORT%
echo ======================================================

netstat -ano | findstr /C:":%PLEPA_PORT% " | findstr "LISTENING" > nul
if %errorlevel%==0 (
    echo [INFO] Port %PLEPA_PORT% is already in use - GUI server is already running.
    echo [INFO] Opening browser only.
    start "" http://127.0.0.1:%PLEPA_PORT%
    pause
    exit /b 0
)

"%PLEPA_PYTHON%" plepa_gui\app.py

pause
