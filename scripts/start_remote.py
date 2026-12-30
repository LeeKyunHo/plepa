"""
scripts/start_remote.py
NiceGUI 서버(folder.env의 포트)와 Cloudflare Quick Tunnel을 기동하고 모바일 접속 링크를 반환합니다.
"""

import os
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plepa_engine.folder_env import FOLDER_NAME, GUI_PORT, folder_python  # noqa: E402

PY = folder_python()
CF = ROOT / "cloudflared.exe"


def is_port_open(port: int = GUI_PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _http_status(url: str, token: str = "") -> int:
    """상태 코드를 반환합니다 (연결 실패 시 0). 토큰은 URL이 아닌 헤더로만 전달합니다."""
    req = urllib.request.Request(url, headers={"X-Plepa-Token": token} if token else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0


def find_auth_problem(token: str, base_url: str = f"http://127.0.0.1:{GUI_PORT}") -> str:
    """터널을 열어도 안전한지 확인하고, 문제가 있으면 사유를 반환합니다 (안전하면 빈 문자열)."""
    if not token:
        return f"이미 실행 중인 {GUI_PORT} 서버의 접속 토큰을 알 수 없습니다."
    if _http_status(f"{base_url}/") != 401:
        return f"{GUI_PORT} 서버가 토큰 없이 열리거나 응답하지 않습니다."
    if _http_status(f"{base_url}/mobile", token) != 200:
        return f"{GUI_PORT} 서버가 현재 토큰을 받아들이지 않습니다."
    return ""


def main():
    if not CF.is_file():
        print(f"[오류] cloudflared.exe를 찾을 수 없습니다: {CF}")
        sys.exit(1)

    mobile_token = os.environ.get("PLEPA_MOBILE_TOKEN", "").strip()

    # 1. 화면 서버 기동 확인
    if not is_port_open(GUI_PORT):
        if not mobile_token:
            mobile_token = secrets.token_urlsafe(24)
        launch_env = os.environ.copy()
        launch_env["PLEPA_MOBILE_TOKEN"] = mobile_token
        launch_env.pop("PLEPA_LOCAL_BYPASS", None)  # 원격 실행에서는 이 PC도 예외 없이 토큰 필요
        print(f"[기동] NiceGUI 웹 서버 (포트 {GUI_PORT}, 원격 토큰 인증 활성)...")
        subprocess.Popen(
            [str(PY), "-m", "plepa_gui.app", "--host", "0.0.0.0", "--port", str(GUI_PORT)],
            cwd=str(ROOT),
            env=launch_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        for _ in range(30):
            time.sleep(1)
            if is_port_open(GUI_PORT):
                print(f"[성공] {GUI_PORT} 서버 기동 완료.")
                break
        else:
            print(f"[경고] {GUI_PORT} 포트 바인딩이 지연되고 있습니다.")
    else:
        print(f"[재사용] {GUI_PORT} 포트 서버가 이미 실행 중입니다.")

    # 인증이 확인되지 않으면 외부 주소를 열지 않습니다.
    problem = find_auth_problem(mobile_token)
    if problem:
        print(f"[중단] {problem}")
        print("       외부 주소를 열지 않았습니다. 실행 중인 PLEPA 서버 창을 닫은 뒤 다시 실행하세요.")
        sys.exit(1)

    # 2. Cloudflare Tunnel 기동
    print("[기동] Cloudflare Quick Tunnel 개설 중...")
    log_file = Path(os.environ.get("TEMP", ".")) / f"plepa_tunnel_{FOLDER_NAME}.log"
    if log_file.exists():
        try:
            log_file.unlink()
        except Exception:
            pass

    with open(log_file, "w", encoding="utf-8") as log_fp:
        cf_proc = subprocess.Popen(
            [str(CF), "tunnel", "--url", f"http://127.0.0.1:{GUI_PORT}"],
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=log_fp,
            creationflags=subprocess.DETACHED_PROCESS if os.name == "nt" else 0,
        )

    tunnel_url = None
    pattern = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")

    for _ in range(35):
        time.sleep(1)
        if log_file.exists():
            try:
                with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    matches = pattern.findall(content)
                    if matches:
                        tunnel_url = matches[0]
                        break
            except Exception:
                pass

    if tunnel_url:
        token_suffix = f"?token={mobile_token}"
        mobile_url = f"{tunnel_url}/mobile{token_suffix}"
        studio_url = f"{tunnel_url}/{token_suffix}"
        print("\n" + "=" * 65)
        print("[Auth Token]       PLEPA_MOBILE_TOKEN 활성")
        print(f"[Mobile Link]      {mobile_url}")
        print(f"[PC Studio]        {studio_url}")
        print("=" * 65 + "\n")
    else:
        print("[실패] 터널 URL을 발급받지 못했습니다. 로그를 확인하세요:", log_file)
        sys.exit(1)


if __name__ == "__main__":
    main()
