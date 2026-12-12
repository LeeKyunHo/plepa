"""
tests/test_lan_access.py
PC 스튜디오를 LAN에 열었을 때 이 PC만 토큰 없이 접속되고 다른 기기는 차단되는지 검증합니다.
"""

from __future__ import annotations

import os

import pytest
from fastapi import Depends, FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from plepa_gui import lan_access
from plepa_gui.api_security import LOCAL_BYPASS_ENV, TOKEN_ENV, require_optional_api_auth
from plepa_gui.token_middleware import register_optional_token_middleware

TOKEN = "unit-test-token-0123456789abcdef"
LOCAL = ("127.0.0.1", 50000)
PHONE = ("192.168.0.23", 50000)


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(lan_access, "TOKEN_FILE", tmp_path / "state" / "access_token.txt")
    for name in (TOKEN_ENV, LOCAL_BYPASS_ENV):
        monkeypatch.setenv(name, "")  # 테스트가 바꾼 값도 종료 시 원복되도록 먼저 등록
    return monkeypatch


@pytest.fixture()
def connect(env):
    env.setenv(TOKEN_ENV, TOKEN)
    env.setenv(LOCAL_BYPASS_ENV, "1")
    app = FastAPI()
    register_optional_token_middleware(app)
    app.add_api_route("/", lambda: 1)
    app.add_api_route("/api/x", lambda: 1, methods=["GET", "POST"], dependencies=[Depends(require_optional_api_auth)])

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        await sock.close()

    return lambda client, host="127.0.0.1:8080", **headers: TestClient(
        app, base_url=f"http://{host}", client=client, headers={k.replace("_", "-"): v for k, v in headers.items()}
    )


def _ws_open(client, **headers) -> bool:
    try:
        with client.websocket_connect("/ws", headers={"Host": "127.0.0.1:8080", **headers}) as sock:
            sock.receive()
        return True
    except WebSocketDisconnect:
        return False


@pytest.mark.parametrize("host", ["127.0.0.1:8080", "localhost:8080"])
def test_this_pc_needs_no_token(connect, host):
    pc = connect(LOCAL, host)
    assert pc.get("/").status_code == 200
    assert pc.post("/api/x").status_code == 200  # 라우터 단계의 중복 검사도 통과해야 함
    assert pc.post("/api/x", headers={"Origin": f"http://{host}"}).status_code == 200
    assert _ws_open(pc, Host=host, Origin=f"http://{host}")


def test_other_device_needs_token_once(connect):
    phone = connect(PHONE, "192.168.0.10:8080")
    assert phone.get("/").status_code == 401 and phone.post("/api/x").status_code == 401
    assert not _ws_open(phone)
    first = phone.get(f"/?token={TOKEN}")
    assert first.status_code == 200 and "Max-Age=31536000" in first.headers["set-cookie"]
    assert phone.get("/").status_code == 200 and phone.post("/api/x").status_code == 200


def test_other_device_cannot_fake_local_host(connect):
    assert connect(PHONE, "127.0.0.1:8080").get("/").status_code == 401
    assert connect(PHONE, "127.0.0.1:8080", x_forwarded_for="127.0.0.1").get("/").status_code == 401


@pytest.mark.parametrize("header", ["cf-connecting-ip", "cf-ray", "x-forwarded-for", "forwarded"])
def test_tunnel_is_not_treated_as_this_pc(connect, header):
    assert connect(LOCAL, "abc.trycloudflare.com").get("/").status_code == 401
    assert connect(LOCAL, **{header: "1.2.3.4"}).get("/").status_code == 401


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "localhost.evil.example:8080"])
def test_dns_rebinding_host_is_rejected(connect, host):
    assert connect(LOCAL, host).get("/").status_code == 401


def test_malicious_site_cannot_drive_local_studio(connect):
    pc = connect(LOCAL, "127.0.0.1:8080")
    assert pc.post("/api/x", headers={"Origin": "https://evil.example"}).status_code == 403
    assert not _ws_open(pc, Origin="https://evil.example")


def test_remote_mode_has_no_local_exception(connect, env):
    env.setenv(LOCAL_BYPASS_ENV, "")
    assert connect(LOCAL).get("/").status_code == 401


def test_lan_server_gets_persistent_token(env, capsys):
    assert lan_access.enable_lan_protection("0.0.0.0", 8080) is True
    token = os.environ[TOKEN_ENV]
    assert len(token) >= 24 and os.environ[LOCAL_BYPASS_ENV] == "1"
    assert f"/mobile?token={token}" in capsys.readouterr().out
    assert lan_access.load_or_create_token() == token


def test_damaged_token_file_is_replaced(env):
    lan_access.TOKEN_FILE.parent.mkdir(parents=True)
    for bad in ("", "short", "한글" * 20):
        lan_access.TOKEN_FILE.write_text(bad, encoding="utf-8")
        assert len(lan_access.load_or_create_token()) >= 24


def test_explicit_token_or_local_only_is_left_alone(env):
    assert lan_access.enable_lan_protection("127.0.0.1", 8080) is False
    assert not os.environ[TOKEN_ENV]
    env.setenv(TOKEN_ENV, TOKEN)
    assert lan_access.enable_lan_protection("0.0.0.0", 8080) is False
    assert not os.environ[LOCAL_BYPASS_ENV] and not lan_access.TOKEN_FILE.exists()
