# PLEPA 원격(외부망) 접속 런처
# 토큰 인증 확인 후 NiceGUI 서버(8080)와 Cloudflare Quick Tunnel을 기동합니다 (실제 처리: start_remote.py).
# 사용법: 루트에서 `powershell -ExecutionPolicy Bypass -File scripts\start_remote.ps1`
# 주의: Quick Tunnel URL은 실행할 때마다 새로 발급됩니다.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$Cf = Join-Path $Root "cloudflared.exe"

if (-not (Test-Path $Cf)) {
    Write-Host "[설치] cloudflared.exe 다운로드 중..."
    Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $Cf
}

& $Py (Join-Path $PSScriptRoot "start_remote.py")
exit $LASTEXITCODE
