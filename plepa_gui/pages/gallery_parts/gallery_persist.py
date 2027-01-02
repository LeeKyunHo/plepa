"""
plepa_gui.pages.gallery_parts.gallery_persist
갤러리 초기 상태(대형 로스터 경량 진입) 생성 및 로스터별 `localStorage` 복원·저장 헬퍼.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional

from nicegui import ui

logger = logging.getLogger(__name__)
from plepa_gui.components.retouch_editor import (
    RETOUCH_EDITOR_CSS,
    RETOUCH_EDITOR_HTML,
    build_retouch_editor_script,
)
from plepa_gui.pages.gallery_parts.filter_logic import (
    apply_persisted_filter_state,
    extract_persisted_filter_state,
)


def mount_retouch_assets(active_lightbox_retouch_cb: Dict[str, Any]) -> None:
    """갤러리 페이지용 그림 손질 편집기 정적 HTML/CSS/JS와 완료 이벤트를 바인딩합니다."""
    retouch_script = build_retouch_editor_script(
        on_saved_js="if (typeof emitEvent === 'function') { emitEvent('plepa_retouch_saved', savedPayload); }",
        on_notify_js=(
            "if (isError && typeof emitEvent === 'function') { emitEvent('plepa_retouch_error', {msg: msg}); }"
            " else { console.log(msg); }"
        ),
    )
    ui.add_head_html(RETOUCH_EDITOR_CSS)
    ui.add_body_html(RETOUCH_EDITOR_HTML + "\n" + retouch_script)

    def _on_saved(e) -> None:
        cb = active_lightbox_retouch_cb.get("fn")
        if callable(cb):
            cb(e.args if hasattr(e, "args") else {})
        ui.notify("✅ 손질 저장 및 파일 교체가 완료되었습니다!", type="positive")

    def _on_err(e) -> None:
        msg = (e.args or {}).get("msg", "손질 저장 실패") if hasattr(e, "args") else "손질 저장 실패"
        ui.notify(str(msg), type="negative")

    ui.on("plepa_retouch_saved", _on_saved)
    ui.on("plepa_retouch_error", _on_err)


def build_initial_gallery_state(
    roster: str,
    roster_scope: Dict[str, Any],
    conf: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """로스터 크기(>120장 대형 로스터 경량 진입)에 맞춘 초기 갤러리 상태를 생성합니다."""
    char_counts = roster_scope["char_counts"]
    has_assets = [p for p, c in char_counts.items() if c > 0]
    init_chars = has_assets if 1 <= len(has_assets) <= 12 else []
    c = conf or {}
    return {
        "view_mode": "matrix",
        "roster": roster,
        "censor_style": c.get("censor_style", "white_silhouette"),
        "censor_targets": c.get("censor_targets", "penis"),
        "reroll_auto_qc": False,
        "single_char": has_assets[0] if has_assets else "",
        "selected_chars": init_chars,
        "selected_codes": list(roster_scope["existing_codes"]),
        "pose_set": "all",
        "pose_section": "all",
        "search_query": "",
        "picked_codes": [],
        "pinned_codes": [],
        "pin_only": False,
        "status_filter": "generated",
        "page_size": 12,
        "thumb_size": "md",
        "matrix_page": 1,
        "single_page": 1,
        "censor_status_filter": "all",
        "censor_scope_filter": "all",
        "censor_query": "",
        "censor_page": 1,
        "custom_presets": {},
        "misc_filter": "all",
        "matrix_sort": "code_asc",
        "single_sort": "mtime_desc",
        "_hydrated": False,
    }


def save_gallery_local_storage(state: Dict[str, Any], client: Optional[Any] = None) -> None:
    """현재 로스터의 필터·핀·페이지네이션 상태를 `localStorage`에 비동기 저장합니다."""
    if not state.get("_hydrated"):
        return
    try:
        key = f"plepa_gallery_state_v1:{state['roster']}"
        payload_json = json.dumps(extract_persisted_filter_state(state), ensure_ascii=False)
        presets_json = json.dumps(state.get("custom_presets") or {}, ensure_ascii=False)
        js_code = (
            f"try{{localStorage.setItem({json.dumps(key)},{json.dumps(payload_json)});"
            f"localStorage.setItem('plepa_gallery_custom_presets_v1',{json.dumps(presets_json)});}}catch(e){{}}"
        )
        target_client = client or state.get("_client")
        if target_client is not None and not getattr(target_client, "is_deleted", False):
            target_client.run_javascript(js_code)
        else:
            ui.run_javascript(js_code)
    except Exception as exc:
        logger.warning("save_gallery_local_storage failed: %s", exc)


async def hydrate_gallery_local_storage(
    state: Dict[str, Any],
    roster_scope: Dict[str, Any],
    on_restored: Callable[[], None],
    client: Optional[Any] = None,
) -> None:
    """클라이언트 연결 후 `localStorage`에서 로스터별 마지막 필터 상태를 복원합니다."""
    target_roster = state["roster"]
    try:
        key = f"plepa_gallery_state_v1:{target_roster}"
        js_code = f"[localStorage.getItem({json.dumps(key)}), localStorage.getItem('plepa_gallery_custom_presets_v1')]"
        target_client = client or state.get("_client")
        if target_client is not None and not getattr(target_client, "is_deleted", False):
            raw = await target_client.run_javascript(js_code, timeout=5.0)
        else:
            raw = await ui.run_javascript(js_code, timeout=5.0)
        if state["roster"] != target_roster:
            return
        changed = False
        if isinstance(raw, (list, tuple)):
            if raw[0]:
                changed = apply_persisted_filter_state(state, json.loads(raw[0]), roster_scope)
            if raw[1]:
                presets_obj = json.loads(raw[1])
                if isinstance(presets_obj, dict) and presets_obj:
                    state["custom_presets"] = presets_obj
                    changed = True
        state["_hydrated"] = True
        if changed:
            on_restored()
    except Exception as exc:
        logger.warning("hydrate_gallery_local_storage failed (%s): %s", target_roster, exc)
        state["_hydrated"] = True


def schedule_gallery_hydration(
    state: Dict[str, Any],
    ctx: Dict[str, Any],
    on_restored: Callable[[], None],
    delay: float = 0.06,
) -> None:
    """클라이언트 WebSocket 연결 직후(`on_connect` 또는 connected 타이머) localStorage를 복원합니다."""
    target_client = None
    try:
        target_client = ui.context.client
        state["_client"] = target_client
    except Exception:
        target_client = state.get("_client")

    started = {"done": False}

    async def _run_hydrate() -> None:
        if started["done"]:
            return
        started["done"] = True
        await hydrate_gallery_local_storage(state, ctx["roster_scope"], on_restored, client=target_client)

    if target_client is not None and not getattr(target_client, "has_socket_connection", False):
        target_client.on_connect(_run_hydrate)
    ui.timer(delay if (target_client is None or getattr(target_client, "has_socket_connection", False)) else 0.5, _run_hydrate, once=True)
