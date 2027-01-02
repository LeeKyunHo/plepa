"""
plepa_gui.pages.gallery_parts.controls
갤러리 뷰 모드별 필터 바 (하이브리드 포즈 필터·핀·상태 토글·단일 캐릭터·기타 에셋) 렌더링 헬퍼.
"""

from __future__ import annotations

from typing import Any, Callable, Dict

from nicegui import ui
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.reporter import open_in_explorer
from plepa_engine.services.asset_service import default_asset_service
from plepa_gui.pages.gallery_parts.filter_logic import get_available_section_chips
from plepa_gui.pages.gallery_parts.pose_picker import open_pose_picker_dialog


def _render_matrix_presets(char_asset_counts: Dict[str, int], cbs: Dict[str, Callable]) -> None:
    """매트릭스 뷰 상단 로스터별 빠른 캐릭터 프리셋 버튼을 렌더링합니다."""
    if any(k in char_asset_counts for k in ["aa", "bb", "cc", "dd", "ee", "ff", "gg", "hh", "ii", "jj"]):
        ui.button("무협 10인 전원", icon="auto_awesome", on_click=cbs["select_murim_all_preset"]).props("outline dense size=sm color=amber-8 no-caps").classes("plepa-action-btn bg-amber-50")
        ui.button("정파 3인 (aa, bb, cc)", icon="shield", on_click=cbs["select_murim_orthodox_preset"]).props("outline dense size=sm color=cyan-8 no-caps").classes("plepa-action-btn bg-cyan-50")
    if any(k in char_asset_counts for k in ["yua", "serin", "sia", "hayul", "ykn_1st", "ykn_2nd", "ykn_3rd", "ykn_4th"]):
        ui.button("네쌍둥이 4인", icon="auto_awesome", on_click=cbs["select_quadruplets_preset"]).props("outline dense size=sm color=rose-7 no-caps").classes("plepa-action-btn bg-rose-50")
    if any(k in char_asset_counts for k in ["ykn_brd_a", "ykn_brd_b", "ykn_brd_c"]):
        ui.button("땋은머리 샘플 3종", icon="face", on_click=cbs["select_ykn_braid_preset"]).props("outline dense size=sm color=purple-7 no-caps").classes("plepa-action-btn bg-purple-50")
    if any(k in char_asset_counts for k in ["ykn_sle", "ykn_std", "ykn_mat"]):
        ui.button("유키노 체형 6종", icon="group", on_click=cbs["select_ykn_preset"]).props("outline dense size=sm color=amber-8 no-caps").classes("plepa-action-btn bg-amber-50")
    if any(k in char_asset_counts for k in ["ykn_bun", "ykn_nur", "ykn_mai"]):
        ui.button("유키노 의상 6종", icon="checkroom", on_click=cbs["select_ykn_outfit_preset"]).props("outline dense size=sm color=amber-8 no-caps").classes("plepa-action-btn bg-amber-50")


def render_matrix_controls(
    matrix_controls: Any,
    state: Dict[str, Any],
    roster_scope: Dict[str, Any],
    cbs: Dict[str, Callable],
) -> None:
    """매트릭스 뷰 전용 하이브리드 포즈 필터·핀·상태·캐릭터 컨트롤 바를 렌더링합니다."""
    char_asset_counts = roster_scope["char_counts"]
    all_poses = roster_scope.get("all_poses") or {}
    existing_codes = roster_scope.get("existing_codes") or []
    status = state.get("status_filter", "generated")
    section_pool = {"generated": existing_codes, "missing": roster_scope.get("expected_codes")}.get(status) or list(all_poses)
    section_chips = get_available_section_chips(section_pool, all_poses)
    pinned_cnt = len(state.get("pinned_codes") or [])
    picked_cnt = len(state.get("picked_codes") or [])

    with matrix_controls:
        with ui.row().classes("items-center gap-2 flex-wrap w-full justify-between"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.label("빠른 캐릭터 필터").classes("text-xs font-bold text-slate-700 mr-1")
                _render_matrix_presets(char_asset_counts, cbs)
                ui.button("이미지 있는 캐릭터", icon="filter_alt", on_click=cbs["select_has_assets"]).props("outline dense size=sm color=emerald-8 no-caps").classes("plepa-action-btn bg-emerald-50")
                ui.button("전체 선택", icon="done_all", on_click=lambda: cbs["select_all_chars"](True)).props("outline dense size=sm color=grey-8 no-caps").classes("plepa-action-btn bg-white")
                ui.button("선택 해제", icon="remove_done", on_click=lambda: cbs["select_all_chars"](False)).props("outline dense size=sm color=grey-7 no-caps").classes("plepa-action-btn bg-white")

            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.label("상태").classes("text-xs text-slate-700 font-bold")
                ui.toggle(
                    {"all": "전체", "generated": "생성됨", "missing": "미생성만", "recent": "최근수정순"},
                    value=state.get("status_filter", "generated"),
                    on_change=lambda e: cbs["on_status_changed"](e.value),
                ).props("dense unelevated no-caps").classes("plepa-seg-toggle text-xs")

        with ui.row().classes("items-center gap-2 flex-wrap w-full pt-2 border-t border-slate-100"):
            ui.label("포즈 섹션").classes("text-xs font-bold text-slate-700 mr-1")
            for sec_key, sec_lbl, sec_cnt in section_chips:
                is_active = state.get("pose_section", "all") == sec_key
                if sec_key == "censor_target":
                    c_props = "color=amber-8 text-color=white" if is_active else "outline color=amber-8 text-color=amber-9"
                else:
                    c_props = "color=indigo-7 text-color=white" if is_active else "outline color=grey-7 text-color=grey-9"
                ui.chip(
                    f"{sec_lbl} ({sec_cnt})",
                    selectable=True,
                    selected=is_active,
                    on_selection_change=lambda e, k=sec_key: cbs["on_section_changed"](k) if e.value else None,
                ).props(f"dense text-xs font-semibold {c_props}")

            search_in = ui.input(
                value=state.get("search_query", ""),
                placeholder="포즈 검색 / 코드 (예: 020,088 · 키스)",
            ).props("dense outlined clearable debounce=250").classes("w-60 text-xs ml-auto")
            search_in.on_value_change(lambda e: cbs["on_search_changed"](e.value or ""))

            picker_lbl = f"포즈 피커 ({picked_cnt})" if picked_cnt else "포즈 피커 · 프리셋"
            ui.button(
                picker_lbl,
                icon="checklist",
                on_click=lambda: open_pose_picker_dialog(
                    state, roster_scope, all_poses, cbs["on_picked_codes"], cbs["on_set_changed"]
                ),
            ).props(
                f"{'unelevated color=indigo-7 text-color=white' if picked_cnt else 'outline color=indigo-7'} dense size=sm no-caps"
            ).classes("plepa-action-btn")

            pin_active = bool(state.get("pin_only", False))
            ui.button(
                f"📌 핀만 보기 ({pinned_cnt})",
                on_click=lambda: cbs["toggle_pin_only"](),
            ).props(
                f"{'unelevated color=amber-7 text-color=white' if pin_active else 'outline color=amber-8'} dense size=sm no-caps"
            ).classes("plepa-action-btn")

        with ui.row().classes("items-center gap-2 flex-wrap pt-2 border-t border-slate-100"):
            ui.label("대상 캐릭터").classes("text-xs font-bold text-slate-700 mr-1")
            for prefix, cnt in char_asset_counts.items():
                is_selected = prefix in state["selected_chars"]
                chip_label = f"{prefix} ({cnt}장)" if cnt > 0 else f"{prefix} (0)"
                color_props = "color=indigo-7 text-color=white" if is_selected else "outline color=grey-7 text-color=grey-9"
                ui.chip(chip_label, selectable=True, selected=is_selected, on_selection_change=lambda e, p=prefix: cbs["toggle_char"](p, e.value)).props(f"dense text-xs font-semibold {color_props}")


def render_single_controls(
    single_controls: Any,
    state: Dict[str, Any],
    char_asset_counts: Dict[str, int],
    render_content_cb: Callable[[], None],
) -> None:
    """단일 캐릭터 전체 갤러리 필터 바를 렌더링합니다."""
    with single_controls:
        with ui.row().classes("items-center gap-4 flex-wrap"):
            ui.label("캐릭터 선택").classes("text-xs text-slate-700 font-bold")
            char_opts = {p: f"{p} ({cnt}장)" for p, cnt in char_asset_counts.items() if cnt > 0}
            if not char_opts:
                char_opts = {p: f"{p} (0장)" for p in char_asset_counts.keys()}

            ui.select(
                options=char_opts,
                value=state["single_char"] if state["single_char"] in char_opts else None,
                on_change=lambda e: (state.update({"single_char": e.value, "single_page": 1}), render_content_cb()),
            ).props("dense outlined options-dense").classes("w-60 text-xs")

            with ui.row().classes("items-center gap-2 pl-3 border-l border-slate-200"):
                ui.label("정렬").classes("text-xs text-slate-700 font-bold")
                ui.toggle(
                    {"mtime_desc": "🕒 최신 생성순", "code_asc": "🔢 포즈 번호순"},
                    value=state.get("single_sort", "mtime_desc"),
                    on_change=lambda e: (state.update({"single_sort": e.value, "single_page": 1}), render_content_cb()),
                ).props("dense unelevated no-caps").classes("plepa-seg-toggle text-xs")


def render_misc_controls(
    misc_controls: Any,
    state: Dict[str, Any],
    rebuild_cb: Callable[[], None],
    render_content_cb: Callable[[], None],
) -> None:
    """기타/비포즈 에셋 필터 바를 렌더링합니다 (실제 존재하는 카테고리만 칩으로 표시)."""
    counts: Dict[str, int] = {}
    labels: Dict[str, str] = {"reference": "레퍼런스 · 비교 시트"}
    for a in default_asset_service.list_misc_assets(state["roster"]):
        counts[a["type"]] = counts.get(a["type"], 0) + 1
        labels.setdefault(a["type"], a["category"])
    if state.get("misc_filter", "all") not in counts:
        state["misc_filter"] = "all"
    order = ["npc", "monster", "background", "food", "reference"]
    keys = sorted(counts, key=lambda k: (order.index(k) if k in order else len(order), k))
    filter_opts = {"all": f"전체 보기 ({sum(counts.values())})", **{k: f"{labels[k]} ({counts[k]})" for k in keys}}

    with misc_controls:
        with ui.row().classes("items-center justify-between w-full flex-wrap gap-3"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.label("카테고리 필터").classes("text-xs font-bold text-slate-700 mr-1")
                for f_key, f_label in filter_opts.items():
                    is_active = state.get("misc_filter", "all") == f_key
                    color = "color=purple-7 text-color=white" if is_active else "outline color=grey-7 text-color=grey-9"
                    ui.chip(
                        f_label, selectable=True, selected=is_active,
                        on_selection_change=lambda e, k=f_key: (state.update({"misc_filter": k}), rebuild_cb()) if e.value else None,
                    ).props(f"dense text-xs font-semibold {color}")

            with ui.row().classes("items-center gap-2"):
                search_in = ui.input(
                    value=state.get("misc_query", ""), placeholder="파일명·폴더 검색 (예: goblin, ele)",
                ).props("dense outlined clearable debounce=250").classes("w-60 text-xs")
                search_in.on_value_change(lambda e: (state.update({"misc_query": e.value or ""}), render_content_cb()))
                ref_dir = PROJECTS_DIR / state["roster"] / "references"
                ui.button("레퍼런스 폴더 열기", icon="folder", on_click=lambda: open_in_explorer(ref_dir)).props("outline dense size=sm color=purple-8 no-caps").classes("plepa-action-btn bg-purple-50").set_enabled(ref_dir.is_dir())
