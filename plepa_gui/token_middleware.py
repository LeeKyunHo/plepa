"""
plepa_gui.token_middleware
PLEPA_MOBILE_TOKEN 설정 시 모든 HTTP 경로와 WebSocket을 보호하는 ASGI 미들웨어.

NiceGUI 화면 조작은 WebSocket(`/_nicegui_ws`)으로 전달되므로 HTTP 전용 미들웨어로는 보호되지 않습니다.
Cloudflare 터널 요청도 127.0.0.1에서 들어오므로 로컬 주소라는 이유만으로 인증을 면제하면 안 됩니다.
이 PC의 예외는 `api_security.is_trusted_local_request`에서만 판단합니다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, PlainTextResponse, Response

from plepa_gui.api_security import (
    _COOKIE_NAME,
    get_optional_mobile_token,
    tokens_match,
    verify_optional_request_auth,
)

_COOKIE_MAX_AGE = 365 * 86400
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _build_cookie_header(conn: HTTPConnection, token: str) -> str:
    is_https = (
        conn.url.scheme == "https"
        or (conn.headers.get("x-forwarded-proto") or "").lower() == "https"
    )
    carrier = Response()
    carrier.set_cookie(
        key=_COOKIE_NAME, value=token, httponly=True, samesite="lax",
        secure=is_https, path="/", max_age=_COOKIE_MAX_AGE,
    )
    return carrier.headers["set-cookie"]


class OptionalTokenMiddleware:
    """토큰 미설정 시에는 통과, 설정 시에는 http/websocket 전체에 토큰을 요구합니다."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        expected = get_optional_mobile_token()
        if scope["type"] not in {"http", "websocket"} or not expected:
            await self.app(scope, receive, send)
            return

        conn = HTTPConnection(scope)
        is_ws = scope["type"] == "websocket"
        check_origin = is_ws or scope["method"].upper() not in _SAFE_METHODS
        try:
            verify_optional_request_auth(conn, check_origin=check_origin)
        except HTTPException as exc:
            await self._reject(scope, receive, send, exc)
            return

        query_token = (conn.query_params.get("token") or "").strip()
        if is_ws or not tokens_match(query_token, expected):
            await self.app(scope, receive, send)
            return

        cookie_header = _build_cookie_header(conn, expected)

        async def send_with_cookie(message: Any) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append("set-cookie", cookie_header)
            await send(message)

        await self.app(scope, receive, send_with_cookie)

    @staticmethod
    async def _reject(scope: Any, receive: Any, send: Any, exc: HTTPException) -> None:
        if scope["type"] == "websocket":
            await receive()  # websocket.connect
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["path"].startswith("/api/"):
            response: Response = JSONResponse({"detail": exc.detail, "error": exc.detail}, status_code=exc.status_code)
        else:
            response = PlainTextResponse(
                f"{exc.detail}\nPLEPA 실행 창에 표시된 전체 주소(?token= 포함)로 접속하세요.",
                status_code=exc.status_code,
            )
        await response(scope, receive, send)


def register_optional_token_middleware(target_app: Any) -> None:
    """앱 전체에 토큰 보호 미들웨어를 1회 등록합니다."""
    if getattr(target_app.state, "_plepa_token_mw_registered", False):
        return
    target_app.state._plepa_token_mw_registered = True
    target_app.add_middleware(OptionalTokenMiddleware)
