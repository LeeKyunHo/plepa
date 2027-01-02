"""
plepa_gui.pages.gallery_parts.censor_view
갤러리 '검열 확인' 전용 컨트롤 바 & 경량 단일 HTML 그리드 렌더러.

보이지 않는 검열 태그(`.censor_tags.json`) + `v1.json censor: "required"` + `*_origin/` 짝 비교 결과를
기반으로 검열 적용 완료본(`applied`)과 미검열 점검 필요본(`pending`)을 1인·2인 + 3P 통합으로 한눈에 조회합니다.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Callable, Dict, List

from nicegui import ui
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.services.censor_tags import build_censor_tags_index, scan_censor_items
from plepa_gui.pages.gallery_parts.data_helpers import build_thumb_web_url, safe_notify
from plepa_gui.pages.gallery_parts.filter_logic import paginate_items

_STATUS_OPTIONS = {
    "all": "전체 검열 대상",
    "pending": "⚠ 미검열·점검 필요만",
    "applied": "✅ 검열 적용 완료만",
}
_SCOPE_OPTIONS = {
    "all": "전체 (1인·2인 + 3P)",
    "solo": "1인·2인만",
    "trio": "3P (trio)만",
}
_PAGE_SIZE = 30


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def filter_censor_items(items: List[Dict[str, Any]], state: Dict[str, Any]) -> List[Dict[str, Any]]:
    st_f = state.get("censor_status_filter", "all")
    sc_f = state.get("censor_scope_filter", "all")
    q = str(state.get("censor_query") or "").strip().lower()
    out = items
    if st_f in ("pending", "applied"):
        out = [x for x in out if x["status"] == st_f]
    if sc_f in ("solo", "trio"):
        out = [x for x in out if x["scope"] == sc_f]
    if q:
        out = [x for x in out if q in f"{x['group']} {x['code']} {x['name']}".lower()]
    return out


def build_censor_grid_html(
    page_items: List[Dict[str, Any]],
    retouched_versions: Dict[str, int],
    start_idx: int = 0,
) -> str:
    cards: List[str] = []
    for i, it in enumerate(page_items):
        p: Path = it["path"]
        rel_path = p.relative_to(PROJECTS_DIR).as_posix()
        thumb_url = build_thumb_web_url(rel_path, retouched_versions, file_path=p)
        applied = it["status"] == "applied"
        badge_bg = "#059669" if applied else "#d97706"
        badge_txt = "검열됨" if applied else "미검열·확인"
        scope_badge = "3P" if it["scope"] == "trio" else (f"#{it['code']}" if it["code"] else "2P")
        border_c = "#a7f3d0" if applied else "#fcd34d"
        cards.append(
            f'<div class="plepa-card-item" data-cell-idx="{start_idx + i}" '
            f'style="border:1.5px solid {border_c};border-radius:10px;padding:6px;background:#fff;cursor:pointer;content-visibility:auto;">'
            f'<div style="position:relative;">'
            f'<img src="{_esc(thumb_url)}" alt="{_esc(it["name"])}" data-rel="{_esc(rel_path)}" '
            f'loading="lazy" decoding="async" style="width:100%;aspect-ratio:1/1;object-fit:cover;border-radius:6px;background:#f1f5f9;" />'
            f'<span style="position:absolute;top:4px;left:4px;background:{badge_bg};color:#fff;font-size:10px;font-weight:700;padding:1px 6px;border-radius:4px;">{badge_txt}</span>'
            f'<span style="position:absolute;top:4px;right:4px;background:rgba(15,23,42,.75);color:#fff;font-size:10px;font-family:monospace;padding:1px 5px;border-radius:4px;">{_esc(scope_badge)}</span>'
            f'</div>'
            f'<div style="font-size:10px;color:#334155;font-weight:600;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="{_esc(it["rel"])}">{_esc(it["name"])}</div>'
            f'</div>'
        )
    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px;width:100%;">'
        + "".join(cards)
        + "</div>"
    )


def render_censor_controls(
    container: Any,
    state: Dict[str, Any],
    on_change_cb: Callable[[], None],
) -> None:
    def _rebuild_tags() -> None:
        summary = build_censor_tags_index(state["roster"])
        safe_notify(
            f"검열 태그 갱신: 대상 {summary['total_targets']}장 (적용 {summary['applied_count']} · 미검열 {summary['pending_count']})",
            type="positive",
        )
        state["censor_page"] = 1
        on_change_cb()

    with container:
        with ui.row().classes("items-center gap-3 flex-wrap w-full"):
            ui.label("검열 상태").classes("text-xs font-bold text-slate-700")
            ui.select(
                options=_STATUS_OPTIONS,
                value=state.get("censor_status_filter", "all"),
                on_change=lambda e: (state.update({"censor_status_filter": e.value, "censor_page": 1}), on_change_cb()),
            ).props("dense outlined options-dense").classes("w-52 text-xs")

            ui.label("구분").classes("text-xs font-bold text-slate-700")
            ui.select(
                options=_SCOPE_OPTIONS,
                value=state.get("censor_scope_filter", "all"),
                on_change=lambda e: (state.update({"censor_scope_filter": e.value, "censor_page": 1}), on_change_cb()),
            ).props("dense outlined options-dense").classes("w-48 text-xs")

            search_in = ui.input(
                value=state.get("censor_query", ""),
                placeholder="캐릭터·코드·파일명 검색",
            ).props("dense outlined clearable debounce=250").classes("w-56 text-xs")
            search_in.on_value_change(lambda e: (state.update({"censor_query": e.value or "", "censor_page": 1}), on_change_cb()))

            ui.button("숨김 태그 갱신", icon="sell", on_click=_rebuild_tags).props(
                "outline dense size=sm color=amber-8 no-caps"
            ).classes("plepa-action-btn bg-amber-50 ml-auto").tooltip(
                "assets/.censor_tags.json 숨김 태그 인덱스를 다시 계산합니다 (파일명·원본 불변)"
            )


def render_censor_view(
    content_container: Any,
    state: Dict[str, Any],
    retouched_versions: Dict[str, int],
    active_view: Dict[str, Any],
    on_rerender: Callable[[], None],
) -> None:
    all_targets = scan_censor_items(state["roster"])
    filtered = filter_censor_items(all_targets, state)
    total_applied = sum(1 for x in all_targets if x["status"] == "applied")
    total_pending = sum(1 for x in all_targets if x["status"] == "pending")

    with content_container:
        if not filtered:
            active_view.update({"items": [], "nav_grid": None})
            with ui.column().classes("w-full py-16 items-center justify-center text-slate-500"):
                ui.icon("verified_user", size="48px").classes("text-emerald-400 mb-2")
                ui.label("조건에 해당하는 검열 확인 대상 이미지가 없습니다.").classes("text-sm font-semibold text-slate-600")
            return

        page_items, cur_page, total_pages = paginate_items(filtered, state.get("censor_page", 1), _PAGE_SIZE)
        state["censor_page"] = cur_page

        with ui.row().classes("w-full items-center justify-between mb-3 pb-2 border-b border-slate-200 flex-wrap gap-2"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.label(f"🔍 검열 확인 대상 {len(filtered)}장").classes("text-sm font-extrabold text-slate-900")
                ui.badge(f"적용 완료 {total_applied}", color="emerald-7").props("dense text-xs")
                ui.badge(f"미검열·확인 {total_pending}", color="amber-7").props("dense text-xs")
                ui.badge(f"{cur_page} / {total_pages} 페이지", color="indigo-1").props("dense text-xs text-color=indigo-9 font-mono")
            with ui.row().classes("items-center gap-1.5"):
                prev_btn = ui.button("◀ 이전", on_click=lambda: (state.update({"censor_page": cur_page - 1}), on_rerender())).props("outline dense size=sm color=grey-8 no-caps").classes("plepa-action-btn bg-white")
                next_btn = ui.button("다음 ▶", on_click=lambda: (state.update({"censor_page": cur_page + 1}), on_rerender())).props("outline dense size=sm color=grey-8 no-caps").classes("plepa-action-btn bg-white")
                if cur_page <= 1:
                    prev_btn.disable()
                if cur_page >= total_pages:
                    next_btn.disable()

        grid_html = build_censor_grid_html(page_items, retouched_versions, start_idx=(cur_page - 1) * _PAGE_SIZE)
        active_view.update({"items": [x["path"] for x in filtered], "nav_grid": None})
        ui.html(grid_html).classes("w-full")
