"""
tests/test_remote_auth_gate.py
원격 접속 보안 회귀 테스트: 토큰 설정 시 화면·WebSocket까지 보호되고, 미인증 서버로는 터널을 열지 않는지 검증합니다.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from plepa_gui.api_security import _COOKIE_NAME
from plepa_gui.token_middleware import register_optional_token_middleware
from scripts import start_remote

TOKEN = "unit-test-token"
PATHS = ["/", "/generate", "/settings", "/api/x", "/mobile", "/_nicegui/x"]


@pytest.fixture()
def app():
    target = FastAPI()
    register_optional_token_middleware(target)
    for path in PATHS:
        target.add_api_route(path, lambda: {"ok": 1}, methods=["GET", "POST"])

    @target.websocket("/_nicegui_ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        await sock.send_text("ok")
        await sock.close()

    return target


def test_without_token_env_everything_is_open(app, monkeypatch):
    monkeypatch.delenv("PLEPA_MOBILE_TOKEN", raising=False)
    client = TestClient(app)
    assert all(client.get(p).status_code == 200 for p in PATHS)


def test_all_pages_require_token_then_cookie_works(app, monkeypatch):
    monkeypatch.setenv("PLEPA_MOBILE_TOKEN", TOKEN)
    client = TestClient(app)
    assert all(client.get(p).status_code == 401 for p in PATHS)
    assert client.get("/?token=wrong").status_code == 401
    assert client.get("/?token=한글").status_code == 401
    assert client.get(f"/?token={TOKEN}").status_code == 200
    assert all(client.get(p).status_code == 200 for p in PATHS)
    assert client.post("/api/x", headers={"Origin": "https://evil.example"}).status_code == 403


def test_websocket_requires_token_and_same_origin(app, monkeypatch):
    monkeypatch.setenv("PLEPA_MOBILE_TOKEN", TOKEN)
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/_nicegui_ws"):
            pass
    client.cookies.set(_COOKIE_NAME, TOKEN)
    with client.websocket_connect("/_nicegui_ws") as sock:
        assert sock.receive_text() == "ok"
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/_nicegui_ws", headers={"Origin": "https://evil.example"}):
            pass


@pytest.mark.parametrize(
    "token, anon, authed, safe",
    [(TOKEN, 401, 200, True), ("", 401, 200, False), (TOKEN, 200, 200, False), (TOKEN, 0, 0, False), (TOKEN, 401, 401, False)],
)
def test_tunnel_only_opens_for_authenticated_server(monkeypatch, token, anon, authed, safe):
    monkeypatch.setattr(start_remote, "_http_status", lambda url, token="": authed if token else anon)
    assert (start_remote.find_auth_problem(token) == "") is safe


def test_launcher_aborts_before_tunnel(monkeypatch):
    monkeypatch.delenv("PLEPA_MOBILE_TOKEN", raising=False)
    monkeypatch.setattr(start_remote, "CF", start_remote.Path(__file__))
    monkeypatch.setattr(start_remote, "is_port_open", lambda port=8080: True)
    monkeypatch.setattr(start_remote.subprocess, "Popen", lambda *a, **k: pytest.fail("터널이 열리면 안 됨"))
    with pytest.raises(SystemExit):
        start_remote.main()
