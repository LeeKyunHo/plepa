"""
plepa_gui.pages.gallery_parts.views
갤러리 콘텐츠 영역의 3대 뷰(단일 HTML 경량 매트릭스, 단일 캐릭터 카드, 비포즈/기타 에셋) 렌더러.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List

from nicegui import ui
from plepa_engine.services.asset_service import default_asset_service
from plepa_gui.pages.gallery_parts.data_helpers import (
    get_roster_gallery_pose_scope,
    pose_sort_key,
)
from plepa_gui.pages.gallery_parts.filter_logic import (
    filter_matrix_pose_codes,
    paginate_items,
    resolve_visible_matrix_codes,
)
from plepa_gui.pages.gallery_parts.html_grid import (
    build_matrix_html,
    build_misc_grid_html,
    build_single_grid_html,
)

logger = logging.getLogger(__name__)

GALLERY_ARROW_NAV_JS = """
<script>
(function () {
  if (window.__plepaGalleryArrowNav) return;
  window.__plepaGalleryArrowNav = true;
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat) return;
    var t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    if (document.querySelector('.q-dialog')) return;
    var rm = document.getElementById('plepaRetouchModal');
    if (rm && rm.getAttribute('aria-hidden') === 'false') return;
    var dir = e.key === 'ArrowLeft' ? 'prev' : 'next';
    var btn = document.querySelector('[data-gallery-page="' + dir + '"]');
    if (btn && !btn.disabled && !btn.classList.contains('disabled')) {
      e.preventDefault();
      btn.click();
    }
  });
})();
</script>
"""


def _render_pagination_bar(
    total_count: int,
    unit_label: str,
    cur_page: int,
    total_pages: int,
    on_page: Callable[[int], None],
    page_size: int = 12,
    on_page_size: Callable[[int], None] | None = None,
    thumb_size: str = "md",
    on_thumb_size: Callable[[str], None] | None = None,
) -> None:
    """매트릭스·단일 캐릭터 뷰 상단 페이지네이션 바 및 미리보기 크기 토글을 렌더링합니다."""
    def _go_page(target_page: int, scroll_top: bool = False) -> None:
        on_page(target_page)
        if scroll_top:
            try:
                ui.run_javascript("window.scrollTo({top: 0, behavior: 'smooth'});")
            except Exception:
                pass

    with ui.row().classes("w-full items-center justify-between mb-3 pb-2 border-b border-slate-200 flex-wrap gap-2"):
        with ui.row().classes("items-center gap-2"):
            ui.label(f"총 {total_count}{unit_label}").classes("text-xs font-extrabold text-indigo-800")
            ui.badge(f"{cur_page} / {total_pages} 페이지", color="indigo-1").props("dense text-xs text-color=indigo-9 font-mono")
        with ui.row().classes("items-center gap-1.5 flex-wrap"):
            if on_thumb_size is not None:
                ui.toggle(
                    {"sm": "작게", "md": "보통", "lg": "크게"},
                    value=thumb_size if thumb_size in ("sm", "md", "lg") else "md",
                    on_change=lambda e: on_thumb_size(str(e.value)),
                ).props("dense unelevated no-caps").classes("plepa-seg-toggle text-xs")
            if on_page_size is not None:
                ui.select(
                    options={4: "4열/쪽", 6: "6열/쪽", 9: "9열/쪽", 12: "12열/쪽", 16: "16열/쪽", 24: "24열/쪽"},
                    value=page_size if page_size in (4, 6, 9, 12, 16, 24) else 12,
                    on_change=lambda e: on_page_size(int(e.value)),
                ).props("dense outlined options-dense").classes("w-28 text-xs")
            prev_btn = ui.button("◀ 이전", on_click=lambda: _go_page(cur_page - 1)).props("outline dense size=sm color=grey-8 no-caps").classes("plepa-action-btn bg-white")
            next_btn = ui.button("다음 ▶", on_click=lambda: _go_page(cur_page + 1)).props("outline dense size=sm color=grey-8 no-caps").classes("plepa-action-btn bg-white")
            if cur_page <= 1:
                prev_btn.disable()
            if cur_page >= total_pages:
                next_btn.disable()

    with ui.row().classes(
        "items-center gap-2 px-3 py-1.5 rounded-full bg-white/95 border border-slate-300 shadow-lg"
    ).style("position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:40;backdrop-filter:blur(6px);"):
        f_prev = ui.button("◀ 이전", on_click=lambda: _go_page(cur_page - 1, scroll_top=True)).props('flat dense size=sm color=grey-9 no-caps data-gallery-page="prev"')
        ui.badge(f"{cur_page} / {total_pages}", color="indigo-1").props("dense text-xs text-color=indigo-9 font-mono").classes("px-2")
        f_next = ui.button("다음 ▶", on_click=lambda: _go_page(cur_page + 1, scroll_top=True)).props('flat dense size=sm color=grey-9 no-caps data-gallery-page="next"')
        ui.button(
            icon="arrow_upward",
            on_click=lambda: ui.run_javascript("window.scrollTo({top: 0, behavior: 'smooth'});"),
        ).props("flat round dense size=sm color=indigo-7").tooltip("맨 위로")
        if cur_page <= 1:
            f_prev.disable()
        if cur_page >= total_pages:
            f_next.disable()


def render_single_char_view(
    content_container: Any,
    state: Dict[str, Any],
    all_poses: Dict[str, Any],
    retouched_versions: Dict[str, int],
    active_view: Dict[str, Any],
    on_rerender: Callable[[], None],
) -> None:
    """단일 캐릭터 전체 갤러리 카드 뷰를 페이지네이션 + 단일 HTML 그리드로 렌더링합니다."""
    prefix = state["single_char"]
    if not prefix:
        active_view.update({"items": [], "nav_grid": None})
        with content_container:
            with ui.column().classes("w-full py-16 items-center justify-center text-slate-500"):
                ui.icon("person_search", size="48px").classes("text-slate-400 mb-2")
                ui.label("상단에서 열람할 캐릭터를 선택해 주십시오.").classes("text-sm font-semibold text-slate-600")
        return

    snap = get_roster_gallery_pose_scope(state["roster"])
    prof_map = (snap.get("char_profiles_map") or {}).get(prefix) or {}
    groups = (snap.get("variant_groups_by_char") or {}).get(prefix) or []
    assets: List[Dict[str, Any]] = [item for _, items in groups for item in items]

    sort_mode = state.get("single_sort", "mtime_desc")
    if sort_mode == "mtime_desc":
        assets = sorted(assets, key=lambda x: x.get("mtime", 0.0), reverse=True)
    elif len(groups) <= 1:
        assets = sorted(assets, key=lambda x: pose_sort_key(x["code"], all_poses))

    with content_container:
        if not assets:
            active_view.update({"items": [], "nav_grid": None})
            with ui.column().classes("w-full py-16 items-center justify-center text-slate-500"):
                ui.icon("photo_library", size="48px").classes("text-slate-400 mb-2")
                ui.label(f"'{prefix}' 캐릭터에 생성된 이미지가 없습니다.").classes("text-sm text-slate-600")
            return

        page_assets, cur_page, total_pages = paginate_items(assets, state.get("single_page", 1), 24)
        state["single_page"] = cur_page
        _render_pagination_bar(
            len(assets), f"장 ({prefix})", cur_page, total_pages,
            on_page=lambda p: (state.update({"single_page": p}), on_rerender()),
        )
        grid_html, _ = build_single_grid_html(
            page_assets, all_poses, prof_map, retouched_versions, start_idx=(cur_page - 1) * 24
        )
        active_view.update({"items": [x["path"] for x in assets], "nav_grid": None})
        ui.html(grid_html).classes("w-full")


def render_matrix_view(
    content_container: Any,
    state: Dict[str, Any],
    all_poses: Dict[str, Any],
    retouched_versions: Dict[str, int],
    active_view: Dict[str, Any],
    on_rerender: Callable[[], None],
) -> None:
    """캐릭터 x 포즈 2차원 매트릭스를 단일 HTML + 페이지네이션 + 경량 썸네일로 렌더링합니다."""
    roster_scope = get_roster_gallery_pose_scope(state["roster"])
    char_counts = roster_scope["char_counts"]
    prefixes = [p for p in state["selected_chars"] if p in char_counts]
    if not prefixes:
        active_view.update({"items": [], "nav_grid": None})
        with content_container:
            with ui.column().classes("w-full py-12 items-center justify-center text-slate-500"):
                ui.icon("tune", size="40px").classes("text-indigo-500 mb-2")
                ui.label("상단에서 비교할 캐릭터를 1명 이상 선택해 주십시오.").classes("text-sm font-semibold text-slate-700")
                ui.label("💡 상단의 '이미지 있는 캐릭터' 버튼을 누르면 즉시 조회됩니다.").classes("text-xs text-slate-500 mt-1")
        return

    codes = filter_matrix_pose_codes(state, roster_scope, all_poses)
    char_profiles_map = roster_scope.get("char_profiles_map") or {}
    rows = default_asset_service.get_variant_matrix_rows(
        prefixes,
        codes,
        roster=state["roster"],
        char_profiles_map=char_profiles_map,
        cached_groups_by_char=roster_scope.get("variant_groups_by_char"),
    )

    status_filter = state.get("status_filter", "generated")
    blocked_codes = roster_scope.get("blocked_codes_by_char") or {}
    codes = resolve_visible_matrix_codes(codes, rows, state, blocked_codes=blocked_codes)

    if not codes:
        active_view.update({"items": [], "nav_grid": None})
        with content_container:
            with ui.column().classes("w-full py-12 items-center justify-center text-slate-500"):
                ui.icon("photo_library", size="40px").classes("text-slate-400 mb-2")
                if state.get("pin_only") and not (state.get("pinned_codes") or []):
                    ui.label("📌 핀만 보기 필터가 켜져 있습니다 (고정된 포즈 0개).").classes("text-sm font-semibold text-amber-800")
                    ui.button("핀 필터 해제", on_click=lambda: (state.update({"pin_only": False}), on_rerender())).props("unelevated dense size=sm color=amber-7 text-color=white no-caps").classes("mt-2")
                else:
                    ui.label("선택한 필터 조건에 표시할 포즈/이미지가 없습니다.").classes("text-sm font-semibold text-slate-600")
        return

    code_mtime_map: Dict[str, float] = {}
    for c in codes:
        best_m = 0.0
        for r in rows:
            mp = r["cells"].get(c)
            if mp and mp.exists():
                try:
                    best_m = max(best_m, mp.stat().st_mtime)
                except OSError:
                    pass
        code_mtime_map[c] = best_m

    sort_mode = "mtime_desc" if (status_filter == "recent" or state.get("matrix_sort") == "mtime_desc") else "code_asc"
    sorted_codes = (
        sorted(codes, key=lambda c: (-code_mtime_map.get(c, 0.0), pose_sort_key(c, all_poses)))
        if sort_mode == "mtime_desc"
        else sorted(codes, key=lambda c: pose_sort_key(c, all_poses))
    )

    page_size = int(state.get("page_size", 12))
    page_codes, cur_page, total_pages = paginate_items(sorted_codes, state.get("matrix_page", 1), page_size)
    state["matrix_page"] = cur_page

    thumb_size = state.get("thumb_size", "md")
    table_html, visible_paths, _ = build_matrix_html(
        rows=rows,
        codes=page_codes,
        all_poses=all_poses,
        char_names=roster_scope.get("char_names") or {},
        code_mtime_map=code_mtime_map,
        sort_mode=sort_mode,
        pinned_codes=state.get("pinned_codes") or [],
        retouched_versions=retouched_versions,
        thumb_size=thumb_size,
        blocked_codes=blocked_codes,
    )
    nav_grid = {
        "rows": [{"cells": {c: r["cells"].get(c) for c in sorted_codes if r["cells"].get(c) and r["cells"][c].exists()}} for r in rows],
        "codes": sorted_codes,
    }
    active_view.update({"items": visible_paths, "nav_grid": nav_grid})

    with content_container:
        _render_pagination_bar(
            len(sorted_codes), f"개 포즈 · {len(rows)}행", cur_page, total_pages,
            on_page=lambda p: (state.update({"matrix_page": p}), on_rerender()),
            page_size=page_size,
            on_page_size=lambda sz: (state.update({"page_size": sz, "matrix_page": 1}), on_rerender()),
            thumb_size=thumb_size,
            on_thumb_size=lambda tsz: (state.update({"thumb_size": tsz}), on_rerender()),
        )
        ui.html(table_html).classes("w-full")


def render_misc_view(
    content_container: Any,
    state: Dict[str, Any],
    retouched_versions: Dict[str, int],
    active_view: Dict[str, Any],
) -> None:
    """비포즈 / 기타 에셋 (NPC, 몬스터, 배경, 레퍼런스, 샘플) 단일 HTML 그리드를 렌더링합니다."""
    all_misc = default_asset_service.list_misc_assets(state["roster"])
    m_filter = state.get("misc_filter", "all")
    assets = [a for a in all_misc if a.get("type") == m_filter] if m_filter != "all" else all_misc
    query = str(state.get("misc_query") or "").strip().lower()
    if query:
        assets = [a for a in assets if query in f"{a.get('folder', '')}/{a['name']}".lower()]

    with content_container:
        if not assets:
            active_view.update({"items": [], "nav_grid": None})
            with ui.column().classes("w-full py-16 items-center justify-center text-slate-500"):
                ui.icon("collections", size="48px").classes("text-slate-400 mb-2")
                ui.label(f"'{state['roster']}' 로스터에 조건에 맞는 비포즈 / 기타 에셋이 없습니다.").classes("text-sm font-semibold text-slate-600")
            return

        with ui.row().classes("w-full items-center justify-between mb-4 pb-2 border-b border-slate-200"):
            ui.label(f"✨ 비포즈 / 기타 에셋 목록 (총 {len(assets)}장)").classes("text-base font-extrabold text-purple-700")
            ui.label(f"현재 로스터: {state['roster']}").classes("text-xs text-slate-600 font-mono font-semibold")

        grid_html, misc_paths = build_misc_grid_html(assets, retouched_versions)
        active_view.update({"items": misc_paths, "nav_grid": None})
        ui.html(grid_html).classes("w-full")
