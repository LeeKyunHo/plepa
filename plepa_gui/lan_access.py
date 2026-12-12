"""
plepa_gui.lan_access
PC 스튜디오를 공유기(LAN)에 열 때 쓰는 접속 토큰 발급과 휴대폰 접속 주소 안내.

토큰은 `.plepa_state/access_token.txt`에 보관해 재시작해도 휴대폰에서 다시 등록할 필요가 없습니다.
파일을 지우고 다시 실행하면 새 토큰이 발급되고 기존 기기의 접속은 모두 끊깁니다.
"""

from __future__ import annotations

import os
import re
import secrets
import socket
from pathlib import Path

from plepa_gui.api_security import LOCAL_BYPASS_ENV, TOKEN_ENV, get_optional_mobile_token, is_loopback_host

ROOT_DIR = Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT_DIR / ".plepa_state" / "access_token.txt"
_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{24,}")


def load_or_create_token() -> str:
    """저장된 토큰을 읽고, 없거나 손상됐으면 새로 발급합니다. 저장에 실패해도 토큰 보호는 유지됩니다."""
    try:
        saved = TOKEN_FILE.read_text(encoding="ascii").strip()
        if _TOKEN_PATTERN.fullmatch(saved):
            return saved
    except (OSError, UnicodeDecodeError):
        pass
    token = secrets.token_urlsafe(24)
    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(token, encoding="ascii")
    except OSError as exc:
        print(f"[경고] 접속 토큰을 저장하지 못해 다음 실행 때 주소가 바뀝니다: {exc}")
    return token


def get_lan_ip() -> str:
    """공유기에서 이 PC에 배정한 주소를 추정합니다 (실제 패킷은 보내지 않음, 실패 시 빈 문자열)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
    except OSError:
        return ""
    return "" if is_loopback_host(ip) else ip


def enable_lan_protection(host: str, port: int) -> bool:
    """LAN에 열리는 서버에 토큰을 적용합니다. 토큰이 이미 지정됐거나 이 PC에만 열면 아무것도 하지 않습니다."""
    if get_optional_mobile_token() or is_loopback_host(host):
        return False
    os.environ[TOKEN_ENV] = load_or_create_token()
    os.environ[LOCAL_BYPASS_ENV] = "1"
    _print_addresses(port)
    return True


def _print_addresses(port: int) -> None:
    ip = get_lan_ip() or "<이 PC의 IP 주소>"
    print("\n" + "=" * 65)
    print(f"[이 PC]        http://127.0.0.1:{port}")
    print(f"[휴대폰]       http://{ip}:{port}/mobile?token={os.environ[TOKEN_ENV]}")
    print("               처음 한 번만 이 주소로 접속하면 이후에는 토큰 없이 열립니다.")
    print("               주소에 열쇠가 들어 있으니 다른 사람에게 공유하지 마세요.")
    print("=" * 65 + "\n", flush=True)
