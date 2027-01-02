"""
plepa_gui.pages.gallery
캐릭터 에셋 갤러리 (경량 단일 HTML 매트릭스 · 하이브리드 포즈 필터 · /api/thumb · 2D 라이트박스).
"""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from nicegui import ui
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.reporter import open_in_explorer
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.config_service import default_config_service
from plepa_engine.services.generation_service import GENERATION_OPTION_SPECS, GenerationParams
from plepa_engine.services.job_manager import global_job_manager
from plepa_gui.components.header import get_available_rosters, render_header, set_active_roster
from plepa_gui.components.job_controls import confirm_missing_fill
from plepa_gui.pages.gallery_parts.cache import invalidate_roster_cache
from plepa_gui.pages.gallery_parts.censor_view import render_censor_controls, render_censor_view
from plepa_gui.pages.gallery_parts.controls import render_matrix_controls, render_misc_controls, render_single_controls
from plepa_gui.pages.gallery_parts.data_helpers import (
    build_thumb_web_url, detect_best_default_roster, get_character_asset_counts,
    get_roster_gallery_pose_scope, parse_manifest_items_map, safe_notify as _safe_notify,
)
from plepa_gui.pages.gallery_parts.dialogs import open_audit_dialog, open_genit_export_dialog
from plepa_gui.pages.gallery_parts.file_watch import mark_path_seen, sync_visible_file_changes
from plepa_gui.pages.gallery_parts.gallery_persist import (
    build_initial_gallery_state, mount_retouch_assets, save_gallery_local_storage, schedule_gallery_hydration,
)
from plepa_gui.pages.gallery_parts.html_grid import GRID_DELEGATION_JS
from plepa_gui.pages.gallery_parts.lightbox import open_gallery_lightbox
from plepa_gui.pages.gallery_parts.queue_panel import sync_queue_panel_state
from plepa_gui.pages.gallery_parts.views import GALLERY_ARROW_NAV_JS, render_matrix_view, render_misc_view, render_single_char_view

mimetypes.add_type("image/webp", ".webp")


def _create_gallery_actions(state: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Callable]:
    """갤러리 하이브리드 필터·핀·로스터 전환·뷰 갱신 콜백 묶음을 구성합니다."""

    def render_content() -> None:
        ctx["content_container"].clear()
        if state["view_mode"] == "matrix":
            render_matrix_view(
                ctx["content_container"], state, ctx["all_poses"],
                ctx["retouched_versions"], ctx["active_view"], render_content,
            )
        elif state["view_mode"] == "single":
            render_single_char_view(
                ctx["content_container"], state, ctx["all_poses"],
                ctx["retouched_versions"], ctx["active_view"], render_content,
            )
        elif state["view_mode"] == "censor":
            render_censor_view(
                ctx["content_container"], state,
                ctx["retouched_versions"], ctx["active_view"], render_content,
            )
        else:
            render_misc_view(ctx["content_container"], state, ctx["retouched_versions"], ctx["active_view"])
        save_gallery_local_storage(state)

    def update_control_bars() -> None:
        ctx["matrix_controls"].clear()
        ctx["single_controls"].clear()
        ctx["misc_controls"].clear()
        ctx["censor_controls"].clear()
        ctx["roster_scope"] = get_roster_gallery_pose_scope(state["roster"])
        roster_scope = ctx["roster_scope"]

        ctx["matrix_controls"].set_visibility(state["view_mode"] == "matrix")
        ctx["single_controls"].set_visibility(state["view_mode"] == "single")
        ctx["censor_controls"].set_visibility(state["view_mode"] == "censor")
        ctx["misc_controls"].set_visibility(state["view_mode"] not in ("matrix", "single", "censor"))
        sync_sw = state.get("_sync_reroll_qc_switch")
        if callable(sync_sw):
            sync_sw()

        if state["view_mode"] == "matrix":
            render_matrix_controls(ctx["matrix_controls"], state, roster_scope, actions)
        elif state["view_mode"] == "single":
            render_single_controls(ctx["single_controls"], state, roster_scope["char_counts"], render_content)
        elif state["view_mode"] == "censor":
            render_censor_controls(ctx["censor_controls"], state, lambda: (update_control_bars(), render_content()))
        else:
            render_misc_controls(ctx["misc_controls"], state, lambda: (update_control_bars(), render_content()), render_content)

    def _apply_preset(msg: str, prefixes: List[str], pose_set: Optional[str] = None, codes: Optional[List[str]] = None) -> None:
        _safe_notify(msg, type="positive")
        counts = get_character_asset_counts(state["roster"])
        state.update({"selected_chars": [p for p in prefixes if p in counts], "matrix_page": 1})
        if pose_set is not None:
            state["pose_set"] = pose_set
        if codes is not None:
            state["picked_codes"] = list(codes)
        update_control_bars()
        render_content()

    def _on_roster_changed(r: str) -> None:
        save_gallery_local_storage(state)
        set_active_roster(r)
        try:
            hs = getattr(ui.context.client, "_plepa_header_roster_select", None)
            if hs is not None and hs.value != r:
                hs.set_value(r)
        except Exception:
            pass
        new_scope = get_roster_gallery_pose_scope(r)
        has_assets = [p for p, c in new_scope["char_counts"].items() if c > 0]
        state.update({
            "roster": r, "selected_chars": has_assets if 1 <= len(has_assets) <= 12 else [],
            "single_char": has_assets[0] if has_assets else "",
            "pose_set": "all", "pose_section": "all", "search_query": "", "picked_codes": [],
            "pinned_codes": [], "pin_only": False, "status_filter": "generated", "matrix_page": 1,
            "single_page": 1, "thumb_size": "md", "reroll_auto_qc": False, "_hydrated": False,
        })
        ctx.update({"all_poses": new_scope["all_poses"], "roster_scope": new_scope})
        update_control_bars()
        render_content()
        schedule_gallery_hydration(state, ctx, lambda: (update_control_bars(), render_content()), delay=0.05)

    actions: Dict[str, Callable] = {
        "render_content": render_content,
        "update_control_bars": update_control_bars,
        "switch_view_mode": lambda m: (state.update({"view_mode": m}), update_control_bars(), render_content()),
        "on_roster_changed": _on_roster_changed,
        "toggle_char": lambda p, sel: (
            state["selected_chars"].append(p) if sel and p not in state["selected_chars"] else (state["selected_chars"].remove(p) if not sel and p in state["selected_chars"] else None),
            state.update({"matrix_page": 1}),
            render_content(),
        ),
        "on_set_changed": lambda sid: (state.update({"pose_set": sid, "picked_codes": [], "matrix_page": 1}), update_control_bars(), render_content()),
        "on_section_changed": lambda sec: (state.update({"pose_section": sec, "pose_set": "all", "matrix_page": 1}), update_control_bars(), render_content()),
        "on_search_changed": lambda q: (state.update({"search_query": q, "matrix_page": 1}), render_content()),
        "on_picked_codes": lambda codes: (state.update({"picked_codes": list(codes), "pose_set": "all", "matrix_page": 1}), update_control_bars(), render_content()),
        "on_status_changed": lambda st: (state.update({"status_filter": st, "matrix_page": 1}), update_control_bars(), render_content()),
        "toggle_pin_only": lambda: (
            (_safe_notify("먼저 포즈 열의 📌 버튼으로 포즈를 고정해 주세요.", type="info"), None)[1]
            if (not state.get("pin_only", False) and not (state.get("pinned_codes") or []))
            else (state.update({"pin_only": not state.get("pin_only", False), "matrix_page": 1}), update_control_bars(), render_content())
        ),
        "select_has_assets": lambda: (state.update({"selected_chars": [p for p, c in get_character_asset_counts(state["roster"]).items() if c > 0], "matrix_page": 1}), update_control_bars(), render_content()),
        "select_all_chars": lambda sel: (state.update({"selected_chars": list(get_character_asset_counts(state["roster"]).keys()) if sel else [], "matrix_page": 1}), update_control_bars(), render_content()),
        "select_murim_all_preset": lambda: _apply_preset("🏮 무협 10인 전원 선택!", ["aa", "bb", "cc", "dd", "ee", "ff", "gg", "hh", "ii", "jj"]),
        "select_murim_orthodox_preset": lambda: _apply_preset("🗡️ 정파 3인 선택!", ["aa", "bb", "cc"]),
        "select_quadruplets_preset": lambda: _apply_preset("🌸 네쌍둥이 4인 선택!", ["yua", "serin", "sia", "hayul", "ykn_1st", "ykn_2nd", "ykn_3rd", "ykn_4th"], "all"),
        "select_ykn_braid_preset": lambda: _apply_preset("땋은머리 샘플 3종 선택!", ["ykn_brd_a", "ykn_brd_b", "ykn_brd_c"], "all", ["000"]),
        "select_ykn_preset": lambda: _apply_preset("유키노 체형 6종 선택!", ["ykn_sle", "ykn_std", "ykn_mat", "ykn_crv", "ykn_gla", "ykn_gla_up"], "v3_daily_53"),
        "select_ykn_outfit_preset": lambda: _apply_preset("유키노 의상 6종 선택!", ["ykn_bun", "ykn_nur", "ykn_mai", "ykn_swm", "ykn_qip", "ykn_gya"], "v3_daily_53"),
    }
    return actions


def _build_gallery_header_controls(
    state: Dict[str, Any],
    available_rosters: List[str],
    actions: Dict[str, Callable],
    sync_queue_cb: Callable[[bool], None],
    toggle_queue_cb: Callable[[], None],
) -> Any:
    """상단 통합 컨트롤 바(뷰 탭, 로스터, 일괄 액션 버튼)를 렌더링합니다."""

    async def quick_fill_missing():
        missing_map = default_asset_service.get_missing_poses_by_character(state["roster"])
        tot = sum(len(v) for v in missing_map.values())
        if tot == 0:
            ui.notify("✨ 모든 포즈가 완비되었습니다!", type="positive")
            return
        targets = {p: codes for p, codes in missing_map.items() if codes}
        confirm_missing_fill(len(targets), tot, on_ok=lambda: enqueue_missing(targets, tot))

    def enqueue_missing(targets: Dict[str, List[str]], tot: int) -> None:
        for c_pfx, c_codes in targets.items():
            g_params = GenerationParams(
                character_expr=c_pfx, pose_expr=",".join(c_codes), roster=state["roster"],
                overwrite=False,
            )
            global_job_manager.enqueue_job(g_params, label=f"누락 채우기 {c_pfx} ({len(c_codes)}종)")
        sync_queue_cb(True)
        ui.notify(f"🚀 {len(targets)}명 / 총 {tot}개 누락 포즈를 작업 대기열에 등록했습니다.", type="positive")

    def open_current_folder():
        target = PROJECTS_DIR / state["roster"] if state["view_mode"] == "misc" else PROJECTS_DIR / state["roster"] / "assets"
        target.mkdir(parents=True, exist_ok=True)
        open_in_explorer(target)
        _safe_notify(f"📂 PC 파일 탐색기에서 폴더를 열었습니다: {target.name}", type="positive")

    def refresh_all_data():
        invalidate_roster_cache(state["roster"])
        actions["update_control_bars"]()
        actions["render_content"]()

    with ui.column().classes("w-full gap-3 mb-3"):
        with ui.row().classes("w-full justify-between items-center gap-3 flex-wrap"):
            with ui.row().classes("items-center gap-3 flex-wrap"):
                ui.label("🎨 에셋 갤러리").classes("text-xl font-extrabold text-slate-900 tracking-tight")
                ui.toggle(
                    {"matrix": "체형·의상 매트릭스", "single": "단일 캐릭터 갤러리", "censor": "🔍 검열 확인", "misc": "✨ NPC·몬스터 / 비포즈"},
                    value=state["view_mode"],
                    on_change=lambda e: actions["switch_view_mode"](e.value),
                ).props("dense unelevated no-caps").classes("plepa-seg-toggle text-xs")

            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button("누락 채우기", icon="bolt", on_click=quick_fill_missing).props("unelevated no-caps color=amber-6 text-color=white dense size=sm").classes("plepa-action-btn shadow-sm")
                queue_drawer_btn = ui.button("리롤·대기열 (0)", icon="history", on_click=toggle_queue_cb).props("outline no-caps color=blue-7 dense size=sm").classes("plepa-action-btn bg-white")
                ui.button("전수 감사", icon="assessment", on_click=lambda: open_audit_dialog(state, sync_queue_cb)).props("outline no-caps color=emerald-7 dense size=sm").classes("plepa-action-btn bg-emerald-50")
                ui.button("Genit 내보내기", icon="cloud_download", on_click=lambda: open_genit_export_dialog(state)).props("outline no-caps color=indigo-7 dense size=sm").classes("plepa-action-btn bg-indigo-50")
                ui.button("폴더 열기", icon="folder_open", on_click=open_current_folder).props("outline no-caps color=grey-8 dense size=sm").classes("plepa-action-btn bg-white")
                ui.button("새로고침", icon="refresh", on_click=refresh_all_data).props("outline no-caps color=grey-8 dense size=sm").classes("plepa-action-btn bg-white")

        with ui.row().classes("w-full items-center gap-4 px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg flex-wrap"):
            with ui.row().classes("items-center gap-2"):
                ui.label("로스터").classes("text-xs text-slate-600 font-bold")
                ui.select(options=available_rosters, value=state["roster"], on_change=lambda e: actions["on_roster_changed"](e.value)).props(
                    "dense outlined options-dense"
                ).classes("w-44 text-xs font-semibold")
            c_map = {s["field"]: s for s in GENERATION_OPTION_SPECS if s["field"] in ("censor_style", "censor_targets")}
            with ui.row().classes("items-center gap-2"):
                ui.label("재검열").classes("text-xs text-slate-600 font-bold").tooltip("그림을 연 창의 재검열 버튼에만 쓰입니다. 새로 뽑기와 누락 채우기는 검열 없이 만듭니다")
                if "censor_style" in c_map:
                    ui.select(options=c_map["censor_style"]["choices"], value=state["censor_style"], on_change=lambda e: state.update({"censor_style": e.value})).props("dense outlined options-dense").classes("w-40 text-xs")
                ui.input(value=state["censor_targets"], on_change=lambda e: state.update({"censor_targets": e.value})).props("dense outlined placeholder='penis'").classes("w-28 text-xs")
            def _on_reroll_qc_toggle(e):
                state["reroll_auto_qc"] = bool(e.value)
                state.get("_save_persist", lambda: None)()
            reroll_qc_switch = ui.switch("리롤 Auto-QC", value=bool(state.get("reroll_auto_qc", False)), on_change=_on_reroll_qc_toggle).props("dense color=blue-7").classes("text-xs font-semibold text-slate-700 ml-auto").tooltip("꺼짐(기본): 단건 1장만 생성 · 켜짐: Auto-QC 불량 시 최대 3회 자동 재시도")
            state["_sync_reroll_qc_switch"] = lambda: (reroll_qc_switch.set_value(bool(state.get("reroll_auto_qc", False))) if reroll_qc_switch.value != bool(state.get("reroll_auto_qc", False)) else None)
    return queue_drawer_btn


def render_gallery_page() -> None:
    """통합 에셋 갤러리 페이지 렌더링."""
    render_header("/gallery")

    default_roster = detect_best_default_roster()
    conf = default_config_service.get_config()
    roster_scope = get_roster_gallery_pose_scope(default_roster)
    state = build_initial_gallery_state(default_roster, roster_scope, conf)

    active_lightbox_retouch_cb: Dict[str, Any] = {"fn": None}
    image_widgets_by_rel: Dict[str, Any] = {}
    retouched_versions: Dict[str, int] = {}
    seen_file_sigs: Dict[Path, Tuple[int, int]] = {}
    queue_panel_state: Dict[str, Any] = {"open": False, "last_sig": None, "synced_done_keys": set()}
    mount_retouch_assets(active_lightbox_retouch_cb)
    ui.add_body_html(GALLERY_ARROW_NAV_JS)

    def _refresh_single_thumbnail(rel_path: str, ts_val: int) -> None:
        retouched_versions[rel_path] = ts_val
        mark_path_seen(seen_file_sigs, PROJECTS_DIR / rel_path)
        invalidate_roster_cache(state["roster"])
        try:
            thumb_u = build_thumb_web_url(rel_path, retouched_versions)
            ui.run_javascript(
                f"document.querySelectorAll('img[data-rel='+{json.dumps(rel_path)}+']').forEach(el=>{{el.src={json.dumps(thumb_u)};}});"
            )
        except Exception:
            pass

    ctx: Dict[str, Any] = {
        "all_poses": roster_scope["all_poses"], "roster_scope": roster_scope,
        "image_widgets_by_rel": image_widgets_by_rel, "retouched_versions": retouched_versions,
        "active_view": {"items": [], "nav_grid": None},
    }
    actions = _create_gallery_actions(state, ctx)
    state["_save_persist"] = lambda: save_gallery_local_storage(state)

    def sync_queue_panel(force: bool = False) -> None:
        sync_queue_panel_state(
            queue_panel, queue_drawer_btn, queue_panel_state, retouched_versions,
            _refresh_single_thumbnail, toggle_queue_panel,
            lambda: (global_job_manager.clear_history(), queue_panel_state["synced_done_keys"].clear(), sync_queue_panel(True), ui.notify("🧹 완료된 작업 기록을 비웠습니다.", type="info")),
            ctx["open_lightbox"], force=force,
        )

    def toggle_queue_panel() -> None:
        queue_panel_state["open"] = not queue_panel_state["open"]
        queue_panel.set_visibility(queue_panel_state["open"])
        sync_queue_panel(True)

    try:
        setattr(ui.context.client, "_plepa_toggle_queue_cb", toggle_queue_panel)
    except Exception:
        pass

    ctx["open_lightbox"] = lambda img_url, file_path, item_paths=None, current_idx=-1, nav_grid=None: open_gallery_lightbox(
        img_url, file_path, state, retouched_versions, image_widgets_by_rel,
        active_lightbox_retouch_cb, _refresh_single_thumbnail, sync_queue_panel, actions["render_content"],
        item_paths=item_paths, current_idx=current_idx, nav_grid=nav_grid, update_control_bars=actions["update_control_bars"],
    )

    def _on_grid_container_click(e) -> None:
        args = e.args if hasattr(e, "args") and isinstance(e.args, dict) else {}
        kind = args.get("kind")
        if kind == "pin":
            code = str(args.get("code") or "").strip()
            if not code:
                return
            pins = state.setdefault("pinned_codes", [])
            pins.remove(code) if code in pins else pins.append(code)
            actions["update_control_bars"]()
            actions["render_content"]()
        elif kind == "cell":
            idx = int(args.get("idx", -1))
            v_items = ctx["active_view"].get("items") or []
            if 0 <= idx < len(v_items):
                ctx["open_lightbox"]("", v_items[idx], item_paths=v_items, current_idx=idx, nav_grid=ctx["active_view"].get("nav_grid"))

    with ui.column().classes("w-full max-w-[1600px] mx-auto p-5 gap-4"):
        with ui.card().classes("w-full bg-white border border-slate-200 p-4 rounded-xl shadow-sm"):
            queue_drawer_btn = _build_gallery_header_controls(
                state, get_available_rosters(ensure_roster=default_roster), actions, sync_queue_panel, toggle_queue_panel
            )
            ctx["matrix_controls"] = ui.column().classes("w-full gap-3 pt-3 border-t border-slate-200")
            ctx["single_controls"] = ui.column().classes("w-full gap-3 pt-3 border-t border-slate-200")
            ctx["censor_controls"] = ui.column().classes("w-full gap-3 pt-3 border-t border-slate-200")
            ctx["misc_controls"] = ui.column().classes("w-full gap-3 pt-3 border-t border-slate-200")

        queue_panel = ui.card().classes("w-full bg-white border border-sky-300 p-4 rounded-xl shadow-md sticky top-[62px] z-30 max-h-[65vh] overflow-y-auto")
        queue_panel.set_visibility(False)
        ctx["content_container"] = ui.card().classes("w-full bg-white border border-slate-200 p-4 pb-16 rounded-xl shadow-sm overflow-x-auto min-h-[500px]")
        ctx["content_container"].on("click", handler=_on_grid_container_click, js_handler=GRID_DELEGATION_JS)

    ui.timer(1.5, lambda: (
        sync_queue_panel(),
        sync_visible_file_changes(ctx["active_view"], seen_file_sigs, PROJECTS_DIR, _refresh_single_thumbnail, active_lightbox_retouch_cb),
    ))
    actions["update_control_bars"]()
    actions["render_content"]()
    schedule_gallery_hydration(state, ctx, lambda: (actions["update_control_bars"](), actions["render_content"]()), delay=0.08)


__all__ = ["detect_best_default_roster", "get_roster_gallery_pose_scope", "parse_manifest_items_map", "render_gallery_page"]
