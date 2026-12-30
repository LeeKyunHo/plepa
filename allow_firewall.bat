@echo off
chcp 65001 > nul
cd /d "%~dp0"
set "PLEPA_PORT=8080"
if exist "folder.env" for /f "usebackq eol=# tokens=1,* delims==" %%A in ("folder.env") do set "%%A=%%B"
echo [PLEPA] 포트 %PLEPA_PORT% 방화벽 인바운드 규칙 등록 중... (관리자 권한 필요)
netsh advfirewall firewall add rule name="PLEPA Mobile Gallery %PLEPA_PORT%" dir=in action=allow protocol=TCP localport=%PLEPA_PORT%
echo.
echo 위에 "확인됨"이 보이면 완료입니다. 아무 키나 누르면 창이 닫힙니다.
pause
