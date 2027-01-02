"""
plepa_gui.pages.gallery_parts.lightbox
에셋 확대 검수용 라이트박스 모달 다이얼로그 및 2D 키보드(←/→ 포즈, ↑/↓ 캐릭터, Esc 닫기)·사전 로딩 컨트롤러.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from nicegui import ui
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.upscale_service import default_upscale_service
from plepa_gui.pages.gallery_parts.cache import invalidate_roster_cache
from plepa_gui.pages.gallery_parts.data_helpers import build_asset_web_url
from plepa_gui.pages.gallery_parts.lightbox_actions import (
    add_origin_and_retouch_buttons,
    add_upscale_and_utility_buttons,
    enqueue_lightbox_reroll,
    parse_char_and_pose_code,
    render_lightbox_meta,
)


def _find_grid_coords(nav_grid: Optional[Dict[str, Any]], curr_path: Path) -> Optional[Tuple[int, int]]:
    """현재 이미지 경로의 2D 매트릭스 `(row_idx, col_idx)` 좌표를 반환합니다."""
    if not nav_grid:
        return None
    rows = nav_grid.get("rows") or []
    codes = nav_grid.get("codes") or []
    for r_i, row in enumerate(rows):
        cells = row.get("cells") or {}
        for c_i, code in enumerate(codes):
            if cells.get(code) == curr_path:
                return (r_i, c_i)
    return None


def _step_nav_grid(
    nav_grid: Optional[Dict[str, Any]],
    curr_path: Path,
    delta_row: int,
    delta_col: int,
) -> Optional[Path]:
    """2D 매트릭스 상에서 동일 행(좌/우 포즈) 또는 동일 열(상/하 캐릭터)의 인접 이미지를 찾습니다."""
    coords = _find_grid_coords(nav_grid, curr_path)
    if coords is None or not nav_grid:
        return None
    rows = nav_grid.get("rows") or []
    codes = nav_grid.get("codes") or []
    cur_r, cur_c = coords

    if delta_col != 0 and codes:
        cells = rows[cur_r].get("cells") or {}
        n_c = len(codes)
        for step in range(1, n_c + 1):
            cand = cells.get(codes[(cur_c + delta_col * step) % n_c])
            if cand and cand.exists():
                return cand
    elif delta_row != 0 and rows and codes:
        target_code = codes[cur_c]
        n_r = len(rows)
        for step in range(1, n_r + 1):
            cand = (rows[(cur_r + delta_row * step) % n_r].get("cells") or {}).get(target_code)
            if cand and cand.exists():
                return cand
    return None


def _collect_preload_neighbors(
    items: List[Path],
    nav_state: Dict[str, int],
    curr_path: Path,
    nav_grid: Optional[Dict[str, Any]],
) -> List[Path]:
    """좌/우 및 상/하 인접 이미지를 사전 로딩 대상으로 수집합니다."""
    neighbors: List[Path] = []
    if nav_grid:
        for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            np_path = _step_nav_grid(nav_grid, curr_path, dr, dc)
            if np_path and np_path not in neighbors:
                neighbors.append(np_path)
    elif len(items) > 1:
        n, idx = len(items), nav_state["idx"]
        neighbors.extend([items[(idx + 1) % n], items[(idx - 1) % n]])
    return neighbors


def _build_lightbox_img_markup(url: str, alt_name: str) -> str:
    """라이트박스 메인 이미지 HTML 컨테이너 마크업을 생성합니다."""
    safe_url = html.escape(url, quote=True)
    safe_alt = html.escape(alt_name, quote=True)
    return (
        '<div style="display: flex; justify-content: center; align-items: center; width: 100%; min-height: 260px;">'
        f'<img id="plepaLightboxImg" src="{safe_url}" alt="{safe_alt}" '
        'style="max-height: 62vh; max-width: 100%; width: auto; height: auto; object-fit: contain; border-radius: 12px; box-shadow: 0 12px 24px -6px rgba(15, 23, 42, 0.16); display: block;" />'
        "</div>"
    )


def _refresh_lightbox_img(
    items: List[Path],
    nav_state: Dict[str, int],
    curr: Dict[str, Any],
    get_cached_url: Callable[[Path], str],
    preload: bool = True,
    nav_grid: Optional[Dict[str, Any]] = None,
    img_html: Optional[Any] = None,
) -> None:
    """라이트박스 이미지 소스를 즉시 교체하고 인접 이미지를 사전 로딩합니다."""
    if img_html is not None:
        img_html.set_content(_build_lightbox_img_markup(curr["url"], curr["path"].name))
    preload_urls: List[str] = []
    if preload:
        for nb in _collect_preload_neighbors(items, nav_state, curr["path"], nav_grid):
            u = get_cached_url(nb)
            if u != curr["url"]:
                preload_urls.append(u)
    js_code = (
        "const im = document.getElementById('plepaLightboxImg');"
        f"if (im) {{ im.alt = {json.dumps(curr['path'].name)}; im.src = {json.dumps(curr['url'])}; }}"
        + "".join(f"new Image().src = {json.dumps(pu)};" for pu in preload_urls)
    )
    ui.run_javascript(js_code)


def _render_lightbox_header(
    header_box: Any,
    ctx: Dict[str, Any],
    step_nav: Callable[[int, int], None],
    get_cached_dims: Callable[[Path], Tuple[Optional[Tuple[int, int]], bool]],
) -> None:
    """라이트박스 상단 네비게이션 바 및 액션 버튼 툴바를 렌더링합니다."""
    header_box.clear()
    items, nav_state = ctx["items"], ctx["nav_state"]
    p: Path = ctx["curr"]["path"]
    nav_grid = ctx.get("nav_grid")
    coords = _find_grid_coords(nav_grid, p)

    with header_box:
        with ui.row().classes("items-center gap-2 flex-wrap"):
            if len(items) > 1 or nav_grid:
                ui.button(icon="arrow_back", on_click=lambda: step_nav(0, -1)).props(
                    "outline round dense size=sm color=indigo-7"
                ).tooltip("이전 포즈 (단축키: ←)")
                pos_txt = (
                    f"행 {coords[0] + 1}/{len(nav_grid['rows'])} · 포즈 {coords[1] + 1}/{len(nav_grid['codes'])}"
                    if coords and nav_grid
                    else f"{nav_state['idx'] + 1}/{len(items)}"
                )
                ui.label(pos_txt).classes("text-xs font-mono text-indigo-700 px-1 font-bold")
                ui.button(icon="arrow_forward", on_click=lambda: step_nav(0, 1)).props(
                    "outline round dense size=sm color=indigo-7"
                ).tooltip("다음 포즈 (단축키: →)")
            if nav_grid and len(nav_grid.get("rows") or []) > 1:
                ui.button(icon="arrow_upward", on_click=lambda: step_nav(-1, 0)).props(
                    "outline round dense size=sm color=blue-7"
                ).tooltip("이전 캐릭터 (단축키: ↑)")
                ui.button(icon="arrow_downward", on_click=lambda: step_nav(1, 0)).props(
                    "outline round dense size=sm color=blue-7"
                ).tooltip("다음 캐릭터 (단축키: ↓)")

            ui.icon("zoom_in", size="20px").classes("text-indigo-600")
            ui.label(p.name).classes("text-sm md:text-base font-bold text-slate-900 font-mono")
            dims, is_already = get_cached_dims(p)
            if dims:
                if is_already:
                    ui.badge("4K UHD", color="emerald-7").props("dense text-xs")
                ui.badge(f"{dims[0]}x{dims[1]}", color="grey-3").props("dense text-xs text-color=grey-9 font-mono")

        with ui.row().classes("items-center gap-2 flex-wrap"):
            size_kb = p.stat().st_size / 1024 if p.exists() else 0
            ui.label(f"{size_kb:.1f} KB").classes("text-xs text-slate-500 mr-2 font-mono")
            prefix_val, code_val = parse_char_and_pose_code(p.name)

            if prefix_val and code_val:
                target_item_path = ctx["curr"]["path"]
                # 리롤은 캐릭터 포즈 파이프라인 전용이라 NPC·몬스터 등 공용 에셋에서는 숨긴다
                is_char_asset = prefix_val in p.parent.parts
                ui.button("새 시드 리롤", icon="casino", on_click=lambda: enqueue_lightbox_reroll(prefix_val, code_val, False, target_item_path, ctx)).props(
                    "unelevated dense size=sm color=blue-7 text-color=white font-bold"
                ).tooltip("새로운 무작위 시드로 다시 생성합니다").set_visibility(is_char_asset)
                ui.button("시드 고정 리롤", icon="lock_reset", on_click=lambda: enqueue_lightbox_reroll(prefix_val, code_val, True, target_item_path, ctx)).props(
                    "unelevated dense size=sm color=amber-7 text-color=white font-bold"
                ).tooltip("기존 골든 시드를 고정하여 구도는 유지하고 의상/태그만 다시 생성합니다").set_visibility(is_char_asset)
                def _toggle_reroll_qc(e):
                    ctx["state"]["reroll_auto_qc"] = bool(e.value)
                    sync_sw = ctx["state"].get("_sync_reroll_qc_switch")
                    if callable(sync_sw):
                        sync_sw()
                    ctx["state"].get("_save_persist", lambda: None)()
                ui.switch("Auto-QC", value=bool(ctx["state"].get("reroll_auto_qc", False)), on_change=_toggle_reroll_qc).props(
                    "dense size=xs color=blue-7"
                ).classes("text-[11px] font-semibold text-slate-700").tooltip(
                    "꺼짐(기본): 단건 1장만 생성 · 켜짐: Auto-QC 불량 시 최대 3회 자동 재시도"
                ).set_visibility(is_char_asset)
                ui.button("삭제", icon="delete", on_click=ctx["delete_current"]).props(
                    "unelevated dense size=sm color=negative text-color=white font-bold"
                ).tooltip("해당 에셋(원본 포함)을 휴지통으로 안전하게 이동합니다 (단축키: Del)")

            add_origin_and_retouch_buttons(p, prefix_val, code_val, ctx)
            _, is_4k = get_cached_dims(p)
            add_upscale_and_utility_buttons(p, is_4k, ctx)


def _attach_lightbox_keyboard(dialog: Any, ctx: Dict[str, Any], step_nav: Callable[[int, int], None]) -> Any:
    """라이트박스 2D 키보드 네비게이션(←/→ 포즈, ↑/↓ 캐릭터, Space 원본토글, Del 삭제, Esc 닫기)을 바인딩합니다."""

    def handle_keyboard(e):
        if not dialog.value or not getattr(getattr(e, "action", None), "keydown", False):
            return
        if e.key == "ArrowLeft":
            step_nav(0, -1)
        elif e.key == "ArrowRight":
            step_nav(0, 1)
        elif e.key == "ArrowUp":
            step_nav(-1, 0)
        elif e.key == "ArrowDown":
            step_nav(1, 0)
        elif e.key == "Escape":
            dialog.close()
        elif e.key == "Delete":
            ctx["delete_current"]()
        elif e.key == " " and ctx["toggle_origin_holder"].get("fn"):
            ctx["toggle_origin_holder"]["fn"]()

    return ui.keyboard(on_key=handle_keyboard)


def open_gallery_lightbox(
    img_url: str,
    file_path: Path,
    state: Dict[str, Any],
    retouched_versions: Dict[str, int],
    image_widgets_by_rel: Dict[str, Any],
    active_lightbox_retouch_cb: Dict[str, Any],
    refresh_single_thumbnail: Callable[[str, int], None],
    sync_queue_panel: Callable[[bool], None],
    render_content: Callable[[], None],
    item_paths: Optional[List[Path]] = None,
    current_idx: int = -1,
    nav_grid: Optional[Dict[str, Any]] = None,
    update_control_bars: Optional[Callable[[], None]] = None,
) -> None:
    """갤러리 에셋 확대 검수용 2D 라이트박스 다이얼로그를 엽니다."""
    items = [p for p in item_paths if p and p.exists()] if item_paths else [file_path]
    if file_path not in items:
        items.insert(0, file_path)
    cur_idx = current_idx if (0 <= current_idx < len(items)) else items.index(file_path)

    nav_state = {"idx": cur_idx}
    manifest_cache: Dict[Path, Dict[str, Any]] = {}
    dim_cache: Dict[Path, Tuple[Optional[Tuple[int, int]], bool]] = {}
    url_cache: Dict[Path, str] = {}

    def get_cached_url(p: Path) -> str:
        if p in url_cache:
            return url_cache[p]
        try:
            rel = p.relative_to(PROJECTS_DIR).as_posix()
        except ValueError:
            rel = str(p)
        u = build_asset_web_url(rel, retouched_versions, file_path=p)
        url_cache[p] = u
        return u

    def get_cached_dims(p: Path) -> Tuple[Optional[Tuple[int, int]], bool]:
        if p not in dim_cache:
            dims = default_upscale_service.get_image_dimensions(p)
            dim_cache[p] = (dims, default_upscale_service.is_already_4k(p) if dims else False)
        return dim_cache[p]

    if img_url:
        url_cache[file_path] = img_url
    curr = {"url": img_url or get_cached_url(file_path), "path": file_path, "main_path": file_path}
    showing_origin = {"val": False}
    toggle_origin_holder: Dict[str, Any] = {"fn": None}

    with ui.dialog() as dialog, ui.card().classes(
        "max-w-6xl w-full md:w-[92vw] max-h-[92vh] p-3.5 bg-white text-slate-900 border border-slate-300 rounded-2xl shadow-2xl overflow-y-auto"
    ):
        header_box = ui.row().classes("w-full justify-between items-center mb-2 px-2 pb-2 border-b border-slate-200 flex-wrap gap-2")
        with ui.column().classes("w-full flex-1 items-center justify-center py-2 bg-slate-50 rounded-xl border border-slate-200"):
            img_html = ui.html(_build_lightbox_img_markup(curr["url"], curr["path"].name))
        meta_box = ui.row().classes("w-full justify-between items-center mt-2 px-2 pt-2 border-t border-slate-200 text-xs text-slate-600 font-mono flex-wrap gap-2")

        ctx: Dict[str, Any] = {
            "state": state, "items": items, "nav_state": nav_state, "nav_grid": nav_grid,
            "curr": curr, "showing_origin": showing_origin, "toggle_origin_holder": toggle_origin_holder,
            "dialog": dialog, "url_cache": url_cache, "dim_cache": dim_cache, "manifest_cache": manifest_cache,
            "image_widgets_by_rel": image_widgets_by_rel, "retouched_versions": retouched_versions,
            "active_lightbox_retouch_cb": active_lightbox_retouch_cb, "refresh_single_thumbnail": refresh_single_thumbnail,
            "sync_queue_panel": sync_queue_panel, "render_content": render_content, "get_cached_url": get_cached_url,
        }

        def refresh_img(preload: bool = True) -> None:
            _refresh_lightbox_img(items, nav_state, curr, get_cached_url, preload=preload, nav_grid=nav_grid, img_html=img_html)

        def refresh_all() -> None:
            _render_lightbox_header(header_box, ctx, step_nav, get_cached_dims)
            refresh_img()
            render_lightbox_meta(meta_box, curr["path"], manifest_cache)

        def step_nav(delta_row: int, delta_col: int) -> None:
            target = _step_nav_grid(nav_grid, curr["path"], delta_row, delta_col) if nav_grid else None
            if target is not None:
                if target in items:
                    nav_state["idx"] = items.index(target)
                curr["path"], curr["main_path"], curr["url"] = target, target, get_cached_url(target)
                showing_origin["val"] = False
                refresh_all()
                return
            if not items:
                return
            step = delta_col if delta_col != 0 else (delta_row * 4 if len(items) > 4 else delta_row)
            nav_state["idx"] = (nav_state["idx"] + step) % len(items)
            new_path = items[nav_state["idx"]]
            curr["path"], curr["main_path"], curr["url"] = new_path, new_path, get_cached_url(new_path)
            showing_origin["val"] = False
            refresh_all()

        def delete_current() -> None:
            res = default_asset_service.delete_asset_bundle(curr["path"])
            if res["success"]:
                invalidate_roster_cache(state.get("roster"))
                ui.notify(f"🗑️ {res['filename']} 휴지통으로 이동되었습니다.", type="warning")
                dialog.close()
                if callable(update_control_bars):
                    update_control_bars()
                render_content()
            else:
                ui.notify("❌ 삭제 실패", type="negative")

        ctx.update({"refresh_img": refresh_img, "refresh_all": refresh_all, "delete_current": delete_current})

        kb = _attach_lightbox_keyboard(dialog, ctx, step_nav)
        dialog.on("hide", lambda: (setattr(kb, "active", False), active_lightbox_retouch_cb.update({"fn": None}), dialog.delete()))
        refresh_all()

    dialog.open()
